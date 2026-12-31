"""Verify whole direction columns, including duplicated panels and shared calendar photos."""

from collections import Counter, defaultdict
import json

from .p0_evidence import service_departures, minute_digest
from .line10_loop import normalize_poster, WRAPS, EXTRAS
from .minute_review import DATE
from .p0_refresh import PUBLIC, rows, digest, _new_events, _verify_charts
from .json5_adapter import parse_line_json5


def load(file):
    return json.loads(file.read_bytes())


def scope_key(line, station, direction, group):
    if line == "L18" and group in ("工作日", "双休日"):
        group = "工作日、双休日"
    if line == "DAE" and group in ("周六", "周日"):
        group = "双休日及周日加开" if direction == "进城" else "周六"
    if line == "CAE" and station == "3号航站楼" and direction == "出城":
        direction = "进城"  # both rows enter the same T3→T2 passenger segment
    return line, station, direction, group


def compare_boardings(events, printed):
    counts, seen = Counter(events.values()), Counter(printed)
    if any(count > 1 and 0 < seen[m] < count for m, count in counts.items()):
        raise ValueError("同分钟无法定位到单一上车事件")
    return sorted((e, m) for e, m in events.items() if not seen[m]), sorted((seen - counts).elements())


def _supplement(archive):
    """Verify the 80 minutes+marker digests including held L22 runs."""
    checks = rows(PUBLIC / "chart_checks.jsonl")
    files = {r["lineId"]: r for r in rows(PUBLIC / "peer_versions.jsonl")}
    aux = {}
    for line, base in (("L14", 1000000), ("L22", 2000000)):
        f = archive / files[line]["sourceKey"]
        if digest(f) != files[line]["sha256"]:
            raise ValueError("14 或 22 号线补充来源不符")
        events = _new_events(parse_line_json5(f), line, base)
        _verify_charts(events, line, checks)
        issued = defaultdict(list)
        for evt in events.values():
            if evt.derivation == "explicit" and not (
                line == "L22" and evt.station + "回库车" in evt.routes
            ):
                issued[evt.station, evt.direction, evt.date_group].append(evt.minute)
        for check in checks:
            if check["lineId"] != line:
                continue
            schedule = issued[check["station"], check["direction"], check["dateGroup"]].copy()
            for m, _ in check["unmatchedCandidate"]:
                schedule.remove(m)
            schedule.extend(m for m, _ in check["unmatchedChart"])
            aux[check["sourceKey"]] = (check["readingSha256"], sorted(schedule))
    return aux


def _readings(archive):
    panel = defaultdict(list)
    for r in load(archive / "pre-reviewed.json"):
        panel[r["path"]].append((r["day"], r["minutes"]))
    # Independent readings are checked against 27 December digests at use.
    # Fallback columns can reconstruct only a matching pre-committed digest.
    clocks = {
        name: {tuple(v[:4]): v[4] for v in load(archive / (name + "-clocks.json"))}
        for name in ("posted", "original", "peer")
    }
    return panel, clocks


def _column(key, q, events, panels, clocks, supplement):
    source = q["key"]
    if source in supplement:
        sha, printed = supplement[source]
        if q["observedSha256"] != sha or len(printed) != q["observedCount"]:
            raise ValueError("补充站图与色标证据不符")
        return printed, "marker_and_minute_digest"
    raw = panels[source]
    fingerprint = q["observedSha256"]
    if key[0] == "L18" or (key[0] == "DAE" and key[2] == "进城" and key[3] in ("周六", "周日")):
        matrix = [v for _, v in raw]
        if len(raw) != 2 or minute_digest(matrix) != fingerprint:
            raise ValueError("双日期组图证不符")
        if key[0] == "L18":
            return dict(raw)[key[3]], "shared_calendar_panel"
        regular, extra = raw
        if (regular[0], extra[0]) != ("周六", "周日"):
            raise ValueError("大兴机场线周日增开附表不符")
        return regular[1] + (extra[1] if key[3] == "周日" else []), "sunday_extra_separate"
    candidates = [("reading", v) for _, v in raw]
    for tag, cols in clocks.items():
        seq = cols.get(key, [])
        if seq:
            candidates.append((tag + "_digest", seq))
            blocked = q.get("excludedFromPeer" if tag == "peer" else "excludedFromBase", [])
            if blocked:
                candidates.append((tag + "_filtered_digest", [m for m in seq if m not in blocked]))
    active = sorted(events.values())
    candidates.append(("complete_sequence_digest", active))
    if source == "images/580.jpg":
        candidates.append(("verified_extra_print", sorted([*active, q["sampleImageMinute"]])))
    for method, seq in candidates:
        if len(seq) == q["observedCount"] and minute_digest(seq) == fingerprint:
            return seq, method
    raise ValueError(f"无法重放原始站图的分钟指纹 {source}")


