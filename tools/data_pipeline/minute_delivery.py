"""Assemble the local research directory and publish only source and artifact digests."""

import argparse
from pathlib import Path
import shutil
import sqlite3
from contextlib import closing
import zipfile

from .minute_acceptance import public_gate
from .minute_review import ASSET, PIN, REPORTS, REVIEW_DATE
from .minute_impact import RELEASE
from .minute_sources import load, _jsonl
from .p0_refresh import digest, rows

APK = "MetroMind-0.3.3-p0-minutes-arm64.apk"
ZIP = RELEASE.parent / "MetroMind-Beijing-P0-Minutes-20261231.zip"
LOCAL = REPORTS.parent / "minute_package_manifest_2026-12-31.jsonl"
PUBLIC = REPORTS.parent / "source_manifest_2026-12-31.jsonl"
ASSETS = {
    ASSET,
    "network_timetable.json",
    "beijing_route_candidate.json",
    "official_operator_map.json",
    "line9_weekend_reference.json",
    "line10_loop_reference.json",
    "network_transfer_reference.json",
    "line13_airport_reference.json",
}
ROOT_FILES = {
    "README.md",
    "credits.txt",
    APK,
    APK + ".sha256",
    "audit.json",
    "bundle.json",
    "departures.html",
    "last_train.html",
    "event_decisions.csv",
    "walking_comparison.csv",
    "walking_sensitivity.jsonl",
    "all_station_cutoffs.json",
    "estimated_cutoffs.json",
    "change_replay.json",
    "default_change_paths.jsonl",
    "default_cutoff_changes.jsonl",
    "impact.json",
    "route_quality.json",
    "latest_departures.csv",
    "transfer_cutoff_changes.csv",
    "changed_cutoffs.csv",
}
REPORT_FILES = {
    "all_change_paths.jsonl",
    "acceptance.json",
    "boarding_coverage.jsonl",
    "boarding_guard_checks.jsonl",
    "boundary_exceptions.jsonl",
    "by_line.jsonl",
    "december_followup.jsonl",
    "decisions.jsonl",
    "direct_departure_checks.jsonl",
    "line2_seams.jsonl",
    "line4_receipts.jsonl",
    "line4_observations.jsonl",
    "network_summary.json",
    "network_revalidation.jsonl",
    "official_checks.jsonl",
    "panels.jsonl",
    "readings.jsonl",
    "receipts.jsonl",
    "route_receipts.jsonl",
    "service_exceptions.jsonl",
    "station_evidence.jsonl",
    "summary.json",
    "through_checks.jsonl",
    "unmatched_boardings.jsonl",
    "upstream_revisions.jsonl",
    "virtual_links.jsonl",
    "walking_evidence.jsonl",
    "walking_receipts.jsonl",
    "line22_page.json",
}
FILES = (
    ROOT_FILES
    | {"sqlite/manifest.json", "sqlite/beijing.sqlite"}
    | {"assets/" + p for p in ASSETS}
    | {"reports/" + p for p in REPORT_FILES}
)


def safe_member(name):
    return name in FILES


def _checksum(path):
    path.with_suffix(path.suffix + ".sha256").write_text(
        digest(path) + "  " + path.name + "\n", encoding="ascii", newline="\n"
    )


def _check_assets(root, *, assets=ASSETS, apk_name=APK, allowed=FILES):
    manifest = load(root / "sqlite/manifest.json")
    database = root / "sqlite/beijing.sqlite"
    if (
        manifest["inputs"][ASSET] != PIN
        or manifest["database"]["sha256"] != digest(database)
        or manifest["productionPromotionAllowed"] is not False
        or manifest["routingEligible"] is not False
    ):
        raise ValueError("SQLite 与本版发车资料不匹配")
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("pragma integrity_check").fetchall() != [("ok",)]:
            raise ValueError("SQLite 文件校验失败")
        if db.execute("SELECT COUNT(*) FROM transfers WHERE walk_sec IS NULL").fetchone() != (4,):
            raise ValueError("步行秒数缺口不一致")
    with zipfile.ZipFile(root / apk_name) as apk:
        if {p.split("/")[1] for p in apk.namelist() if p.startswith("lib/")} != {
            "arm64-v8a"
        } or apk.testzip():
            raise ValueError("APK 完整性或 ABI 不符")
        for name in assets | {"credits.txt"}:
            expected = Path("apps/mobile/assets") / name
            raw = expected.read_bytes()
            if apk.read("assets/flutter_assets/assets/" + name) != raw or (
                name != "credits.txt"
                and (
                    (root / "assets" / name).read_bytes() != raw
                    or digest(expected) != manifest["inputs"][name]
                )
            ):
                raise ValueError(f"APK、内置数据与 SQLite 来源不一致 {name}")
    for key, record in load(root / "bundle.json")["files"].items():
        if key not in allowed or digest(root / key) != record["sha256"]:
            raise ValueError(f"发布文件摘要有误 {key}")


