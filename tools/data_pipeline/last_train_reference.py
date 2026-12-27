"""Offline reference for the candidate engine. No dependency on its forward search.

Sweep boardable events backwards once per day. A bit per destination records
whether a departure (or any later departure) can get there. The optional
latest result stores only requested OD cutoffs and never guesses arrival times.
"""

from bisect import bisect_right
from collections import defaultdict
from functools import lru_cache


def reverse_reachability(
    table,
    groups,
    day,
    minutes,
    *,
    latest=None,
    unknown=300,
    margin=0,
    avoid_disputed=False,
    deadlines=None,
    all_latest=None,
):
    """One bit per destination, or per (destination, inclusive deadline in seconds).

    In deadline mode the returned indices are request positions. This tests
    whether an earlier trip exists without trusting the forward itinerary.
    """
    if deadlines is not None and (latest is not None or all_latest is not None):
        raise ValueError("到达限时与最晚出发不可混用")
    if margin < 0 or unknown <= 0:
        raise ValueError("换乘预留不能为负，未知步行假设须为正数")
    excluded = (
        {(r["firstEventId"], r["node"]) for r in table.get("boardingDisputes", [])}
        if avoid_disputed
        else set()
    )
    if avoid_disputed:
        excluded.update(
            (event, r["node"]) for r in table.get("boardingGaps", []) for event in r["firstEventIds"]
        )
    owner = {node: i for i, group in enumerate(groups) for node in group}
    goals = defaultdict(list)
    if deadlines is not None:
        for i, (destination, deadline) in enumerate(deadlines):
            goals[destination].append((deadline, 1 << i))

    def finish(group, seconds):
        if deadlines is None:
            return 1 << group
        return sum(bit for time, bit in goals[group] if seconds <= time)

    exits = defaultdict(list)
    for walk in table["walks"]:
        exits[walk["fromNode"]].append(walk)
    events, directions = [], defaultdict(set)
    cutoff = min(minutes)
    through = {row["firstEventId"]: row["nextEventId"] for row in table.get("throughServices", [])}
    required = set(through.values())
    suffixes = {}
    for p in table["patterns"]:
        if day not in p["weekdays"]:
            continue
        for run in p["runs"]:
            if run[0] in required:
                suffixes[run[0]] = p, run
        for index, node in enumerate(p["nodes"][: p["boardLimit"]]):
            if index in p["passing"] or index == len(p["nodes"]) - 1:
                continue
            directions[node].add(p["direction"])
            for run in reversed(p["runs"]):
                when = run[index + 2]
                if when < cutoff:
                    break
                if (run[0], node) in excluded:
                    continue
                events.append((when, p, index, run))

    # Keys are negative service minutes, ascending as the sweep progresses.
    departures = defaultdict(lambda: ([], []))

    def board(node, direction, ready):
        times, labels = departures[node, direction]
        pos = bisect_right(times, -ready)
        return labels[pos - 1] if pos else 0

    def transfers(node, approach, when):
        result = 0
        for walk in exits[node]:
            choices = walk.get("directionEstimates", [])
            target = walk["toNode"]
            for window in walk.get("entryWindows", [{}]):
                if when >= window.get("endMinute", 2880):
                    continue
                entry = max(when, window.get("startMinute", 0))
                for direction in directions[target] or {window.get("toDirection")}:
                    if window.get("toDirection", direction) != direction:
                        continue
                    seconds = next(
                        (
                            r["seconds"]
                            for r in choices
                            if r.get("fromDirection", approach) == approach
                            and r.get("toDirection", direction) == direction
                        ),
                        walk["seconds"] or unknown,
                    )
                    result |= finish(owner[target], entry * 60 + seconds)
                    result |= board(target, direction, entry + (seconds + margin + 59) // 60)
        return result

    @lru_cache(None)
    def alight(node, direction, when):
        # At least the next minute is required to change trains on one line.
        mask = finish(owner[node], when * 60) | transfers(node, direction, when)
        for leaving in directions[node]:
            mask |= board(node, leaving, when + max(1, (margin + 59) // 60))
        return mask

    # Every downstream minute is strictly greater than the boarding minute.
    # The entire suffix needed by alight() is therefore final when read.
    events.sort(key=lambda e: -e[0])
    for when, pattern, start, run in events:
        nodes, direction = pattern["nodes"], pattern["direction"]
        source = nodes[start]
        times, labels = departures[source, direction]
        mask = labels[-1] if labels else 0
        for j in range(start + 1, len(nodes)):
            if nodes[j] == source:
                break
            if j not in pattern["passing"]:
                mask |= alight(nodes[j], direction, run[j + 2])
        if run[0] in through:
            linked, tail = suffixes[through[run[0]]]
            if run[-1] != tail[2]:
                raise ValueError("跨线时刻不一致")
            for j, node in enumerate(linked["nodes"][1:], 1):
                if j not in linked["passing"]:
                    mask |= alight(node, linked["direction"], tail[j + 2])
        if not labels or mask != labels[-1]:
            times.append(-when)
            labels.append(mask)

    def query(origin, minute):
        mask = 0
        for node in groups[origin]:
            for direction in directions[node]:
                mask |= board(node, direction, minute)
        return mask & ~finish(origin, 0)

    if all_latest is not None:
        # Per platform, a destination first appears during the reverse scan
        # at its latest possible departure. At an interchange take the max
        # across platforms; never turn staying at the origin into a trip.
        for i, nodes in enumerate(groups):
            last = [None] * len(groups)
            for node in nodes:
                for direction in directions[node]:
                    times, labels = departures[node, direction]
                    seen = 1 << i
                    for neg_time, reachable in zip(times, labels, strict=True):
                        new = reachable & ~seen
                        while new:
                            bit = new & -new
                            j = bit.bit_length() - 1
                            if last[j] is None or -neg_time > last[j]:
                                last[j] = -neg_time
                            new ^= bit
                        seen |= reachable
            all_latest.append(last)
    if latest is not None:
        for a, b in latest:
            low, high = cutoff - 1, 2880
            while low + 1 < high:
                mid = (low + high) // 2
                if query(a, mid) & (1 << b):
                    low = mid
                else:
                    high = mid
            latest[a, b] = low if low >= cutoff else None
    alight.cache_clear()
    result = {}
    for minute in minutes:
        rows = []
        for origin in range(len(groups)):
            mask = query(origin, minute)
            rows.append(
                {i for i in range(len(groups if deadlines is None else deadlines)) if mask & (1 << i)}
            )
        result[minute] = rows
    return result
