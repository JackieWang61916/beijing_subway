"""Read-only comparison of dated operator stop records with V9 candidate chains."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from .fastest_route_quality import _sha256
from .trip_connection_reconstruction import DATABASE, DEFAULT_OUTPUT


BEIJING = timezone(timedelta(hours=8))


def _text(record, field):
    value = record.get(field)
    if not isinstance(value, str) or not value.strip() or value.strip() != value:
        raise ValueError(f"缺少有效字段: {field}")
    return value


def _parse_stops(trip):
    """Keep the supplied service date even if a local clock passes midnight."""
    day = date.fromisoformat(_text(trip, "serviceDate"))
    if day.isoformat() != trip["serviceDate"]:
        raise ValueError("服务日必须为 YYYY-MM-DD")
    start = datetime.combine(day, time.min, BEIJING)

    def timestamp(value):
        if not isinstance(value, str):
            raise ValueError("缺少逐站到发记录")
        instant = datetime.fromisoformat(value)
        if instant.utcoffset() != BEIJING.utcoffset(None):
            raise ValueError("到发时刻需要北京时区 +08:00")
        if not start <= instant < start + timedelta(days=2):
            raise ValueError("到发时刻超出服务日范围")
        return instant

    stops = trip["stops"]
    if not isinstance(stops, list):
        raise ValueError("逐站记录必须为数组")
    result = []
    previous = None
    for i, stop in enumerate(stops):
        arrival = None if i == 0 and stop["arrival"] is None else timestamp(stop["arrival"])
        departure = (None if i == len(stops) - 1 and stop["departure"] is None
                     else timestamp(stop["departure"]))
        if previous is not None and arrival <= previous:
            raise ValueError("下一站到达不晚于本站发车")
        if arrival is not None and departure is not None and departure < arrival:
            raise ValueError("发车早于到达")
        minute = None if departure is None else (departure - start) // timedelta(minutes=1)
        result.append((_text(stop, "station"), minute))
        previous = departure
    if sum(minute is not None for _, minute in result) < 2:
        raise ValueError("至少需要两站有发车记录，末站到达不可代替发车")
    return result


def _matches(db, trip, stops):
    station, minute = stops[0]
    starts = db.execute(
        """SELECT e.chain_key, e.position, c.event_count
           FROM events e JOIN chains c USING(chain_key)
           WHERE e.station=? AND e.service_minute=? AND c.line_id=? AND c.direction=?
             AND c.date_group=? AND e.time_kind='scheduled_departure'""",
        (station, minute, trip["lineId"], trip["direction"], trip["dateGroup"]),
    )
    for key, position, count in starts:
        # An arrival without a departure is allowed only at the actual terminus.
        if stops[-1][1] is None and position + len(stops) != count:
            continue
        rows = db.execute(
            """SELECT event_id, station, service_minute, time_kind FROM events
               WHERE chain_key=? AND position>=? AND position<? ORDER BY position""",
            (key, position, position + len(stops)),
        ).fetchall()
        if len(rows) == len(stops) and all(
            name == expected and kind == "scheduled_departure" and (anchor is None or anchor == clock)
            for (_, name, clock, kind), (expected, anchor) in zip(rows, stops)
        ):
            yield key, [r[0] for r in rows]


def audit_dated_trips(db: sqlite3.Connection, document: dict) -> dict:
    """Do not authenticate a source or infer an operation calendar from weekdays."""
    if not isinstance(document, dict) or not isinstance(document.get("trips"), list):
        raise ValueError("逐班记录必须包含 trips 数组")
    source = document["source"]
    if document["schema"] != "metromind.v9.dated_stop_times.v1":
        raise ValueError("逐班记录版本不匹配")
    for field in ("sourceId", "kind", "reference", "licenseStatus", "collectedAt"):
        _text(source, field)
    if source["kind"] not in ("operator_dated_stop_times", "dev_sample"):
        raise ValueError("公开虚拟车号或时刻表标签不能代替运营商车次")
    if (source["kind"] == "dev_sample") != (source["sourceId"] == "dev_sample"):
        raise ValueError("开发样例须标明 dev_sample")
    if datetime.fromisoformat(source["collectedAt"]).tzinfo is None:
        raise ValueError("采集时间缺少时区")
    assigned = []
    claims, identities = Counter(), Counter()
    day_groups = {}
    for trip in document["trips"]:
        row = {field: _text(trip, field) for field in
               ("operatorTripId", "serviceDate", "lineId", "direction", "dateGroup")}
        day = row["serviceDate"]
        if day_groups.setdefault((day, row["lineId"]), row["dateGroup"]) != row["dateGroup"]:
            raise ValueError("同一服务日、同一线路声明了不同日期组")
        stops = _parse_stops(trip)
        options = list(_matches(db, row, stops))
        row["departureAnchors"] = sum(m is not None for _, m in stops)
        identities[day, row["operatorTripId"]] += 1
        if len(options) == 1:
            claims[day, options[0][0]] += 1
        assigned.append((row, options))
    results = []
    for row, options in assigned:
        day = row["serviceDate"]
        if identities[day, row["operatorTripId"]] > 1:
            status = "duplicate_trip"
        elif len(options) != 1:
            status = "ambiguous" if options else "no_exact_contiguous_match"
        elif claims[day, options[0][0]] > 1:
            status = "duplicate_chain"
        else:
            status = "consistent_pending_review"
            row["chainKey"], row["eventIds"] = options[0]
        results.append({**row, "status": status})
    return {
        "schema": "metromind.v9.dated_audit.v1",
        "sourceId": source["sourceId"], "sourceKind": source["kind"],
        "matchedCount": sum(r["status"] == "consistent_pending_review" for r in results),
        "sourceAuthenticity": "not_checked", "verifiedPhysicalTripCount": 0,
        "routingEligible": False, "productionPromotionAllowed": False, "results": results,
    }


def audit_file(directory: Path, source: Path) -> dict:
    summary = json.loads((directory / "quality_summary.json").read_bytes())
    database = (directory / DATABASE).resolve()
    digest = _sha256(database)
    if (summary["schema"] != "metromind.trip_connection_reconstruction.v9"
            or summary["artifactSha256"][DATABASE] != digest):
        raise ValueError("V9 候选库版本或 SHA-256 不一致")
    raw = source.read_bytes()
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        result = audit_dated_trips(db, json.loads(raw))
    return {**result, "inputSha256": hashlib.sha256(raw).hexdigest(), "candidateSha256": digest}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="带服务日期和运营商车次号的逐站到发 JSON")
    parser.add_argument("--directory", type=Path, default=Path(__file__).resolve().parents[2] / DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        report = audit_file(args.directory, args.source)
    except (KeyError, TypeError, ValueError, OSError, sqlite3.Error) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