def _entry(path):
    return dict(path=path.as_posix(), bytes=path.stat().st_size, sha256=digest(path))


def package():
    public_gate(REPORTS)
    build_archive(RELEASE, ASSETS, APK, FILES, REPORTS, REPORT_FILES, ZIP, LOCAL)


def build_archive(root, assets, apk_name, allowed, source, reports, archive, ledger, *, as_of=REVIEW_DATE):
    _check_assets(root, assets=assets, apk_name=apk_name, allowed=allowed)
    for path in root.rglob("*"):
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError("发布目录不能含外部链接")
        if path.is_file() and path.relative_to(root).as_posix() not in allowed:
            raise ValueError(f"存在未登记的本地文件 {path.name}")
    if archive.exists() or Path(str(archive) + ".sha256").exists():
        raise FileExistsError("压缩包或校验文件已存在，请保留已有版本")
    _checksum(root / apk_name)
    shutil.copyfile("apps/mobile/assets/credits.txt", root / "credits.txt")
    (root / "reports").mkdir(exist_ok=True)
    for file in reports:
        shutil.copyfile(source / file, root / "reports" / file)
    if any(not (root / file).is_file() for file in allowed):
        raise ValueError(f"交付物不完整 {sorted(x for x in allowed if not (root/x).is_file())}")
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as package:
        for name in sorted(allowed):
            package.write(root / name, name)
    with zipfile.ZipFile(archive) as package:
        if package.testzip() is not None or set(package.namelist()) != allowed:
            raise ValueError("压缩包校验失败")
    _checksum(archive)
    paths = [root / name for name in sorted(allowed)] + [archive, Path(str(archive) + ".sha256")]
    ledger.write_bytes(
        _jsonl(
            dict(
                **_entry(p),
                licenseStatus="local_research_pending_review",
                asOf=as_of,
                status="local_only_not_distributed",
                productionPromotionAllowed=False,
            )
            for p in paths
        )
    )


def catalog():
    # Older public catalogues include a few mutable entry points, e.g. the
    # live review queue, credits and current regression matrix. Only rebind
    # these shared paths. Historical snapshots stay immutable.
    shared = {
        "apps/mobile/assets/credits.txt",
        "data/sources/network_timetable_review_queue.jsonl",
        "data/sources/network_timetable_review_queue.md",
        "data/sources/network_transfer_review_queue.jsonl",
        "contracts/golden_tests/last_train_reachability_matrix.json",
        "data/sources/last_train_reachability_matrix.md",
        "data/sources/sources.yaml",
        "data/sources/licenses.yaml",
        "data/sources/field_mapping.md",
        "contracts/schemas/last_train_reachability_matrix.schema.json",
        "README.md",
        "apps/mobile/README.md",
    }
    for date in ("2026-12-27", "2026-12-29"):
        path = REPORTS.parent / f"source_manifest_{date}.jsonl"
        entries = rows(path)
        for item in entries:
            p = Path(item["path"])
            if item["path"] in shared:
                item.update(_entry(p))
            elif item["sha256"] != digest(p) or item["bytes"] != p.stat().st_size:
                raise ValueError(f"历史证据发生变化 {p}")
        path.write_bytes(_jsonl(entries))
    files = {
        p: "project_review_summary_underlying_data_rights_pending"
        for p in REPORTS.iterdir()
        if p.is_file() and p.suffix in (".json", ".jsonl", ".md")
    }
    for s in shared | {
        LOCAL.as_posix(),
        "contracts/schemas/network_minute_reference.schema.json",
        "contracts/golden_tests/network_minute_review.json",
        "creativelog/2026-12-31-minute-review.md",
    }:
        files[Path(s)] = "project_metadata_third_party_terms_retained"
    for p in Path("docs/screenshots").glob("minutes-*.png"):
        files[p] = "project_generated_app_screenshot"
    PUBLIC.write_bytes(
        _jsonl(
            dict(**_entry(p), licenseStatus=files[p]) for p in sorted(files, key=lambda x: x.as_posix())
        )
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--catalog-only", action="store_true")
    if not cli.parse_args().catalog_only:
        package()
    catalog()
