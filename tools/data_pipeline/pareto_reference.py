"""Independent, round-based reference for finite timetable cost frontiers.

One round per change, without a priority queue or a K budget. Keep platform
and walking time separate. A round may advance only after boarding a train.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict


def _insert(layer, key, walked, clock):
    """For a fixed number of changes, retain the earliest time at each walking cost."""
    costs = layer.setdefault(key, {})
    if costs.get(walked, 10**9) > clock:
        costs[walked] = clock


def _survivors(layer, past):
    # Earlier rounds always have fewer changes. Within this round, scan
    # walking budgets in order, so a lower cost can eliminate a later time.
    for key, by_cost in layer.items():
        previous = past.setdefault(key, {})
        earliest = 10**9
        for walked, clock in sorted(by_cost.items()):
            if clock >= earliest:
                continue
            earliest = clock
            if any(cost <= walked and when <= clock for cost, when in previous.items()):
                continue
            previous[walked] = clock
            yield key, walked, clock


class RoundReference:
    def __init__(self, table, day, *, strict=False):
        self.rides = defaultdict(list)
        self.transfers = defaultdict(list)
        self.directions = defaultdict(set)
        self.exclude = set()
        if strict:
            for g in table.get("boardingGaps", []):
                self.exclude.update((g["node"], i) for i in g["firstEventIds"])
            self.exclude.update((g["node"], g["firstEventId"]) for g in table.get("boardingDisputes", []))
        related = {e["firstEventId"]: e["nextEventId"] for e in table.get("throughServices", [])}
        sought = set(related.values())
        parts = [p for p in table["patterns"] if day in p["weekdays"]]
        tails = {r[0]: (p, r) for p in parts for r in p["runs"] if r[0] in sought}
        for p in parts:
            if any(any(a > b for a, b in zip(x[2:], y[2:])) for x, y in zip(p["runs"], p["runs"][1:])):
                raise ValueError("超车或倒序需拆分独立停车模式")
            dr = p["direction"]
            linked = [(r, tails[related[r[0]]]) for r in p["runs"] if r[0] in related]
            for i, node in enumerate(p["nodes"][: min(p["boardLimit"], len(p["nodes"]) - 1)]):
                if i in p["passing"]:
                    continue
                self.directions[node].add(dr)
                downstream = []
                for j in range(i + 1, len(p["nodes"])):
                    if p["nodes"][j] == node:
                        break
                    if j not in p["passing"]:
                        downstream.append((p["nodes"][j], j + 2))
                times = [r[i + 2] for r in p["runs"]]
                if times != sorted(times):
                    raise ValueError("超车或倒序需拆分独立停车模式")
                self.rides[node].append((dr, times, p["runs"], downstream, linked, i + 2))
        for w in table["walks"]:
            self.transfers[w["fromNode"]].append(w)

    def _board(self, ready):
        arrival = {}
        for (node, direction), costs in ready.items():
            for dr, times, runs, downstream, linked, pos in self.rides[node]:
                if direction and direction != dr:
                    continue
                for walked, earliest in costs.items():
                    n = bisect_left(times, earliest)
                    while n < len(times) and (node, runs[n][0]) in self.exclude:
                        n += 1
                    if n == len(times):
                        continue
                    # Later trains of this stop pattern do not overtake.
                    row = runs[n]
                    for dest, j in downstream:
                        _insert(arrival, (dest, dr), walked, row[j])
                    for lead, (tail, continuation) in linked:
                        if lead[pos] < earliest or (node, lead[0]) in self.exclude:
                            continue
                        for i, station in enumerate(tail["nodes"][1:], 1):
                            _insert(arrival, (station, tail["direction"]), walked, continuation[i + 2])
        return arrival

    def frontier(self, origins, targets, minute, *, margin=0, unknown=300):
        if set(origins) & set(targets):
            return []
        ready = {(source, None): {0: minute} for source in origins}
        prior = {}
        goals = set()
        changes = 0
        while ready:
            alighted = self._board(ready)
            layer = {}
            for (node, approach), walked, when in _survivors(alighted, prior):
                if node in targets:
                    goals.add((when * 60, changes, walked))
                    continue
                if any(t <= when * 60 and c <= changes and w <= walked for t, c, w in goals):
                    continue
                _insert(layer, (node, None), walked, when + max(1, (margin + 59) // 60))
                for edge in self.transfers[node]:
                    other = edge["toNode"]
                    for window in edge.get("entryWindows", [{}]):
                        entry = max(when, window.get("startMinute", 0))
                        if entry >= window.get("endMinute", 2880):
                            continue
                        for direction in self.directions[other] or {None}:
                            if window.get("toDirection", direction) != direction:
                                continue
                            cost = next(
                                (
                                    c["seconds"]
                                    for c in edge.get("directionEstimates", [])
                                    if c.get("fromDirection", approach) == approach
                                    and c.get("toDirection", direction) == direction
                                ),
                                edge["seconds"] or unknown,
                            )
                            if other in targets:
                                goals.add((entry * 60 + cost, changes + 1, walked + cost))
                            else:
                                _insert(
                                    layer,
                                    (other, direction),
                                    walked + cost,
                                    entry + (cost + margin + 59) // 60,
                                )
            ready = layer
            changes += 1
        return [
            q
            for q in sorted(goals)
            if not any(p != q and p[0] <= q[0] and p[1] <= q[1] and p[2] <= q[2] for p in goals)
        ]
