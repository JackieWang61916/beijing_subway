"""Verify what is public without requiring the private APK, DB or source images."""

import json
from pathlib import Path

from tools.data_pipeline.p0_refresh import digest, rows

ROOT=Path("data/sources")


def test_public_receipts_are_bound_and_the_local_package_is_not_a_public_source():
    files=rows(ROOT/"source_manifest_2026-12-29.jsonl")
    seen=set()
    for row in files:
        rel=row["path"]
        path=Path(rel)
        assert not rel.startswith(("data/releases","data/staging"))
        assert not path.is_absolute() and ".." not in path.parts and rel not in seen
        assert path.stat().st_size==row["bytes"] and digest(path)==row["sha256"],rel
        assert row["licenseStatus"]
        seen.add(rel)
    for folder in ("line10_2026-12-29","network_2026-12-29","station_trials_2026-12-29"):
        assert all(f.as_posix() in seen for f in (ROOT/folder).iterdir() if f.is_file())
    assert "contracts/golden_tests/line10_loop.json" in seen
    assert "apps/mobile/assets/credits.txt" in seen
    assert "data/sources/network_timetable_review_queue.jsonl" in seen
    assert "data/sources/network_package_manifest_2026-12-29.jsonl" in seen


def test_package_digest_agrees_with_checked_schedules_if_available():
    entries=rows(ROOT/"network_package_manifest_2026-12-29.jsonl")
    cert=json.loads((ROOT/"network_2026-12-29/route_quality.json").read_bytes())
    prefix="data/releases/beijing-p0-2026-12-29-network/"
    files={row["path"]:row["sha256"]for row in entries}
    assert len(entries)==len(files)
    for f in entries:
        assert f["status"]=="local_only_not_distributed" and not f["productionPromotionAllowed"]
        path=Path(f["path"])
        if path.exists():
            assert path.stat().st_size==f["bytes"] and digest(path)==f["sha256"]
    for key,sha in {**cert["sourceSha256"],"network_transfer_reference.json":cert["transferReferenceSha256"]}.items():
        assert files[prefix+"assets/"+key]==sha
    assert files[prefix+"sqlite/beijing.sqlite"]
    assert files[prefix+"MetroMind-0.3.3-p0-network-arm64.apk"]
    assert files["data/releases/MetroMind-Beijing-P0-Network-20261229.zip"]

def test_line13_airport_manifest_pins_every_public_source_and_the_local_sqlite():
    public=rows(ROOT/'source_manifest_2026-12-29.jsonl')
    names={r["path"]for r in public}
    assert all(p.as_posix()in names for p in (ROOT/"line13_airport_2026-12-29").iterdir()if p.is_file())
    file=ROOT/"departure_package_manifest_2026-12-29.jsonl"
    assert file.as_posix()in names
    assert "contracts/golden_tests/line13_airport.json"in names
    assert "contracts/schemas/line13_airport_reference.schema.json"in names
    catalog=rows(file)
    bound={r["path"]:r["sha256"]for r in catalog}
    assert len(bound)==len(catalog)
    base="data/releases/beijing-p0-2026-12-29-13-airport/"
    summary=json.loads((ROOT/"line13_airport_2026-12-29/summary.json").read_bytes())
    assert bound[base+"assets/line13_airport_reference.json"]==summary["referenceSha256"]
    assert bound[base+"assets/network_timetable.json"]==summary["baseTimetableSha256"]
    for required in ("last_train.html","departures.html","event_decisions.csv","changed_cutoffs.csv",
                "sqlite/beijing.sqlite","sqlite/manifest.json","MetroMind-0.3.3-p0-13-airport-arm64.apk"):
        assert base+required in bound
    assert "data/releases/MetroMind-Beijing-P0-13-Airport-20261229.zip" in bound
    for item in catalog:
        p=Path(item["path"])
        assert not item["productionPromotionAllowed"] and item["status"]=="local_only_not_distributed"
        if p.is_file():
            assert digest(p)==item["sha256"] and p.stat().st_size==item["bytes"]