def _coverage(table, graph, archive, inventory):
    names = {n["id"]: n["name"] for n in graph["nodes"]}
    sections = defaultdict(list)
    for r in inventory.values():
        if r["status"] != "supplemental_panel":
            sections[r["lineId"], r["station"], r["direction"], r["dateGroup"]].append(r)
    panel, clocks = _readings(archive)
    supplement = _supplement(archive)
    through = {r["seamMinute"] for r in table["throughServices"] if r["fromNode"].startswith("FS:")}
    output = []
    exceptions = []
    for (node, dr, group), events in sorted(service_departures(table).items()):
        line, st = node.split(":")[0], names[node]
        labels = (line, st, dr, group)
        records = sections.get(scope_key(*labels), [])
        current = dict(lineId=line, node=node, station=st, direction=dr, dateGroup=group)
        keys = [r["key"] for r in records]
        status = "candidate_without_panel"
        method = None
        missed = []
        more = []
        if records:
            results = []
            for q in records:
                printed, how = _column(labels, q, events, panel, clocks, supplement)
                if q["key"] in (WRAPS.keys() | EXTRAS.keys()):
                    printed = normalize_poster(q["key"], printed)
                    how = "previously_reviewed_wrap_or_extra"
                if q["key"] == "images/487.jpg":
                    # Nine services share Guogongzhuang. They are printed
                    # only on the Fangshan chart, not added as new trains.
                    fs = inventory["images/1016.jpg"]
                    printed_fs, _ = _column(
                        ("FS", st, "进城", group), fs, {}, panel, clocks, supplement
                    )
                    if (
                        len(through) != 9
                        or not through.issubset(printed_fs)
                        or through.intersection(printed)
                    ):
                        raise ValueError("郭公庄跨线列存在遗漏或重复")
                    printed = [*printed, *through]
                    keys.append(fs["key"])
                    how = "through_verified_both_panels"
                absent, extra = compare_boardings(events, printed)
                results.append((absent, extra, how, q["key"]))
                keys.extend(q.get("linkedPanels", []))
            missed, more, method, selected = min(results, key=lambda x: (len(x[0]), len(x[1])))
            if len(records) > 1 and missed:
                raise ValueError("同方向的多个原图没有一张完整覆盖乘客分钟")
            keys = list(dict.fromkeys([selected, *keys]))
            status = (
                "multiple_published_panels"
                if len(records) > 1
                else (
                    "missing_printed_minutes"
                    if missed
                    else "boardings_covered_extra_prints" if more else "boarding_minutes_agree"
                )
            )
            for event, m in missed:
                category = {
                    "L13": "summary_conflict",
                    "YF": "weekend_terminal_conflict",
                    "L15": "weekend_poster_version",
                    "L6": "dwell_supplement_scope",
                }.get(line, "printed_minute_conflict")
                exceptions.append(
                    dict(
                        **current,
                        firstEventId=event,
                        minute=m,
                        category=category,
                        sourceKeys=keys,
                        checkedOn=DATE,
                        retimed=False,
                        physicalTripConfirmed=False,
                        serviceMonth=None,
                    )
                )
        output.append(
            dict(
                **current,
                sourceKeys=keys,
                method=method,
                status=status,
                boardingCount=len(events),
                candidateSha256=minute_digest(sorted(events.items())),
                unmatchedBoardings=len(missed) if records else None,
                extraPrints=len(more) if records else None,
                verifiedOn=DATE,
                serviceMonth=None,
            )
        )
    return output, exceptions
