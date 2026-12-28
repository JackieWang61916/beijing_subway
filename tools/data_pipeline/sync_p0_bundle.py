"""Install a matched research graph, schematic and timetable into Flutter assets."""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

ASSET_NAMES = ("beijing_route_candidate.json", "official_operator_map.json", "network_timetable.json")
REFERENCE = "line9_weekend_reference.json"


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def sync(bundle: Path, assets: Path):
    manifest = json.loads((bundle / "bundle.json").read_bytes())
    blobs = {}
    use_reference = ("assets/" + REFERENCE) in manifest["files"]
    if not use_reference and ((assets / REFERENCE).exists() or (bundle / "assets" / REFERENCE).exists()):
        raise ValueError("站图补充表缺少同版清单，不能混用")
    for name in (*ASSET_NAMES, REFERENCE) if use_reference else ASSET_NAMES:
        key = "assets/" + name
        record = manifest["files"][key]
        content = (bundle / key).read_bytes()
        if len(content) != record["sizeBytes"] or sha(content) != record["sha256"]:
            raise ValueError(f"数据包校验失败 {name}")
        blobs[name] = content
    graph, schematic, table = [json.loads(blobs[name]) for name in ASSET_NAMES]
    for obj in (manifest, table):
        if obj.get("routingEligible") is not False or obj.get("productionPromotionAllowed") is not False:
            raise ValueError("只接受标明研究用途的离线数据包")
    if (
        table.get("schema") != "metromind.network_timetable.v11"
        or graph.get("schema") != "metromind.beijing_route_candidate.v1"
        or table["inputSha256"][ASSET_NAMES[0]] != sha(blobs[ASSET_NAMES[0]])
    ):
        raise ValueError("时刻与路网版本不匹配")
    map_pin = graph.get("inputs", {}).get("plannerObservations", {}).get("mapSha256")
    if map_pin and schematic.get("source", {}).get("sha256") != map_pin:
        raise ValueError("运营商示意图版本不匹配")
    if use_reference:
        from .line9_weekend import reference_view

        reference_view(table, json.loads(blobs[REFERENCE]))

    assets.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=assets.parent, prefix=".metro-incoming-") as tmp:
        incoming = Path(tmp) / "incoming"
        incoming.mkdir()
        backup = Path(tmp) / "previous"
        backup.mkdir()
        changed = []
        for name, blob in blobs.items():
            old = assets / name
            if old.is_symlink() or (old.exists() and not old.is_file()):
                raise ValueError(f"目标必须是普通文件 {name}")
            if old.exists():
                before = old.read_bytes()
                if before == blob:
                    continue
                (backup / name).write_bytes(before)
            (incoming / name).write_bytes(blob)
            changed.append(name)
        installed = []
        try:
            for name in changed:
                (incoming / name).replace(assets / name)
                installed.append(name)
            if any((assets / name).read_bytes() != blob for name, blob in blobs.items()):
                raise OSError("安装后校验失败")
        except BaseException:
            for name in reversed(installed):
                if (backup / name).is_file():
                    (backup / name).replace(assets / name)
                else:
                    (assets / name).unlink()
            raise
    return len(changed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--assets", type=Path, default=Path("apps/mobile/assets"))
    options = parser.parse_args()
    print(f"已校验内置资产，更新 {sync(options.bundle,options.assets)} 份。")
