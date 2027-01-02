"""Version a separate research package. Audit rows cannot be used as trains."""

import argparse
import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from .boundary_audit import BASE, RELEASE, DATE, FILES, OUT, verify
from .line15_delivery import APK, ASSETS, catalog as old_catalog
from .minute_delivery import _entry, build_archive
from .minute_sources import _jsonl, load
from .p0_refresh import encode, digest, rows

ZIP = RELEASE.parent / "MetroMind-Beijing-Boundaries-20270102.zip"
LOCAL = OUT.parent / "boundary_package_manifest_2027-01-02.jsonl"
REGISTER = OUT.parent / "source_manifest_2027-01-02.jsonl"
REPORTS = {k + ".jsonl" for k in FILES} | {"checks.json", "summary.json", "README.md"}
CONTENTS = (
    {"assets/" + k for k in ASSETS}
    | {"reports/" + k for k in REPORTS}
    | {
        "README.md",
        "credits.txt",
        "bundle.json",
        "audit.json",
        APK,
        APK + ".sha256",
        "departures.html",
        "last_train.html",
        "sqlite/beijing.sqlite",
        "sqlite/manifest.json",
        "latest_departures.csv",
        "all_station_cutoffs.json",
        "estimated_cutoffs.json",
        "directional_cutoffs.json",
        "transfer_cutoff_changes.csv",
        "directional_cutoff_changes.csv",
    }
)
KINDS = ("boundaries", "withheld", "missing_panels", "holiday_panels")


def records():
    for kind in KINDS:
        for q in rows(OUT / (kind + ".jsonl")):
            key = q.get("id") or q["sourceKey"]
            yield (key, kind, q["lineId"], encode(q).decode("utf8").strip())


def validate_checks(root):
    checks = load(OUT / "checks.json")
    if (
        checks["cutoffChecks"] != 9271680
        or checks["mismatches"]
        or checks["changedDatePairs"]
        or checks["inputSha256"] != verify()["assetSha256"]
        or checks["productionPromotionAllowed"] is not False
        or any(digest(root / file) != value for file, value in checks["proof"].items())
    ):
        raise ValueError("末班回放与交付不一致")


def index_database(root):
    validate_checks(root)
    folder = root / "sqlite"
    m = load(folder / "manifest.json")
    bundle = load(root / "bundle.json")
    dbfile = folder / "beijing.sqlite"
    if (
        m["version"] != BASE.name
        or m["inputs"] != verify()["assetSha256"]
        or digest(dbfile) != m["database"]["sha256"]
        or any(digest(root / name) != rec["sha256"] for name, rec in bundle["files"].items())
    ):
        raise ValueError("需要使用刚完成复核的原始构建，不能覆盖既有版本")
    with TemporaryDirectory(dir=root) as scratch:
        temp = Path(scratch)
        (temp / "sqlite").mkdir()
        draft = temp / "sqlite/beijing.sqlite"
        shutil.copyfile(dbfile, draft)
        with closing(sqlite3.connect(draft)) as db, db:
            db.execute(
                """CREATE TABLE station_audit (
              id TEXT PRIMARY KEY, kind TEXT NOT NULL, line_id TEXT NOT NULL, payload_json TEXT NOT NULL,
              routing_eligible INTEGER NOT NULL DEFAULT 0 CHECK(routing_eligible=0))"""
            )
            db.executemany(
                "INSERT INTO station_audit(id,kind,line_id,payload_json) VALUES(?,?,?,?)", records()
            )
            db.execute("UPDATE meta SET value=? WHERE key='version'", (RELEASE.name,))
            db.execute(
                "INSERT INTO meta VALUES('stationAuditSha256',?)", (digest(OUT / "summary.json"),)
            )
            if (
                db.execute("PRAGMA integrity_check").fetchone() != ("ok",)
                or db.execute("PRAGMA foreign_key_check").fetchall()
            ):
                raise ValueError("SQLite 核验失败")
        m.update(version=RELEASE.name, stationAuditSha256=digest(OUT / "summary.json"))
        m["database"].update(sizeBytes=draft.stat().st_size, sha256=digest(draft))
        audit = load(root / "audit.json")
        audit["stationAudit"] = dict(
            checkedOn=DATE,
            referenceOnly=True,
            rows=sum(1 for _ in records()),
            proof=m["stationAuditSha256"],
            routingEligible=False,
        )
        (temp / "sqlite/manifest.json").write_bytes(encode(m))
        (temp / "audit.json").write_bytes(encode(audit))
        bundle.update(asOf=DATE, reviewedPackage=RELEASE.name, clockPackage=BASE.name)
        for name in ("sqlite/manifest.json", "sqlite/beijing.sqlite", "audit.json"):
            bundle["files"][name] = dict(
                sizeBytes=(temp / name).stat().st_size, sha256=digest(temp / name)
            )
        (temp / "bundle.json").write_bytes(encode(bundle))
        files = ("sqlite/beijing.sqlite", "sqlite/manifest.json", "audit.json", "bundle.json")
        for name in files:
            shutil.copyfile(root / name, temp / ((temp / name).name + ".bak"))
        try:
            for name in files:
                (temp / name).replace(root / name)
        except OSError:
            for name in files:
                (temp / ((temp / name).name + ".bak")).replace(root / name)
            raise


def package():
    validate_checks(RELEASE)
    m = load(RELEASE / "sqlite/manifest.json")
    if m["version"] != RELEASE.name or m["stationAuditSha256"] != digest(OUT / "summary.json"):
        raise ValueError("资料版本不一致")
    with closing(
        sqlite3.connect((RELEASE / "sqlite/beijing.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        got = db.execute(
            "SELECT id,kind,line_id,payload_json FROM station_audit WHERE routing_eligible=0"
        ).fetchall()
        if sorted(got) != sorted(records()):
            raise ValueError("数据库与复核明细不一致")
    if (RELEASE / APK).exists() and digest(RELEASE / APK) != digest(BASE / APK):
        raise ValueError("目标安装包版本冲突")
    if not (RELEASE / APK).exists():
        shutil.copyfile(BASE / APK, RELEASE / APK)
    build_archive(RELEASE, ASSETS, APK, CONTENTS, OUT, REPORTS, ZIP, LOCAL, as_of=DATE)


def catalog():
    old_catalog()
    files = {OUT / f for f in REPORTS} | {
        LOCAL,
        Path("README.md"),
        Path("design/rules.md"),
        Path("design/preview/build.mjs"),
        Path("design/preview/check.mjs"),
        Path("contracts/schemas/boundary_audit.schema.json"),
        Path("contracts/golden_tests/boundary_review.json"),
        Path("design/components/metro-lookup.html"),
        Path("creativelog/2027-01-02-boundaries.md"),
    }
    files.update(
        OUT.parent / f
        for f in (
            "network_timetable_review_queue.md",
            "network_timetable_review_queue.jsonl",
            "sources.yaml",
            "licenses.yaml",
            "field_mapping.md",
        )
    )
    files.update(
        Path(f"design/{n}.html") for n in ("09-departures", "10-first-last", "11-cutoffs", "12-walk")
    )
    files.update(Path("docs/screenshots").glob("boundary-*.png"))
    REGISTER.write_bytes(
        _jsonl(
            dict(**_entry(p), licenseStatus="project_review_third_party_rights_pending")
            for p in sorted(files, key=lambda x: x.as_posix())
        )
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("index", "package", "catalog"))
    action = cli.parse_args().action
    if action == "index":
        index_database(RELEASE)
    elif action == "package":
        package()
    else:
        catalog()
