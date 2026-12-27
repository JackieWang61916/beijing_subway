import hashlib
import json
from pathlib import Path

import pytest

from tools.data_pipeline.sync_p0_bundle import ASSET_NAMES, sync


def fixture(tmp_path):
    bundle = tmp_path / "research"
    assets = tmp_path / "app"
    (bundle / "assets").mkdir(parents=True)
    assets.mkdir()
    files = {}
    graph = b'{"schema":"metromind.beijing_route_candidate.v1"}'
    pin = hashlib.sha256(graph).hexdigest()
    for name, blob in zip(
        ASSET_NAMES,
        (
            graph,
            b'{"schema":"map"}',
            json.dumps(
                {
                    "schema": "metromind.network_timetable.v11",
                    "routingEligible": False,
                    "productionPromotionAllowed": False,
                    "inputSha256": {"beijing_route_candidate.json": pin},
                }
            ).encode(),
        ),
        strict=True,
    ):
        (bundle / "assets" / name).write_bytes(blob)
        files["assets/" + name] = {"sizeBytes": len(blob), "sha256": hashlib.sha256(blob).hexdigest()}
        (assets / name).write_bytes(b"previous")
    (bundle / "bundle.json").write_text(
        json.dumps({"files": files, "productionPromotionAllowed": False, "routingEligible": False}),
        encoding="utf8",
    )
    return bundle, assets


def test_stale_or_changed_timetable_is_rejected_before_any_asset_changes(tmp_path):
    bundle, assets = fixture(tmp_path)
    (bundle / "assets" / ASSET_NAMES[-1]).write_bytes(b"stale")
    with pytest.raises(ValueError):
        sync(bundle, assets)
    assert all((assets / name).read_bytes() == b"previous" for name in ASSET_NAMES)


def test_sync_only_installs_the_three_consistent_files(tmp_path):
    bundle, assets = fixture(tmp_path)
    (assets / "credits.txt").write_text("keep", encoding="utf8")
    sync(bundle, assets)
    assert all(
        (assets / name).read_bytes() == (bundle / "assets" / name).read_bytes() for name in ASSET_NAMES
    )
    assert (assets / "credits.txt").read_text(encoding="utf8") == "keep"
    sync(bundle, assets)
    assert len(list(assets.iterdir())) == 4


def test_mid_sync_failure_restores_old_files(tmp_path, monkeypatch):
    bundle, assets = fixture(tmp_path)
    replace = Path.replace

    def fail_second(self, target):
        if self.name == ASSET_NAMES[1] and self.parent.name == "incoming":
            raise OSError("busy")
        return replace(self, target)

    monkeypatch.setattr(Path, "replace", fail_second)
    with pytest.raises(OSError):
        sync(bundle, assets)
    assert all((assets / name).read_bytes() == b"previous" for name in ASSET_NAMES)
