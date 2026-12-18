"""Ordered, one-to-one timetable hypotheses. No synthetic trip IDs or arrival weights."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from .service_day import Departure


@dataclass(frozen=True, slots=True)
class Chain:
    events: tuple[Departure, ...]
    ordinal: int
    swappable_links: tuple[bool, ...]
    pass_through: frozenset[str]

    @property
    def key(self):
        # A single departure event can start at most one reconstructed chain.
        return f"v9-candidate-{self.events[0].event_id}"


def _pattern(payload, direction, signature):
    """Intersect source route extents. Never cross an unobserved loop seam."""
    definitions = payload["train_routes"].get(direction, {})
    order = [row["name"] for row in payload["stations"]]
    if not order or len(order) != len(set(order)):
        raise ValueError("non_unique_station_order")
    if definitions.get("end_circle"):
        raise ValueError("terminal_loop_requires_separate_review")
    if definitions.get("reversed"):
        order.reverse()
    if not signature:
        raise ValueError("missing_route")
    included = set(order)
    dwell = {}
    pass_through = set()
    for name in signature:
        rule = definitions.get(name)
        if not isinstance(rule, dict):
            raise ValueError("unknown_route")
        if "stations" in rule:
            stops = rule["stations"]
            if not stops or [s for s in order if s in stops] != stops:
                raise ValueError("unsupported_station_order")
        else:
            first = rule.get("starts_with", order[0])
            last = rule.get("ends_with", order[-1])
            if first not in order or last not in order:
                raise ValueError("unknown_route_boundary")
            stops = order[order.index(first):order.index(last) + 1]
        skipped = set(rule.get("skip", []))
        if not skipped.issubset(stops):
            raise ValueError("unknown_skip_station")
        included.intersection_update(stops)
        if rule.get("skip_timetable"):
            pass_through.update(skipped)
        else:
            included.difference_update(skipped)
        for station, duration in rule.get("stopping_times", {}).items():
            if (station not in stops or station in skipped or type(duration) is not int
                    or duration < 0 or dwell.get(station, duration) != duration):
                raise ValueError("invalid_dwell_annotation")
            dwell[station] = duration
    sequence = [station for station in order if station in included]
    if len(sequence) < 2:
        raise ValueError("insufficient_route_extent")
    return sequence, dwell, frozenset(pass_through & included)


def reconstruct_chains(payload: dict, events: Iterable[Departure]) -> tuple[list[Chain], list[dict]]:
    """Join complete, order-preserving full-pattern runs within one source line.

    Rank is only meaningful when every expected stop has the same number of
    events. A broken series is quarantined, never truncated or padded. Elapsed
    times from the operator planner are intentionally absent from this API.
    """
    groups = defaultdict(lambda: defaultdict(list))
    seen = set()
    for event in events:
        if event.event_id in seen:
            raise ValueError(f"重复发车事件 ID: {event.event_id}")
        seen.add(event.event_id)
        key = event.line, event.direction, event.date_group, tuple(sorted(set(event.routes)))
        groups[key][event.station].append(event)

    chains = []
    issues = []
    for (line, direction, day, signature), by_station in sorted(groups.items()):
        context = {"lineId": line, "direction": direction, "dateGroup": day, "routeNames": list(signature)}
        try:
            stations, dwell, pass_through = _pattern(payload, direction, signature)
        except ValueError as error:
            issues.append({**context, "reason": str(error)})
            continue
        counts = {name: len(by_station[name]) for name in stations}
        extras = sorted(set(by_station) - set(stations))
        if extras or len(set(counts.values())) != 1:
            issues.append({
                **context, "reason": "outside_route" if extras else "unequal_station_counts",
                "stationCounts": counts, "unexpectedStations": extras,
            })
            continue
        columns = [sorted(by_station[name], key=lambda e: e.minute) for name in stations]
        if any(len({e.minute for e in column}) != len(column) for column in columns):
            issues.append({**context, "reason": "duplicate_departure_minute"})
            continue
        runs = list(zip(*columns, strict=True))
        invalid = set()
        for rank, run in enumerate(runs):
            for a, b in zip(run, run[1:]):
                if b.minute - dwell.get(b.station, 0) <= a.minute:
                    issues.append({
                        **context, "reason": "non_increasing_time", "ordinal": rank + 1,
                        "fromEventId": a.event_id, "toEventId": b.event_id,
                        "fromStation": a.station, "toStation": b.station,
                        "fromMinute": a.minute, "toMinute": b.minute,
                    })
                    invalid.add(rank)

        # If order preservation were relaxed, two successive runs might trade
        # downstream events without breaking chronology. Flag both hypotheses.
        ambiguous = [[False] * (len(stations) - 1) for _ in runs]
        for i, (earlier, later) in enumerate(zip(runs, runs[1:])):
            if i in invalid or i + 1 in invalid:
                continue
            for j, station in enumerate(stations[1:]):
                if later[j].minute < earlier[j + 1].minute - dwell.get(station, 0):
                    ambiguous[i][j] = ambiguous[i + 1][j] = True
        for rank, run in enumerate(runs):
            if rank not in invalid:
                chains.append(Chain(run, rank + 1, tuple(ambiguous[rank]), pass_through))
    return chains, issues
