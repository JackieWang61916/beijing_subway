"""Validate the metro network and compile a portable SQLite release."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import tempfile
import uuid
from collections import defaultdict, deque
from pathlib import Path
from typing import Any


def validate_network(data: dict[str, Any]) -> None:
    """Validate IDs, positive segment weights, topology, and transfer edges.

    A ``ValueError`` contains all discovered issues so callers can show one
    useful report.  The command-line entry point turns it into a non-zero exit.
    """

    errors: list[str] = []
    lines = data.get("lines")
    stations = data.get("stations")
    segments = data.get("segments")
    transfers = data.get("transfers")
    if not isinstance(lines, list) or not isinstance(stations, list):
        raise ValueError("数据必须包含 lines 和 stations 数组")
    if not isinstance(segments, list) or not isinstance(transfers, list):
        raise ValueError("数据必须包含 segments 和 transfers 数组")

    line_ids = {line.get("id") for line in lines}
    station_ids = {station.get("id") for station in stations}
    line_ids.discard(None)
    station_ids.discard(None)
    if len(line_ids) != len(lines):
        errors.append("线路 id 缺失或重复")
    if len(station_ids) != len(stations):
        errors.append("站点 id 缺失或重复")

    adjacency: dict[str, set[str]] = defaultdict(set)
    active_nodes: set[str] = set()
    segment_ids: set[str] = set()
    for segment in segments:
        segment_id = segment.get("id", "<unknown>")
        if not isinstance(segment_id, str) or not segment_id or segment_id in segment_ids:
            errors.append(f"区间 id 缺失或重复: {segment_id}")
        else:
            segment_ids.add(segment_id)
        line_id = segment.get("lineId")
        from_station = segment.get("fromStation")
        to_station = segment.get("toStation")
        if line_id not in line_ids:
            errors.append(f"未知线路: {line_id} (segment: {segment_id})")
        if from_station not in station_ids or to_station not in station_ids:
            errors.append(f"未知站点引用 (segment: {segment_id})")
        if "accessible" in segment and not isinstance(segment["accessible"], bool):
            errors.append(f"区间无障碍属性 accessible 必须为布尔值 (segment: {segment_id})")
        if "bidirectional" in segment and not isinstance(segment["bidirectional"], bool):
            errors.append(f"区间 bidirectional 必须为布尔值 (segment: {segment_id})")
        duration = segment.get("durationSec")
        distance = segment.get("distanceMeters")
        if (
            type(duration) is not int
            or type(distance) is not int
            or duration <= 0
            or distance <= 0
        ):
            errors.append(f"区间耗时或里程必须为正整数 (segment: {segment_id})")
        if line_id is None or from_station is None or to_station is None:
            continue
        source_node = f"{from_station}@{line_id}"
        target_node = f"{to_station}@{line_id}"
        active_nodes.update((source_node, target_node))
        adjacency[source_node].add(target_node)
        if segment.get("bidirectional", False):
            adjacency[target_node].add(source_node)

    transfer_edges: set[tuple[str, str, str]] = set()
    for transfer in transfers:
        station_id = transfer.get("stationId")
        from_line = transfer.get("fromLine")
        to_line = transfer.get("toLine")
        transfer_key = (station_id, from_line, to_line)
        if transfer_key in transfer_edges:
            errors.append(f"换乘边重复: {station_id} {from_line} -> {to_line}")
        transfer_edges.add(transfer_key)
        transfer_type = transfer.get("transferType")
        if transfer_type not in {"in_station", "virtual", "through_running"}:
            errors.append(f"换乘类型无效: {transfer_type} ({station_id})")
        for flag in ("accessible", "continuousBilling"):
            if flag not in transfer or not isinstance(transfer[flag], bool):
                errors.append(f"换乘属性 {flag} 必须为布尔值: {station_id}")
        if station_id not in station_ids:
            errors.append(f"换乘引用未知站点: {station_id}")
        if from_line not in line_ids or to_line not in line_ids:
            errors.append(f"换乘引用未知线路: {from_line} -> {to_line}")
        walk_sec = transfer.get("walkSec")
        if type(walk_sec) is not int or walk_sec < 0:
            errors.append(f"换乘步行时间必须为非负整数: {station_id}")
            walk_sec = None
        if transfer_type == "through_running" and walk_sec != 0:
            errors.append(f"贯通运营边 walkSec 必须为 0: {station_id}")
        if station_id is None or from_line is None or to_line is None:
            continue
        source_node = f"{station_id}@{from_line}"
        target_node = f"{station_id}@{to_line}"
        if source_node not in active_nodes or target_node not in active_nodes:
            errors.append(f"换乘节点未关联任何运行区间: {source_node} -> {target_node}")
        adjacency[source_node].add(target_node)

    used_stations = {node.split("@", 1)[0] for node in active_nodes}
    orphan_stations = station_ids - used_stations
    if orphan_stations:
        errors.append(f"存在孤立站点: {sorted(orphan_stations)}")

    if active_nodes:
        undirected: dict[str, set[str]] = defaultdict(set)
        for source, targets in adjacency.items():
            for target in targets:
                undirected[source].add(target)
                undirected[target].add(source)
        start = next(iter(active_nodes))
        visited = {start}
        queue = deque([start])
        while queue:
            current = queue.popleft()
            for target in undirected[current]:
                if target not in visited:
                    visited.add(target)
                    queue.append(target)
        unreachable = active_nodes - visited
        if unreachable:
            errors.append(f"路网存在不连通子图，未覆盖节点: {sorted(unreachable)}")

    if errors:
        raise ValueError("数据校验失败:\n" + "\n".join(f"  - {error}" for error in errors))


def build_sqlite(data: dict[str, Any], output_db: str | Path) -> None:
    """Compile to a sibling temporary file and atomically replace the release."""

    validate_network(data)
    output_path = Path(output_db)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        prefix=f".{output_path.name}.",
        suffix=".tmp",
        dir=output_path.parent,
        delete=False,
    ) as temporary:
        temporary_path = Path(temporary.name)

    try:
        _build_sqlite_contents(data, temporary_path)
        temporary_path.replace(output_path)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise


def _build_sqlite_contents(data: dict[str, Any], output_path: Path) -> None:
    connection = sqlite3.connect(output_path)
    try:
        connection.executescript(
            """
            CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE lines (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                color TEXT NOT NULL,
                avg_wait_sec INTEGER NOT NULL,
                is_loop INTEGER NOT NULL,
                fare_type TEXT NOT NULL,
                independent_price_yuan INTEGER NOT NULL
            );
            CREATE TABLE stations (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                aliases_json TEXT NOT NULL,
                schematic_x REAL NOT NULL,
                schematic_y REAL NOT NULL,
                toilet TEXT,
                exits_json TEXT NOT NULL
            );
            CREATE TABLE segments (
                id TEXT PRIMARY KEY,
                line_id TEXT NOT NULL,
                from_station TEXT NOT NULL,
                to_station TEXT NOT NULL,
                duration_sec INTEGER NOT NULL,
                distance_meters INTEGER NOT NULL,
                bidirectional INTEGER NOT NULL,
                accessible INTEGER,
                path_points_json TEXT NOT NULL,
                evidence_level TEXT NOT NULL,
                source_id TEXT NOT NULL
            );
            CREATE TABLE transfers (
                station_id TEXT NOT NULL,
                from_line TEXT NOT NULL,
                to_line TEXT NOT NULL,
                transfer_type TEXT NOT NULL,
                walk_sec INTEGER NOT NULL,
                continuous_billing INTEGER NOT NULL,
                accessible INTEGER NOT NULL,
                tip TEXT,
                evidence_level TEXT NOT NULL,
                PRIMARY KEY (station_id, from_line, to_line)
            );
            CREATE TABLE timetable_package (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                payload_json TEXT NOT NULL
            );
            CREATE INDEX idx_segments_from ON segments(from_station, line_id);
            CREATE INDEX idx_transfers_station ON transfers(station_id, from_line);
            """
        )
        cursor = connection.cursor()
        for key, value in data["meta"].items():
            cursor.execute("INSERT INTO meta VALUES (?, ?)", (key, str(value)))
        cursor.execute(
            "INSERT INTO meta VALUES (?, ?)",
            ("fare_rules_json", json.dumps(data.get("fareRules", {}), ensure_ascii=False, separators=(",", ":"))),
        )
        cursor.executemany(
            "INSERT INTO lines VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                (
                    line["id"],
                    line["name"],
                    line["color"],
                    line["avgWaitSec"],
                    int(line["isLoop"]),
                    line["fareType"],
                    line["independentPriceYuan"],
                )
                for line in data["lines"]
            ),
        )
        cursor.executemany(
            "INSERT INTO stations VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                (
                    station["id"],
                    station["name"],
                    json.dumps(station.get("aliases", []), ensure_ascii=False),
                    station["schematicX"],
                    station["schematicY"],
                    station.get("toilet", ""),
                    json.dumps(station.get("exits", []), ensure_ascii=False),
                )
                for station in data["stations"]
            ),
        )
        cursor.executemany(
            "INSERT INTO segments VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                (
                    segment["id"],
                    segment["lineId"],
                    segment["fromStation"],
                    segment["toStation"],
                    segment["durationSec"],
                    segment["distanceMeters"],
                    int(segment.get("bidirectional", False)),
                    (
                        int(segment["accessible"])
                        if segment.get("accessible") is not None
                        else None
                    ),
                    json.dumps(segment.get("pathPoints", []), ensure_ascii=False),
                    segment["evidenceLevel"],
                    segment["sourceId"],
                )
                for segment in data["segments"]
            ),
        )
        cursor.executemany(
            "INSERT INTO transfers VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                (
                    transfer["stationId"],
                    transfer["fromLine"],
                    transfer["toLine"],
                    transfer["transferType"],
                    transfer["walkSec"],
                    int(transfer["continuousBilling"]),
                    int(transfer["accessible"]),
                    transfer.get("tip", ""),
                    transfer["evidenceLevel"],
                )
                for transfer in data["transfers"]
            ),
        )
        timetable_payload = data.get("timetablePackage")
        if timetable_payload is not None:
            cursor.execute(
                "INSERT INTO timetable_package VALUES (1, ?)",
                (json.dumps(timetable_payload, ensure_ascii=False, separators=(",", ":")),),
            )
        connection.commit()
    finally:
        connection.close()


def write_manifest(data: dict[str, Any], db_path: str | Path, manifest_path: str | Path) -> None:
    """Write release metadata and the database SHA-256 digest."""

    database_path = Path(db_path)
    manifest_file = Path(manifest_path)
    if not database_path.is_file():
        raise FileNotFoundError(database_path)
    manifest_file.parent.mkdir(parents=True, exist_ok=True)
    manifest = {
        "city": data["meta"]["cityId"],
        "version": data["meta"]["version"],
        "schemaVersion": data["meta"]["schemaVersion"],
        "generatedAt": data["meta"]["generatedAt"],
        "database": {
            "filename": database_path.name,
            "sizeBytes": database_path.stat().st_size,
            "sha256": hashlib.sha256(database_path.read_bytes()).hexdigest(),
        },
    }
    payload = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        prefix=f".{manifest_file.name}.",
        suffix=".tmp",
        dir=manifest_file.parent,
        delete=False,
    ) as temporary:
        temporary.write(payload)
        temporary_path = Path(temporary.name)
    try:
        temporary_path.replace(manifest_file)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise


def build_release(
    data: dict[str, Any],
    database_path: str | Path,
    manifest_path: str | Path,
) -> None:
    """Build and swap a complete database/manifest release directory."""

    database_file = Path(database_path)
    manifest_file = Path(manifest_path)
    release_dir = database_file.parent
    if manifest_file.parent.resolve() != release_dir.resolve():
        raise ValueError("SQLite 与 manifest 必须位于同一发布目录")
    if database_file.name == manifest_file.name:
        raise ValueError("SQLite 与 manifest 文件名不能相同")
    resolved_release_dir = release_dir.resolve()
    if resolved_release_dir == resolved_release_dir.parent:
        raise ValueError("不能将文件系统根目录作为发布目录")
    if release_dir.exists() and not release_dir.is_dir():
        raise ValueError(f"发布路径不是目录: {release_dir}")

    release_dir.parent.mkdir(parents=True, exist_ok=True)
    staging_dir = Path(
        tempfile.mkdtemp(
            prefix=f".{release_dir.name}.staging-",
            dir=release_dir.parent,
        )
    )
    backup_dir = release_dir.with_name(
        f".{release_dir.name}.backup-{uuid.uuid4().hex}"
    )
    try:
        staged_database = staging_dir / database_file.name
        staged_manifest = staging_dir / manifest_file.name
        build_sqlite(data, staged_database)
        write_manifest(data, staged_database, staged_manifest)

        had_previous_release = release_dir.exists()
        if had_previous_release:
            release_dir.replace(backup_dir)
        try:
            staging_dir.replace(release_dir)
        except BaseException:
            if had_previous_release and backup_dir.exists():
                backup_dir.replace(release_dir)
            raise

        if backup_dir.exists():
            shutil.rmtree(backup_dir)
    finally:
        if staging_dir.exists():
            shutil.rmtree(staging_dir)


def _default_paths() -> tuple[Path, Path, Path]:
    base = Path(__file__).resolve().parents[2]
    source = base / "data" / "beijing" / "network.json"
    output_dir = base / "data" / "releases"
    return source, output_dir / "beijing.sqlite", output_dir / "manifest.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="network JSON input")
    parser.add_argument("--database", type=Path, help="SQLite output path")
    parser.add_argument("--manifest", type=Path, help="manifest output path")
    args = parser.parse_args(argv)
    default_source, default_database, default_manifest = _default_paths()
    source = args.source or default_source
    database = args.database or default_database
    manifest = args.manifest or default_manifest
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
        build_release(data, database, manifest)
    except (OSError, json.JSONDecodeError, ValueError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
