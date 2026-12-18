"""Assemble the locally sourced Beijing rail research dataset as SQLite."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

import json5


SCHEMA = """
CREATE TABLE dataset_metadata (key TEXT PRIMARY KEY, value_json TEXT NOT NULL);
CREATE TABLE source_documents (
    role TEXT PRIMARY KEY, path TEXT NOT NULL, sha256 TEXT NOT NULL, provenance_json TEXT NOT NULL
);
CREATE TABLE lines (
    line_id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, mode TEXT NOT NULL,
    operator_map_code TEXT NOT NULL, evidence_json TEXT NOT NULL, schematic_geometry_json TEXT NOT NULL
);
CREATE TABLE line_sections (
    section_name TEXT PRIMARY KEY, line_id TEXT NOT NULL REFERENCES lines,
    source_url TEXT NOT NULL, raw_sha256 TEXT NOT NULL
);
CREATE TABLE line_stations (
    line_station_id TEXT PRIMARY KEY, line_id TEXT NOT NULL REFERENCES lines,
    sequence_index INTEGER NOT NULL, station_name TEXT NOT NULL, external_code TEXT,
    schematic_x REAL, schematic_y REAL, passenger_status TEXT NOT NULL,
    map_evidence_json TEXT NOT NULL, status_evidence_json TEXT NOT NULL,
    UNIQUE (line_id, sequence_index)
);
CREATE TABLE station_distances (
    section_name TEXT NOT NULL REFERENCES line_sections, row_number INTEGER NOT NULL,
    from_station TEXT NOT NULL, to_station TEXT NOT NULL, distance_m INTEGER NOT NULL CHECK (distance_m > 0),
    PRIMARY KEY (section_name, row_number)
);
CREATE TABLE service_candidates (
    line_id TEXT PRIMARY KEY REFERENCES lines, source_json TEXT NOT NULL, payload_json TEXT NOT NULL
);
CREATE TABLE city_reference_payloads (role TEXT PRIMARY KEY, payload_json TEXT NOT NULL);
CREATE TABLE transfer_candidates (
    candidate_id INTEGER PRIMARY KEY, kind TEXT NOT NULL, from_station TEXT, to_station TEXT,
    from_line TEXT, to_line TEXT, from_direction TEXT, to_direction TEXT, source_minutes REAL,
    payload_json TEXT NOT NULL
);
CREATE TABLE fare_rule_candidates (
    candidate_id INTEGER PRIMARY KEY, name TEXT NOT NULL, basis TEXT, currency TEXT, payload_json TEXT NOT NULL
);
CREATE INDEX line_stations_name ON line_stations(station_name);
CREATE INDEX distances_pair ON station_distances(from_station, to_station);
CREATE INDEX transfer_candidates_station ON transfer_candidates(from_station, to_station);
CREATE VIEW station_distance_links AS
    WITH unique_names AS (
        SELECT line_id, station_name, MIN(line_station_id) AS line_station_id
        FROM line_stations GROUP BY line_id, station_name HAVING COUNT(*) = 1
    )
    SELECT s.line_id, d.section_name, d.row_number, d.from_station, d.to_station, d.distance_m,
           origin.line_station_id AS from_line_station_id,
           destination.line_station_id AS to_line_station_id
    FROM station_distances AS d JOIN line_sections AS s USING (section_name)
    LEFT JOIN unique_names AS origin ON origin.line_id = s.line_id AND origin.station_name = d.from_station
    LEFT JOIN unique_names AS destination ON destination.line_id = s.line_id AND destination.station_name = d.to_station;
CREATE VIEW distance_disagreements AS
    SELECT line_id, from_station, to_station, MIN(distance_m) AS min_m, MAX(distance_m) AS max_m
    FROM station_distances JOIN line_sections USING (section_name)
    GROUP BY line_id, from_station, to_station
    HAVING MIN(distance_m) <> MAX(distance_m);
