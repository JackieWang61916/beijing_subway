"""Build an importable SQLite release from the checked-in local candidate assets."""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path


def build(network_path: Path, timetable_path: Path, output: Path, version: str) -> None:
    network = json.loads(network_path.read_text(encoding="utf8"))
    timetable = json.loads(timetable_path.read_text(encoding="utf8"))
    output.mkdir(parents=True, exist_ok=True)
    database = output / "beijing.sqlite"
    if database.exists(): database.unlink()
    db = sqlite3.connect(database)
    try:
        db.executescript("""
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE lines (id TEXT PRIMARY KEY, name TEXT NOT NULL, color TEXT NOT NULL,
          avg_wait_sec INTEGER NOT NULL, is_loop INTEGER NOT NULL, fare_type TEXT NOT NULL,
          independent_price_yuan INTEGER NOT NULL);
        CREATE TABLE stations (id TEXT PRIMARY KEY, name TEXT NOT NULL, aliases_json TEXT NOT NULL,
          schematic_x REAL NOT NULL, schematic_y REAL NOT NULL, toilet TEXT, exits_json TEXT NOT NULL);
        CREATE TABLE segments (id TEXT PRIMARY KEY, line_id TEXT NOT NULL, from_station TEXT NOT NULL,
          to_station TEXT NOT NULL, duration_sec INTEGER NOT NULL, distance_meters INTEGER NOT NULL,
          bidirectional INTEGER NOT NULL, accessible INTEGER, path_points_json TEXT NOT NULL,
          evidence_level TEXT NOT NULL, source_id TEXT NOT NULL);
        CREATE TABLE transfers (station_id TEXT NOT NULL, from_line TEXT NOT NULL, to_line TEXT NOT NULL,
          transfer_type TEXT NOT NULL, walk_sec INTEGER NOT NULL, continuous_billing INTEGER NOT NULL,
          accessible INTEGER NOT NULL, tip TEXT, evidence_level TEXT NOT NULL,
          from_node_id TEXT, to_node_id TEXT,
          PRIMARY KEY (station_id, from_line, to_line));
        CREATE TABLE timetable_package (id INTEGER PRIMARY KEY CHECK (id = 1), payload_json TEXT NOT NULL);
        """)
        nodes = {item["id"]: item for item in network["nodes"]}
        line_names = {item["id"]: item["name"] for item in network["lines"]}
        for line_id, name in line_names.items():
            db.execute("INSERT INTO lines VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (line_id, name, "#5576AA", 300, 0, "standard", 0))
        for item in nodes.values():
            db.execute("INSERT INTO stations VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (item["id"], item["name"], "[]", 0, 0, None, "[]"))
        for index, edge in enumerate(network["rideEdges"]):
            source = nodes[edge["from"]]
            target = nodes[edge["to"]]
            db.execute("INSERT INTO segments VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (f"ride-{index}", source["lineId"], source["id"], target["id"],
                        60, 1, 0, None, "[]", "C", "candidate_graph"))
        for edge in network["transferEdges"]:
            source = nodes[edge["from"]]
            target = nodes[edge["to"]]
            db.execute("INSERT OR IGNORE INTO transfers VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (source["name"], source["lineId"], target["lineId"],
                        edge.get("transferType", "in_station"), 0, 1, 0,
                        "候选包仅提供拓扑，步行时间见 timetable_package", "C",
                        source["id"], target["id"]))
        db.execute("INSERT INTO timetable_package VALUES (1, ?)",
                   (json.dumps(timetable, ensure_ascii=False, separators=(",", ":")),))
        db.execute("INSERT INTO meta VALUES (?, ?)", ("cityId", "beijing"))
        db.execute("INSERT INTO meta VALUES (?, ?)", ("version", version))
        db.execute("INSERT INTO meta VALUES (?, ?)", ("schemaVersion", "1.1"))
        db.execute("INSERT INTO meta VALUES (?, ?)", ("generatedAt", "2026-12-19T00:00:00+08:00"))
        db.commit()
    finally:
        db.close()
    manifest = {
        "city": "beijing",
        "version": version,
        "schemaVersion": "1.1",
        "generatedAt": "2026-12-19T00:00:00+08:00",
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
    parser.add_argument("--version", default="beijing-candidate-2026-12-19")
    args = parser.parse_args()
    build(args.network, args.timetable, args.output, args.version)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
