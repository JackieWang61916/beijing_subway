"""Build a reversible, provenance-preserving fastest-route data fusion prototype.

This module never edits data/raw, data/normalized, or data/beijing. It creates:
- an immutable, hash-indexed baseline snapshot of the current data inputs;
- a separate staging bundle containing topology, operator ride-time observations,
  timetable candidates, directional transfer-time candidates and comparison reports.

No candidate is silently promoted to production routing weights.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET


from .beijing_route_candidate import attach_planner_observations, build_candidate
from .operator_route_observations import read_archive


BASELINE_VERSION = "2026-12-10-v0"
FUSION_VERSION = "metromind.fastest_route_fusion.v1"
DEFAULT_BASELINE = Path("data/baselines") / BASELINE_VERSION
DEFAULT_STAGING = Path("data/staging/fastest_route") / BASELINE_VERSION
DEFAULT_DATABASE = Path("data/normalized/beijing_rail_dataset.sqlite")
DEFAULT_REVIEW = Path("data/sources/beijing_route_reconciliation_2026-12-08.json")
DEFAULT_ARCHIVE = Path("data/raw/bjsubway_route_observations/full")
DEFAULT_XML = Path("data/raw/bjsubway_map/beijing.xml")
DEFAULT_RAW_MANIFEST = Path("data/raw/source-manifest.json")

BASELINE_INPUTS = (
    Path("data/raw"),
    Path("data/normalized"),
    Path("data/sources"),
    Path("data/beijing"),
    Path("data/releases"),
    Path("contracts"),
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _inventory(root: Path, relative_roots: tuple[Path, ...]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for relative_root in relative_roots:
        source = root / relative_root
        if not source.exists():
            continue
        for path in sorted(source.rglob("*")):
            if path.is_symlink() or not path.is_file() or "__pycache__" in path.parts:
                continue
            records.append({
                "path": path.relative_to(root).as_posix(),
                "sizeBytes": path.stat().st_size,
                "sha256": sha256_file(path),
            })
    return records


def create_baseline(root: Path, destination: Path) -> dict[str, Any]:
    """Copy the current source/candidate data into a new, immutable snapshot."""
    root = root.resolve()
    destination = destination.resolve()
    if destination.exists():
        raise FileExistsError(f"基线已存在，拒绝覆盖: {destination}")
    if root not in destination.parents:
        raise ValueError("基线目录必须位于项目根目录内")
    source_manifest = root / DEFAULT_RAW_MANIFEST
    if not source_manifest.is_file():
        raise FileNotFoundError(f"缺少原始数据哈希清单: {source_manifest}")

    missing = [str(item) for item in BASELINE_INPUTS if not (root / item).exists()]
    if missing:
        raise FileNotFoundError(f"基线输入目录缺失: {', '.join(missing)}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".baseline-", dir=destination.parent))
    try:
        for relative in BASELINE_INPUTS:
            shutil.copytree(root / relative, temporary / relative, ignore=shutil.ignore_patterns(
                "__pycache__", "*.pyc", "*.pyo"
            ))
        artifacts = _inventory(temporary, BASELINE_INPUTS)
        raw_manifest_copy = json.loads((temporary / DEFAULT_RAW_MANIFEST).read_text(encoding="utf-8"))
        copied_by_path = {item["path"]: item for item in artifacts}
        for raw_artifact in raw_manifest_copy.get("artifacts", []):
            relative_path = "data/raw/" + raw_artifact["path"]
            copied = copied_by_path.get(relative_path)
            if copied is None or copied["sha256"] != raw_artifact["sha256"]:
                raise ValueError(f"原始数据与既有 source-manifest 不一致: {relative_path}")
        manifest = {
            "schema": "metromind.data_baseline.v1",
            "baselineVersion": BASELINE_VERSION,
            "createdAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "policy": "immutable_snapshot; source and normalized inputs copied byte-for-byte",
            "projectRelativeInputs": [item.as_posix() for item in BASELINE_INPUTS],
            "rawSourceManifestSha256": sha256_file(temporary / DEFAULT_RAW_MANIFEST),
            "artifactCount": len(artifacts),
            "totalBytes": sum(item["sizeBytes"] for item in artifacts),
            "artifacts": artifacts,
        }
        (temporary / "baseline-manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        temporary.rename(destination)
        return manifest
    except BaseException:
        shutil.rmtree(temporary, ignore_errors=True)
        raise


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _service_candidate_summary(database: sqlite3.Connection) -> tuple[list[dict[str, Any]], dict[str, int]]:
    candidates = []
    totals = Counter()
    rows = database.execute(
        "SELECT line_id, source_json, payload_json FROM service_candidates ORDER BY line_id"
    )
    for line_id, source_json, payload_json in rows:
        source = json.loads(source_json)
        payload = json.loads(payload_json)
        timetable = payload.get("timetable", {})
        date_groups = payload.get("date_groups", {})
        train_routes = payload.get("train_routes", {})
        station_count = len(payload.get("stations", []))
        station_direction_groups = 0
        schedule_blocks = 0
        filter_blocks = 0
        for station in timetable.values():
            if not isinstance(station, dict):
                continue
            for direction in station.values():
                if not isinstance(direction, dict):
                    continue
                station_direction_groups += 1
                for day_type in direction.values():
                    if not isinstance(day_type, dict):
                        continue
                    schedule_blocks += len(day_type.get("schedule", []))
                    filter_blocks += len(day_type.get("filters", []))
        record = {
            "lineId": line_id,
            "source": source,
            "stationCount": station_count,
            "dateGroups": date_groups,
            "trainRouteCount": len(train_routes),
            "stationDirectionGroups": station_direction_groups,
            "scheduleBlocks": schedule_blocks,
            "filterBlocks": filter_blocks,
            "timetable": timetable,
            "trainRoutes": train_routes,
        }
        candidates.append(record)
        totals["lines"] += 1
        totals["stationsWithTimetable"] += len(timetable)
        totals["stationDirectionGroups"] += station_direction_groups
        totals["scheduleBlocks"] += schedule_blocks
        totals["filterBlocks"] += filter_blocks
        totals["trainRoutes"] += len(train_routes)
    return candidates, dict(totals)


def _transfer_time_candidates(database: sqlite3.Connection) -> tuple[list[dict[str, Any]], dict[str, int]]:
    output = []
    totals = Counter()
    for row in database.execute(
        "SELECT candidate_id, kind, from_station, to_station, from_line, to_line, "
        "from_direction, to_direction, source_minutes, payload_json "
        "FROM transfer_candidates ORDER BY candidate_id"
    ):
        (candidate_id, kind, from_station, to_station, from_line, to_line,
         from_direction, to_direction, source_minutes, payload_json) = row
        payload = json.loads(payload_json)
        if kind == "through_train":
            totals["throughTrainCandidates"] += 1
            continue
        minutes = payload.get("minutes", source_minutes)
        has_time = isinstance(minutes, (int, float)) and minutes > 0
        record = {
            "candidateId": candidate_id,
            "kind": kind,
            "fromStation": from_station,
            "toStation": to_station,
            "fromLine": from_line,
            "toLine": to_line,
            "fromDirection": from_direction or payload.get("from_direction"),
            "toDirection": to_direction or payload.get("to_direction"),
            "walkTimeMinutes": minutes,
            "walkTimeSeconds": round(minutes * 60) if has_time else None,
            "distanceMeters": payload.get("distance"),
            "stairsCount": payload.get("stairs"),
            "applyTime": payload.get("apply_time"),
            "dateGroup": payload.get("date_group"),
            "sourcePrecision": "community_candidate_unverified",
            "licenseStatus": "upstream_data_reuse_review_pending",
            "rawPayload": payload,
        }
        output.append(record)
        totals["transferCandidates"] += 1
        totals["withTime"] += int(has_time)
        totals["withoutTime"] += int(not has_time)
        totals["directionConstrained"] += int(bool(record["fromDirection"] or record["toDirection"]))
        totals["timeConstrained"] += int(bool(record["applyTime"] or record["dateGroup"]))
    return output, dict(totals)


def _xml_time_comparisons(xml_path: Path, archive: dict[str, Any]) -> dict[str, Any]:
    """Compare XML ut/dt candidates with planner deltas without assigning semantics."""
    root = ET.parse(xml_path).getroot()
    lines = {line.get("lcode"): line for line in root.findall("l")}
    comparisons = []
    unmatched = []
    for observation in archive["observations"]:
        line_code = observation["expectedLineCode"]
        line = lines.get(line_code)
        if line is None:
            unmatched.append({"lineCode": line_code, "reason": "line_code_missing_in_xml"})
            continue
        points = [point for point in line.findall("p") if point.get("st") == "true"]
        by_name = {}
        for index, point in enumerate(points):
            name = point.get("lb")
            if name:
                by_name.setdefault(name, []).append((index, point))
        for edge in observation["edges"]:
            origins = by_name.get(edge["fromStation"], [])
            destinations = by_name.get(edge["toStation"], [])
            if len(origins) != 1 or len(destinations) != 1:
                unmatched.append({
                    "lineCode": line_code, **edge,
                    "reason": "xml_station_name_not_unique_or_missing",
                })
                continue
            origin_index, origin = origins[0]
            destination_index, _ = destinations[0]
            if abs(destination_index - origin_index) != 1:
                unmatched.append({
                    "lineCode": line_code, **edge,
                    "reason": "not_adjacent_in_xml_passenger_station_sequence",
                })
                continue
            comparisons.append({
                "lineCode": line_code,
                "fromStation": edge["fromStation"],
                "toStation": edge["toStation"],
                "plannerDeltaSec": edge["plannerDeltaSec"],
                "xmlUtCandidate": _positive_number(origin.get("ut")),
                "xmlDtCandidate": _positive_number(origin.get("dt")),
                "xmlSourceCode": origin.get("acc"),
                "sequenceDirection": "forward" if destination_index > origin_index else "reverse",
                "semanticStatus": "unverified_do_not_promote",
            })
    ut = [abs(row["plannerDeltaSec"] - row["xmlUtCandidate"])
          for row in comparisons if row["xmlUtCandidate"] is not None]
    dt = [abs(row["plannerDeltaSec"] - row["xmlDtCandidate"])
          for row in comparisons if row["xmlDtCandidate"] is not None]
    return {
        "comparisonCount": len(comparisons),
        "unmatchedCount": len(unmatched),
        "utComparedCount": len(ut),
        "dtComparedCount": len(dt),
        "utMeanAbsoluteDifferenceSec": round(sum(ut) / len(ut), 2) if ut else None,
        "dtMeanAbsoluteDifferenceSec": round(sum(dt) / len(dt), 2) if dt else None,
        "comparisons": comparisons,
        "unmatched": unmatched,
        "warning": "ut/dt field direction semantics are not confirmed; comparison only, no automatic selection.",
    }


def _positive_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def build_fusion(root: Path, output: Path) -> dict[str, Any]:
    """Build a staging-only data bundle from the current frozen input candidates."""
    root = root.resolve()
    output = output.resolve()
    if output.exists():
        raise FileExistsError(f"融合 staging 已存在，拒绝覆盖: {output}")
    if root not in output.parents:
        raise ValueError("staging 目录必须位于项目根目录内")

    database_path = root / DEFAULT_DATABASE
    review_path = root / DEFAULT_REVIEW
    archive_path = root / DEFAULT_ARCHIVE
    xml_path = root / DEFAULT_XML
    raw_manifest_path = root / DEFAULT_RAW_MANIFEST
    for path in (database_path, review_path, archive_path / "source.json", xml_path, raw_manifest_path):
        if not path.exists():
            raise FileNotFoundError(f"融合输入缺失: {path}")

    archive = read_archive(archive_path)
    review = _read_json(review_path)

    with sqlite3.connect(database_path.resolve().as_uri() + "?mode=ro", uri=True) as database:
        graph = build_candidate(database, review)
        operator_codes = dict(database.execute("SELECT operator_map_code, line_id FROM lines"))
        attach_planner_observations(graph, operator_codes, archive)
        wait_candidates, wait_summary = _service_candidate_summary(database)
        transfer_candidates, transfer_summary = _transfer_time_candidates(database)

    xml_comparison = _xml_time_comparisons(xml_path, archive)
    input_hashes = {
        "sqlite": sha256_file(database_path),
        "review": sha256_file(review_path),
        "operatorObservationManifest": sha256_file(archive_path / "source.json"),
        "operatorMapXml": sha256_file(xml_path),
        "rawSourceManifest": sha256_file(raw_manifest_path),
    }
    summary = {
        "schema": FUSION_VERSION,
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "baselineVersion": BASELINE_VERSION,
        "mode": "staging_only_no_production_promotion",
        "topology": graph["summary"],
        "operatorRideObservations": {
            "rawResponseCount": len(archive["observations"]),
            "rawPlannerDeltaCount": sum(len(item.get("edges", [])) for item in archive["observations"]),
            "matchedPlannerEdges": graph["summary"].get("operatorPlannedEdges", 0),
            "unmatchedPlannerObservations": graph["summary"].get("unmatchedPlannerObservations", 0),
            "conflictingPlannerTimes": graph["summary"].get("conflictingPlannerTimes", 0),
            "timingSemantics": archive["timingSemantics"],
        },
        "xmlTimeComparison": {key: value for key, value in xml_comparison.items()
                              if key not in ("comparisons", "unmatched")},
        "waitingTimeCandidates": wait_summary,
        "transferTimeCandidates": transfer_summary,
        "productionPromotionAllowed": False,
        "blockers": [
            "operator route-planner data reuse permission pending review",
            "official XML ut/dt direction semantics require validation",
            "community timetable source has manual/OCR corrections and license obligations",
            "community transfer times require direction/condition/station-path verification",
            "time-dependent earliest-arrival routing has not yet been implemented",
        ],
        "inputHashes": input_hashes,
    }

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".fusion-", dir=output.parent))
    try:
        (temporary / "route_graph.json").write_text(
            json.dumps(graph, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (temporary / "waiting_time_candidates.json").write_text(
            json.dumps({"summary": wait_summary, "records": wait_candidates},
                       ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (temporary / "transfer_time_candidates.json").write_text(
            json.dumps({"summary": transfer_summary, "records": transfer_candidates},
                       ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (temporary / "xml_time_comparison.json").write_text(
            json.dumps(xml_comparison, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (temporary / "fusion_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (temporary / "README.md").write_text(
            "# Fastest-route fusion staging\n\n"
            "This is a research candidate bundle, not production routing data. "
            "No source value is silently promoted to an authoritative weight. "
            "See fusion_summary.json for blockers and input hashes.\n",
            encoding="utf-8",
        )
        temporary.rename(output)
    except BaseException:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    return summary


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    snapshot = commands.add_parser("snapshot", help="create an immutable data baseline")
    snapshot.add_argument("--output", type=Path, default=root / DEFAULT_BASELINE)
    fusion = commands.add_parser("fuse", help="build an isolated fastest-route staging bundle")
    fusion.add_argument("--output", type=Path, default=root / DEFAULT_STAGING)
    args = parser.parse_args(argv)
    try:
        if args.command == "snapshot":
            result = create_baseline(root, args.output)
            print(json.dumps({
                "baselineVersion": result["baselineVersion"],
                "artifactCount": result["artifactCount"],
                "totalBytes": result["totalBytes"],
                "rawSourceManifestSha256": result["rawSourceManifestSha256"],
            }, ensure_ascii=False))
        else:
            result = build_fusion(root, args.output)
            print(json.dumps(result, ensure_ascii=False))
    except (OSError, ValueError, sqlite3.Error, json.JSONDecodeError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
