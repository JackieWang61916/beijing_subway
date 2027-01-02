"""Build an offline research release. Unknown times and distances stay NULL."""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def build(network_path: Path, timetable_path: Path, output: Path, version: str, *,
          schematic_path=None, station_reference_path=None, loop_reference_path=None, transfer_reference_path=None,
          departure_reference_path=None, minute_reference_path=None, platform_evidence_path=None) -> None:
    network = json.loads(network_path.read_text(encoding="utf8"))
    timetable = json.loads(timetable_path.read_text(encoding="utf8"))
    if timetable.get("productionPromotionAllowed") or timetable.get("routingEligible"):
        raise ValueError("本编译器只接受研究时刻包")
    inputs=timetable.get("inputSha256", {})
    pinned_graph = inputs.get("beijing_route_candidate.json",inputs.get(network_path.name))
    if pinned_graph and pinned_graph != hashlib.sha256(network_path.read_bytes()).hexdigest():
        raise ValueError("时刻表和线路图版本不一致")
    sources=[network_path,timetable_path]
    reference=None
    supplements=[]
    if station_reference_path is not None:
        if not __package__:
            raise ValueError("带站图补充表时请使用 python -m tools.data_pipeline.build_candidate_sqlite_release")
        from .line9_weekend import reference_view
        reference=json.loads(station_reference_path.read_bytes())
        if loop_reference_path is None:
            reference_view(timetable,reference)
        supplements.append(("station_reference","stationReferenceSha256",station_reference_path,reference))
    if loop_reference_path is not None:
        from .line10_loop import ASSET, line10_view
        if loop_reference_path.name!=ASSET:
            raise ValueError("10 号线补充表文件名错误")
        loop=json.loads(loop_reference_path.read_bytes())
        active=line10_view(timetable,loop,station_reference=reference)
        supplements.append(("loop_reference","loopReferenceSha256",loop_reference_path,loop))
    if transfer_reference_path is not None:
        from .transfer_profile import ASSET as TRANSFER_ASSET,validate_reference
        if transfer_reference_path.name!=TRANSFER_ASSET:
            raise ValueError("换乘补充表文件名错误")
        walk=json.loads(transfer_reference_path.read_bytes())
        validate_reference(timetable,walk)
        supplements.append(("transfer_reference","transferReferenceSha256",transfer_reference_path,walk))
    if departure_reference_path is not None:
        from .departure_review import ASSET as DEPARTURE_ASSET,apply_reference
        if departure_reference_path.name!=DEPARTURE_ASSET:
            raise ValueError("13 号线与机场线补充表文件名错误")
        departures=json.loads(departure_reference_path.read_bytes())
        apply_reference(timetable,departures,timetable)
        supplements.append(("departure_reference","departureReferenceSha256",departure_reference_path,departures))
    if minute_reference_path is not None:
        from .minute_review import ASSET as MINUTE_ASSET, apply_minutes
        if minute_reference_path.name!=MINUTE_ASSET or len(supplements)!=4:
            raise ValueError("全网分钟补充表缺少同版配套数据")
        minutes=json.loads(minute_reference_path.read_bytes())
        active=apply_minutes(apply_reference(timetable,departures,active), minutes)
        supplements.append(("minute_reference","minuteReferenceSha256",minute_reference_path,minutes))
    if platform_evidence_path is not None:
        from .platform_evidence import ASSET as PLATFORM, apply_evidence
        if len(supplements)!=5 or platform_evidence_path.name!=PLATFORM:
            raise ValueError("站位证据缺少同版补充表")
        evidence=json.loads(platform_evidence_path.read_bytes())
        if evidence["graphSha256"]!=hashlib.sha256(network_path.read_bytes()).hexdigest():
            raise ValueError("站位证据与线网版本不一致")
        apply_evidence(active,evidence)
        supplements.append(("platform_evidence","platformEvidenceSha256",platform_evidence_path,evidence))
    for _,_,path,document in supplements:
        expected=(json.dumps(document,ensure_ascii=False,separators=(",",":"))+"\n").encode("utf8")
        if path.read_bytes()!=expected:
            raise ValueError(f"站图补充表不是规范的 UTF-8 文件 {path.name}")
        sources.append(path)
    coordinates,colors={},{}
    if schematic_path:
        if __package__:
            from .official_crosscheck import LINES
        else:
            from official_crosscheck import LINES
        schematic=json.loads(schematic_path.read_bytes())
        expected=network["inputs"]["plannerObservations"]["mapSha256"]
        if schematic["source"]["sha256"]!=expected:
            raise ValueError("示意图和线网版本不一致")
        for item in schematic["lines"]:
            line_id=LINES[item["lineCode"]][0]
            colors[line_id]=item["sourceAttributes"]["lc"].replace("0x","#")
            for s in item["stations"]:
                coordinates[line_id,s["stationName"]]=(s["schematicX"],s["schematicY"])
        sources.append(schematic_path)
    # The drawing also marks L11 as a loop. Only a timetable continuation
    # can establish whether a train may cross the end of the displayed line.
    operated={p["lineId"] for p in timetable.get("patterns",[])}
    loops={p["lineId"] for p in timetable.get("patterns",[]) if any(r[1] for r in p["runs"])}
    generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
    output.mkdir(parents=True, exist_ok=True)
    database = output / "beijing.sqlite"
    if database.exists() or (output / "manifest.json").exists():
        raise FileExistsError("请指定新目录，保留已有数据包")
    db = sqlite3.connect(database)
    try:
        db.executescript("""
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE lines (id TEXT PRIMARY KEY, name TEXT NOT NULL, color TEXT,
          avg_wait_sec INTEGER, is_loop INTEGER, fare_type TEXT,
          independent_price_yuan INTEGER);
        CREATE TABLE stations (id TEXT PRIMARY KEY, name TEXT NOT NULL, aliases_json TEXT NOT NULL,
          schematic_x REAL, schematic_y REAL, toilet TEXT, exits_json TEXT, can_board INTEGER);
        CREATE TABLE segments (id TEXT PRIMARY KEY, line_id TEXT NOT NULL, from_station TEXT NOT NULL,
          to_station TEXT NOT NULL, duration_sec INTEGER, distance_meters INTEGER,
          bidirectional INTEGER NOT NULL, accessible INTEGER, path_points_json TEXT NOT NULL,
          evidence_level TEXT NOT NULL, source_id TEXT NOT NULL);
        CREATE TABLE transfers (station_id TEXT NOT NULL, from_line TEXT NOT NULL, to_line TEXT NOT NULL,
          transfer_type TEXT NOT NULL, walk_sec INTEGER, continuous_billing INTEGER,
          accessible INTEGER, tip TEXT, evidence_level TEXT NOT NULL,
          from_node_id TEXT, to_node_id TEXT,
          PRIMARY KEY (station_id, from_line, to_line));
        CREATE TABLE timetable_package (id INTEGER PRIMARY KEY CHECK (id = 1), payload_json TEXT NOT NULL);
        CREATE TABLE candidate_graph (id INTEGER PRIMARY KEY CHECK (id = 1), payload_json TEXT NOT NULL);
        """)
        nodes = {item["id"]: item for item in network["nodes"]}
        line_names = {item["id"]: item["name"] for item in network["lines"]}
        for line_id, name in line_names.items():
            db.execute("INSERT INTO lines VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (line_id, name, colors.get(line_id), None,
                        int(line_id in loops) if line_id in operated else None, None, None))
        for item in nodes.values():
            loc=coordinates.get((item["lineId"],item["name"]),(None,None))
            db.execute("INSERT INTO stations VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (item["id"], item["name"], json.dumps(item.get("aliases", [])),
                        *loc, None, None, item.get("canBoardInCandidate")))
        for index, edge in enumerate(network["rideEdges"]):
            source = nodes[edge["from"]]
            target = nodes[edge["to"]]
            db.execute("INSERT INTO segments VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (f"ride-{index}", source["lineId"], source["id"], target["id"],
                        None, edge.get("distanceM"), 0, None, "[]", "C", "candidate_graph"))
        walks = {(w["fromNode"], w["toNode"]): w for w in timetable.get("walks", [])}
        for edge in network["transferEdges"]:
            if not edge.get("availableForTopologyQuery"):
                continue
            source = nodes[edge["from"]]
            target = nodes[edge["to"]]
            walk = walks.get((source["id"], target["id"]), {})
            db.execute("INSERT INTO transfers VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (source["name"], source["lineId"], target["lineId"],
                        edge.get("transferType", "in_station"), walk.get("seconds"), None, None,
                        "候选估值，分方向和通道开放限制见 timetable_package", "C",
                        source["id"], target["id"]))
        db.execute("INSERT INTO candidate_graph VALUES (1, ?)",
                   (json.dumps(network, ensure_ascii=False, separators=(",", ":")),))
        db.execute("INSERT INTO timetable_package VALUES (1, ?)",
                   (json.dumps(timetable, ensure_ascii=False, separators=(",", ":")),))
        for table,key,path,document in supplements:
            db.execute(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY CHECK (id=1), payload_json TEXT NOT NULL)")
            db.execute(f"INSERT INTO {table} VALUES (1,?)",
                       (json.dumps(document,ensure_ascii=False,separators=(",",":")),))
            db.execute("INSERT INTO meta VALUES (?,?)",(key,hashlib.sha256(path.read_bytes()).hexdigest()))
        db.execute("INSERT INTO meta VALUES (?, ?)", ("cityId", "beijing"))
        db.execute("INSERT INTO meta VALUES (?, ?)", ("version", version))
        db.execute("INSERT INTO meta VALUES (?, ?)", ("schemaVersion", "1.1"))
        db.execute("INSERT INTO meta VALUES (?, ?)", ("generatedAt", generated))
        db.execute("INSERT INTO meta VALUES ('routingEligible','false')")
        db.execute("INSERT INTO meta VALUES ('productionPromotionAllowed','false')")
        db.execute("INSERT INTO meta VALUES ('payloadFormat','candidate_v11')")
        db.commit()
    finally:
        db.close()
    manifest = {
        "city": "beijing",
        "version": version,
        "schemaVersion": "1.1",
        "generatedAt": generated,
        "routingEligible": False,
        "productionPromotionAllowed": False,
        "payloadFormat":"candidate_v11",
        "inputs": {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sources},
        "database": {
            "filename": database.name,
            "sizeBytes": database.stat().st_size,
            "sha256": hashlib.sha256(database.read_bytes()).hexdigest(),
        },
    }
    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--network", type=Path, required=True)
    parser.add_argument("--timetable", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--schematic",type=Path)
    parser.add_argument("--station-reference",type=Path)
    parser.add_argument("--loop-reference",type=Path)
    parser.add_argument("--transfer-reference",type=Path)
    parser.add_argument("--departure-reference",type=Path)
    parser.add_argument("--minute-reference",type=Path)
    parser.add_argument("--platform-evidence",type=Path)
    parser.add_argument("--version", default="beijing-candidate-2026-12-27")
    args = parser.parse_args()
    build(args.network, args.timetable, args.output, args.version,schematic_path=args.schematic,
          station_reference_path=args.station_reference,loop_reference_path=args.loop_reference,
          transfer_reference_path=args.transfer_reference,departure_reference_path=args.departure_reference,
          minute_reference_path=args.minute_reference,platform_evidence_path=args.platform_evidence)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
