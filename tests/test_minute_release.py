"""Check the public provenance catalogue without publishing the private research package."""

from pathlib import Path
import hashlib
import json
import zipfile

from tools.data_pipeline.minute_review import REPORTS, PIN
from tools.data_pipeline.p0_refresh import digest, rows


def test_public_provenance_uses_only_repo_files_and_hashes_every_report():
    docs = rows(REPORTS.parent / "source_manifest_2026-12-31.jsonl")
    paths = {q["path"] for q in docs}
    assert len(paths) == len(docs)
    for doc in docs:
        path = Path(doc["path"])
        assert not path.is_absolute() and ".." not in path.parts
        assert not doc["path"].startswith(("data/releases/", "data/staging/", "design/"))
        assert doc["licenseStatus"] and path.stat().st_size == doc["bytes"]
        assert digest(path) == doc["sha256"], doc["path"]
    assert all(f.as_posix() in paths for f in REPORTS.iterdir() if f.is_file())
    assert {
        "contracts/schemas/network_minute_reference.schema.json",
        "contracts/golden_tests/network_minute_review.json",
        "data/sources/network_transfer_review_queue.jsonl",
        "contracts/golden_tests/last_train_reachability_matrix.json",
        "data/sources/network_timetable_review_queue.jsonl",
        "data/sources/minute_package_manifest_2026-12-31.jsonl",
    } <= paths


def test_release_catalogue_covers_app_sqlite_lookups_and_offline_clock():
    private = rows(REPORTS.parent / "minute_package_manifest_2026-12-31.jsonl")
    files = {r["path"]: r["sha256"] for r in private}
    assert len(files) == len(private)
    base = "data/releases/beijing-p0-2026-12-31-minutes/"
    apk = "MetroMind-0.3.3-p0-minutes-arm64.apk"
    package = "data/releases/MetroMind-Beijing-P0-Minutes-20261231.zip"
    assert files[base + "assets/network_minute_reference.json"] == PIN
    checks = json.loads((REPORTS / "estimated_cutoffs.json").read_bytes())
    for k, v in {
        **checks["sourceSha256"],
        "network_transfer_reference.json": checks["transferReferenceSha256"],
    }.items():
        assert files[base + "assets/" + k] == v
    for item in (
        "departures.html",
        "last_train.html",
        "latest_departures.csv",
        "event_decisions.csv",
        "walking_comparison.csv",
        "walking_sensitivity.jsonl",
        "sqlite/manifest.json",
        "sqlite/beijing.sqlite",
        apk,
    ):
        assert files[base + item]
    assert files[package] and files[package + ".sha256"]
    for obj in private:
        assert obj["status"] == "local_only_not_distributed" and not obj["productionPromotionAllowed"]
        path = Path(obj["path"])
        assert obj["path"].startswith(base) or obj["path"] in (package, package + ".sha256")
        if path.is_file():
            assert obj["bytes"] == path.stat().st_size and digest(path) == obj["sha256"], path
    if Path(package).exists():
        with zipfile.ZipFile(package) as z:
            assert z.testzip() is None
            assert len(z.namelist()) == len(files) - 2
            for name in z.namelist():
                assert ".." not in Path(name).parts and not Path(name).is_absolute()
                assert hashlib.sha256(z.read(name)).hexdigest() == files[base + name]
        with zipfile.ZipFile(base + apk) as z:
            assert {n.split("/")[1] for n in z.namelist() if n.startswith("lib/")} == {"arm64-v8a"}
            for path, sha in files.items():
                if path.startswith(base + "assets/"):
                    file = "assets/flutter_assets/" + path[len(base) :]
                    assert hashlib.sha256(z.read(file)).hexdigest() == sha


def test_local_catalogue_fails_closed_for_source_files_and_keys():
    from tools.data_pipeline.minute_delivery import safe_member

    for name in (
        "assets/network_minute_reference.json",
        "sqlite/manifest.json",
        "reports/decisions.jsonl",
        "MetroMind-0.3.3-p0-minutes-arm64.apk",
    ):
        assert safe_member(name)
    for name in (
        "../x",
        "keys/my.keystore",
        "reports/probe/001.json",
        "assets/untested.json",
        "raw/1.jpg",
        "reports/.env",
        "reports/000.html",
        "debug.apk",
        "/file",
        "assets/a.txt",
        "reports/../report.md",
    ):
        assert not safe_member(name)
