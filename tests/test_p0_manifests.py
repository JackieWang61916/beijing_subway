"""The public build record must bind the released clocks to every audit result."""

import hashlib
import json
from pathlib import Path

from tools.data_pipeline.p0_refresh import PUBLIC, digest, rows


def test_public_evidence_files_and_recorded_app_version_match():
    receipts = rows(PUBLIC.parent / "source_manifest_2026-12-27.jsonl")
    recorded = {r["path"]: r for r in receipts}
    assert len(recorded) == len(receipts)
    for name, r in recorded.items():
        path = Path(name)
        assert digest(path) == r["sha256"] and path.stat().st_size == r["bytes"]
        assert r["licenseStatus"]
    assert all(q.as_posix() in recorded for q in PUBLIC.iterdir() if q.is_file())
    manifest = rows(PUBLIC.parent / "local_package_manifest_2026-12-27.jsonl")
    files = {r["path"]: r["sha256"] for r in manifest}
    table = files["apps/mobile/assets/network_timetable.json"]
    matrix = json.loads(Path("contracts/golden_tests/last_train_reachability_matrix.json").read_bytes())
    assert matrix["timetableSha256"] == table
    all_pairs = json.loads((PUBLIC / "all_station_cutoffs.json").read_bytes())
    assert all_pairs["sourceSha256"]["network_timetable.json"] == table
    assert files["data/releases/beijing-p0-2026-12-27/latest_departures.csv"] == all_pairs["csvSha256"]
    assert all(r["productionPromotionAllowed"] is False for r in manifest)
    for name, r in files.items():
        path = Path(name)
        if path.is_file():
            assert hashlib.sha256(path.read_bytes()).hexdigest() == r