"""


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _index(records, field):
    result = {}
    for record in records:
        value = record[field]
        if not isinstance(value, str) or not value.strip() or value in result:
            raise ValueError(f"字段 {field} 为空或重复: {value!r}")
        result[value] = record
    return result


def _source_coverage(roster, operator_map, distances, candidates):
    lines = _index(roster["lines"], "id")
    _index(roster["lines"], "candidateFile")
    map_names = _index(
        [{"mapName": line["name"].replace("/", ""), "id": line_id} for line_id, line in lines.items()],
        "mapName",
    )
    map_lines = _index(operator_map["lines"], "lineName")
    source_sections = _index(distances["lines"], "lineName")
    candidate_lines = _index(candidates["lines"], "lineFile")
    sections = [
        section
        for line in lines.values()
        for section in line.get("sections", [{"name": line["name"]}])
    ]
    _require_coverage(set(map_names), set(map_lines), "官方地图线路")
    _require_coverage(set(_index(sections, "name")), set(source_sections), "官方站间距区段")
    _require_coverage({line["candidateFile"] for line in lines.values()}, set(candidate_lines), "开源交路候选")
    return lines, map_lines, source_sections, candidate_lines


def _require_coverage(expected, actual, label):
    if expected != actual:
        raise ValueError(
            f"{label}覆盖不一致，缺少 {sorted(expected - actual)}，多出 {sorted(actual - expected)}"
        )


def _station_events(overlay, as_of):
    events = {}
    for event in sorted(overlay["events"], key=lambda item: item["effectiveFrom"]):
        if event["effectiveFrom"] > as_of:
            continue
        if event["entityType"] == "line_station":
            stations = [event]
        elif event["entityType"] == "line_section":
            stations = event.get("stationsInSection", [])
        elif event["entityType"] == "line":
            stations = [station for station in event.get("stations", []) if "status" in station]
        else:
            continue
        for station in stations:
            events[event["lineName"], station["stationName"]] = (station["status"], event)
    return events


def _station_sequence(line, map_line, events):
    stations = list(map_line["stations"])
    line_name = line["name"]
    if len(stations) < 2:
        raise ValueError(f"官方地图缺少站序: {line_name}")
    for notice in line.get("stationNotices", []):
        name = notice["name"]
        if (line_name, name) not in events:
            raise ValueError(f"站点缺少乘客运营状态证据: {line_name} {name}")
        names = [station["stationName"] for station in stations]
        if name in names:
            continue
        left, right = notice["between"]
        for index, pair in enumerate(zip(names, names[1:]), start=1):
            if pair in ((left, right), (right, left)):
                stations.insert(index, {"stationName": name, "placementEvidence": notice})
                break
        else:
            raise ValueError(f"站点邻接证据与官方地图不一致: {line_name} {name}")
    return stations


def _write_reference_candidates(database, references):
    transfers = references.get("github_transfer_candidates", {})
    fare = references.get("github_fare_candidates", {})
    rows = []
    for station_name, candidates in transfers.get("transfers", {}).items():
        rows.extend(("in_station", station_name, station_name, candidate) for candidate in candidates)
    for link in transfers.get("virtual_transfers", []):
        rows.extend(("virtual", link["from_station"], link["to_station"], candidate)
                    for candidate in link["times"])
    database.executemany(
        "INSERT INTO transfer_candidates VALUES (NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            (kind, origin, destination, item["from"], item["to"],
             item.get("from_direction"), item.get("to_direction"), item.get("minutes"), _json(item))
            for kind, origin, destination, item in rows
        ),
    )
    for service in transfers.get("through_trains", []):
        origin, destination = service["lines"]
        database.execute(
            "INSERT INTO transfer_candidates (kind, from_line, to_line, payload_json) VALUES (?, ?, ?, ?)",
            ("through_train", origin, destination, _json(service)),
        )
    database.executemany("INSERT INTO fare_rule_candidates VALUES (NULL, ?, ?, ?, ?)", (
        (item["name"], item.get("basis"), fare.get("currency"), _json(item))
        for item in fare.get("rule_groups", [])
    ))


def _populate(database, roster, operator_map, distances, overlay, candidates, sources, references):
    lines, map_lines, source_sections, candidate_lines = _source_coverage(
        roster, operator_map, distances, candidates
    )
    events = _station_events(overlay, roster["asOf"])

    database.executemany("INSERT INTO dataset_metadata VALUES (?, ?)", [
        ("schema", _json("metromind.beijing_local_rail_dataset.v1")),
        ("cityId", _json(roster["cityId"])),
        ("asOf", _json(roster["asOf"])),
        ("scope", _json(roster.get("scope"))),
        ("coordinates", _json(operator_map.get("coordinateSystem"))),
        ("distanceSemantics", _json(distances.get("directionSemantics", "published_table_order"))),
        ("publicationStatus", _json("local_research_license_review_pending")),
        ("roster", _json(roster)),
        ("operationalOverlay", _json(overlay)),
    ])
    database.executemany("INSERT INTO source_documents VALUES (?, ?, ?, ?)", [
        (role, info["path"], info["sha256"], _json(info.get("provenance", {})))
        for role, info in sources.items()
    ])
    database.executemany("INSERT INTO city_reference_payloads VALUES (?, ?)", [
        (role, _json(payload)) for role, payload in references.items()
    ])
    _write_reference_candidates(database, references)

    for line_id, line in lines.items():
        map_line = map_lines[line["name"].replace("/", "")]
        database.execute("INSERT INTO lines VALUES (?, ?, ?, ?, ?, ?)", (
            line_id, line["name"], line["mode"], map_line["lineCode"], _json(line),
            _json(map_line.get("schematicGeometry", [])),
        ))
        for sequence_index, station in enumerate(_station_sequence(line, map_line, events), start=1):
            name = station["stationName"]
            code = station.get("stationCode")
            identifier = f"{line_id}:code:{code}" if code else f"{line_id}:name:{name}"
            status, evidence = events.get((line["name"], name), ("unverified", None))
            database.execute("INSERT INTO line_stations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (
                identifier, line_id, sequence_index, name, code,
                station.get("schematicX"), station.get("schematicY"), status, _json(station), _json(evidence),
            ))
        for section in line.get("sections", [{"name": line["name"]}]):
            name = section["name"]
            source = source_sections[name]
            rows = source["distances"]
            if not rows:
                raise ValueError(f"官方区段无站间距: {name}")
            database.execute("INSERT INTO line_sections VALUES (?, ?, ?, ?)", (
                name, line_id, source["sourceUrl"], source["rawSha256"],
            ))
            database.executemany("INSERT INTO station_distances VALUES (?, ?, ?, ?, ?)", (
                (name, index, row["fromStation"], row["toStation"], row["distanceM"])
                for index, row in enumerate(rows, start=1)
            ))
        candidate = candidate_lines[line["candidateFile"]]
        database.execute("INSERT INTO service_candidates VALUES (?, ?, ?)", (
            line_id, _json(candidate.get("source", {})), _json(candidate["sourceData"]),
        ))


def build_dataset(output, roster, operator_map, distances, overlay, candidates, *,
                  sources=None, references=None):
    """Validate coverage and replace the local SQLite artifact after integrity checks."""
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".beijing_dataset_", dir=output.parent) as staging:
        database_path = Path(staging) / output.name
        with closing(sqlite3.connect(database_path)) as database:
            database.execute("PRAGMA foreign_keys = ON")
            database.executescript(SCHEMA)
            with database:
                _populate(database, roster, operator_map, distances, overlay, candidates,
                          sources or {}, references or {})
            if database.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("本地数据集完整性检查失败")
            counts = {
                table: database.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in ("lines", "line_sections", "line_stations", "station_distances",
                              "service_candidates", "transfer_candidates", "fare_rule_candidates",
                              "distance_disagreements")
            }
        database_path.replace(output)
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    root = args.root.resolve()
    output = args.output or root / "data/normalized/beijing_rail_dataset.sqlite"
    if output.suffix != ".sqlite" or output.resolve() == (root / "data/releases/beijing.sqlite").resolve():
        parser.error("请指定独立的 .sqlite 候选数据集路径")

    sources = {}

    def read_input(role, path, *, is_json5=False):
        raw = path.read_bytes()
        document = json5.loads(raw.decode("utf-8")) if is_json5 else json.loads(raw)
        provenance = document.get("source") or {
            field: document[field]
            for field in ("sourcePublisher", "licenseStatus", "sourceConfidence", "retrievedOn")
            if field in document
        }
        sources[role] = {
            "path": path.relative_to(root).as_posix(),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "provenance": provenance,
        }
        return document

    try:
        roster = read_input("operating_roster", root / "data/beijing/operating_lines.json")
        normalized = root / "data/normalized"
        operator_map = read_input("operator_map", normalized / "official_operator_map.json")
        distances = read_input("operator_distances", normalized / "official_operator_distances.json")
        overlay = read_input("operational_overlay", normalized / "official_operational_status_overlay.json")
        candidates = read_input("github_line_candidates", normalized / "github_json5_line_candidates.json")
        comparison = read_input("station_reconciliation", normalized / "official_github_reconciliation.json")
        commit = candidates["source"]["commitSha"]
        if len(commit) != 40 or any(c not in "0123456789abcdef" for c in commit):
            raise ValueError("GitHub 快照 commit SHA 无效")
        upstream = root / "data/raw/github/Beijing-Subway-Tools" / commit / "data/beijing"
        references = {
            "github_transfer_candidates": read_input("github_transfer_candidates", upstream / "metadata.json5", is_json5=True),
            "github_fare_candidates": read_input("github_fare_candidates", upstream / "fare_rules.json5", is_json5=True),
            "official_station_code_comparison": comparison,
        }
        for role in ("github_transfer_candidates", "github_fare_candidates"):
            sources[role]["provenance"] = {
                "commitSha": commit, "licenseStatus": "third_party_data_reuse_review_pending",
            }
        counts = build_dataset(output, roster, operator_map, distances, overlay, candidates,
                               sources=sources, references=references)
    except (OSError, ValueError, KeyError, sqlite3.Error) as error:
        parser.error(str(error))
    print(json.dumps(counts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
