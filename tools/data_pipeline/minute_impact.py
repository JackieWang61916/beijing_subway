"""Certify the real Dart package against the independent minute view and its predecessor."""

from collections import Counter, defaultdict
import argparse
from pathlib import Path
import shutil
from urllib.parse import parse_qs, urlsplit

from .departure_impact import assemble_results
from .minute_review import WORK, REPORTS, ASSET, DATE, PIN, REVIEW_DATE, network_view
from .minute_sources import load, _jsonl, _sha, verify_public
from .p0_all_pairs import DATES, SCENARIOS
from .p0_matrix_report import render
from .p0_refresh import PENDING, digest, rows, encode
from .p0_report import compare_query, _run_engine

PREVIOUS = Path("data/releases/beijing-p0-2026-12-29-13-airport")
RELEASE = Path("data/releases/beijing-p0-2026-12-31-minutes")


def signed_probes(changes):
    probes = []
    for c in changes:
        mode = c["mode"]
        _, unknown, margin, strict = SCENARIOS["standard" if mode == "estimates" else mode]
        if c["day"] not in DATES or c["after"] == c["before"] or c["origin"] == c["destination"]:
            raise ValueError("无效的站对差异")
        # At the later of the two cutoffs exactly one of the releases can still depart.
        probes.append(
            {
                "from": c["origin"],
                "to": c["destination"],
                "mode": mode,
                "minute": max(c["before"], c["after"]),
                "day": c["day"],
                "delta": c["after"] - c["before"],
                "unknown": unknown,
                "buffer": margin,
                "avoidDisputed": strict,
                "estimates": mode == "estimates",
                "limit": 1,
            }
        )
    return probes


def summarize_checks(probes, old, current):
    gains = losses = 0
    for p, x, y in zip(probes, old, current, strict=True):
        later = p["delta"] > 0
        if (
            x["reachable"] == later
            or y["reachable"] != later
            or any(x[k] != v or y[k] != v for k, v in p.items())
        ):
            raise ValueError(f"新旧模式或临界分钟无法复核 {p}")
        gains += int(later)
        losses += int(not later)
    return gains, losses


def check_official(work, assets):
    folder = work / "route-checks"
    receipts = []
    queries = []
    pairs = {}
    plans = defaultdict(set)
    for i, meta in enumerate(rows(work / "probes.jsonl")):
        k = meta["key"]
        a, b, t = meta["origin"], meta["destination"], meta["minute"]
        r = load(folder / (k + ".meta"))
        query = urlsplit(r["url"])
        parameters = parse_qs(query.query)
        if (
            k != f"probe/{i:03}.json"
            or k != r["key"]
            or r["url"] != meta["url"]
            or digest(folder / k) != r["sha256"]
            or not r["collectedAt"].startswith(DATE)
            or query.scheme != "https"
            or query.netloc != "map.bjsubway.com"
            or query.path != "/searchstartend"
            or parameters["start"] != [a]
            or parameters["end"] != [b]
            or parameters["mintype"] != ["1"]
            or parameters["time"] != [f"{t//60:02}:{t%60:02}"]
        ):
            raise ValueError("官方线路复核请求或响应内容错误")
        answer = load(folder / k)
        if answer.get("reach") is not None or answer.get("reachfangan"):
            raise ValueError("运营方新增可达性字段，请单独复核")
        plans[a, b].add(_sha(answer["fangan"]))
        pair = pairs.setdefault(
            (a, b),
            dict(
                origin=a,
                destination=b,
                requests=0,
                knownReach=False,
                cases=0,
                reachable=0,
                matchingLines=0,
                sourceKeys=[],
                checks=[],
            ),
        )
        pair["requests"] += 1
        pair["sourceKeys"].append(k)
        receipts.append(
            dict(
                **r,
                sourceEvents=meta["sourceEvents"],
                provider="map.bjsubway.com",
                licenseStatus=PENDING,
            )
        )
        for d in DATES:
            queries.append({"from": a, "to": b, "day": d, "minute": t, "key": k, "limit": 1})
    if len(queries) != 456 or len(pairs) != 31:
        raise ValueError("未覆盖争议分钟和下一分钟对照")
    result = _run_engine(assets, work / "engine", queries, [], "official-station-replay")
    for req, ans in zip(queries, result["cases"], strict=True):
        if any(ans[k] != v for k, v in req.items()):
            raise ValueError("本地路线与请求不对应")
        comp = compare_query(ans, load(folder / req["key"]))
        group = (req["from"], req["to"])
        pair = pairs[group]
        pair["cases"] += 1
        pair["distinctPlans"] = len(plans[group])
        pair["reachable"] += int(comp["candidateReachable"])
        pair["matchingLines"] += int(comp["lineSequenceMatch"] is True)
        pair["checks"].append(
            {
                k: comp[k]
                for k in (
                    "day",
                    "minute",
                    "plannerLines",
                    "candidateLines",
                    "candidateFirstEventIds",
                    "candidateReachable",
                    "hasBoardingWarning",
                )
            }
        )
    (REPORTS / "official_checks.jsonl").write_bytes(_jsonl(pairs.values()))
    (REPORTS / "route_receipts.jsonl").write_bytes(_jsonl(receipts))
    return dict(
        focusedOperatorRequests=len(receipts),
        focusedOperatorPairs=len(pairs),
        focusedReachKnown=0,
        focusedLocalChecks=len(queries),
        focusedLocalReachable=sum(r["reachable"] for r in pairs.values()),
        focusedLineSequenceMatches=sum(r["matchingLines"] for r in pairs.values()),
    )


def direct_checks(work, assets, table):
    """Test every passenger minute of every disputed column, including adjacent unchanged rows."""
    scopes = load(assets / ASSET)["stations"]
    names = {n["id"]: n["name"] for n in load(assets / "beijing_route_candidate.json")["nodes"]}
    labels = {(s["node"], s["direction"], s["dateGroup"]): s for s in scopes}
    positions = defaultdict(list)
    for p in table["patterns"]:
        for i, node in enumerate(p["nodes"][: min(p["boardLimit"], len(p["nodes"]) - 1)]):
            scope = labels.get((node, p["direction"], p["dateGroup"]))
            if scope is not None and i not in p["passing"]:
                positions[scope["sourceKey"]].extend(
                    (r[2 + i], r[3 + i], r[0], p["nodes"][i + 1]) for r in p["runs"]
                )
    out = []
    totals = Counter()
    for day in DATES:
        expected = []
        queries = []
        for s in scopes:
            if day not in s["weekdays"]:
                continue
            for m, end, first, next_node in sorted(positions[s["sourceKey"]]):
                queries.append(
                    {
                        "from": s["station"],
                        "to": names[next_node],
                        "day": day,
                        "minute": m,
                        "platformLine": s["lineId"],
                        "limit": 1,
                    }
                )
                expected.append((s, first, end))
        response = _run_engine(assets, work / "engine", queries, [], f"direct-review-{day}")["cases"]
        observed = defaultdict(list)
        for query, item, (s, eid, end) in zip(queries, response, expected, strict=True):
            if any(item[k] != v for k, v in query.items()) or not item["options"]:
                raise ValueError(f"原始上车事件不可达 {query}")
            (trip,) = item["options"]
            (step,) = trip["steps"]
            if (
                step["firstEvent"] != eid
                or step["nodes"][0] != s["node"]
                or step["direction"] != s["direction"]
                or step["start"] != query["minute"] * 60
                or item["firstEndSeconds"] != end * 60
            ):
                raise ValueError(f"站图上车分钟与路线引擎不符 {query} {eid} {step['firstEvent']}")
            observed[s["sourceKey"]].append(
                [eid, step["start"], step["end"], bool(trip["boardingWarnings"])]
            )
        for key, trace in observed.items():
            (scope,) = [q for q in scopes if q["sourceKey"] == key]
            out.append(
                dict(
                    sourceKey=key,
                    day=day,
                    lineId=scope["lineId"],
                    station=scope["station"],
                    direction=scope["direction"],
                    dateGroup=scope["dateGroup"],
                    checks=len(trace),
                    mismatches=0,
                    warnings=sum(x[-1] for x in trace),
                    resultSha256=_sha(trace),
                    minuteReferenceSha256=PIN,
                )
            )
            totals.update(checks=len(trace), warnings=sum(x[-1] for x in trace))
    if len(out) != 48 or totals["checks"] != 9390 or totals["warnings"] != 12:
        raise ValueError("未完整重放全部争议方向")
    (REPORTS / "direct_departure_checks.jsonl").write_bytes(_jsonl(out))
    return dict(
        directDepartureChecks=totals["checks"],
        directDepartureWarnings=totals["warnings"],
        directDepartureMismatches=0,
    )


def excluded_boarding(probe, leg, pending):
    if not probe["avoidDisputed"] or probe["delta"] >= 0 or leg["through"]:
        return None
    hit = pending.get((leg["firstEvent"], leg["nodes"][0]))
    if hit is None:
        return None
    if hit["minute"] * 60 != leg["start"]:
        raise ValueError("避开争议的上车事件时间不匹配")
    return leg["firstEvent"]


def replay_changes(work, before, release):
    changes = rows(work / "minute-changes.jsonl")
    plans = signed_probes(changes)
    cautions = {
        (r["firstEventId"], r["node"]): r
        for r in rows(REPORTS / "unmatched_boardings.jsonl")
        if r["category"] not in ("summary_conflict", "weekend_terminal_conflict")
    }
    previous = _run_engine(before / "assets", work / "engine", plans, [], "earlier-package")["cases"]
    current = _run_engine(release / "assets", work / "engine", plans, [], "revised-package")["cases"]
    plus, minus = summarize_checks(plans, previous, current)
    accepted = {
        (r["firstEventId"], r["node"]): r
        for r in rows(REPORTS / "decisions.jsonl")
        if r["disposition"] == "use_departure"
    }
    connections = {q["firstEventId"] for q in rows(REPORTS / "through_checks.jsonl") if q["restored"]}
    outcome = dict(
        checks=len(plans) * 2, newOnly=plus, previousOnly=minus, productionPromotionAllowed=False
    )
    traces = []
    for p, old, new in zip(plans, previous, current, strict=True):
        (best,) = (new if p["delta"] > 0 else old)["options"]
        steps = best["steps"]
        changed = []
        tight = []
        for index, leg in enumerate(steps):
            if leg["walkBasis"]:
                if (
                    index + 1 < len(steps)
                    and leg["buffer"] == 0
                    and leg["end"] == steps[index + 1]["start"]
                ):
                    tight.append(leg["to"])
                continue
            event = leg["firstEvent"]
            if excluded_boarding(p, leg, cautions) is not None:
                changed.append(event)
                continue
            if event in connections and any(s["through"] for s in steps):
                changed.append(event)
                continue
            for n, clock in [(leg["nodes"][0], leg["start"]), (leg["nodes"][-1], leg["end"])]:
                decision = accepted.get((event, n)) or accepted.get((leg["loopEvent"], n))
                if decision is None:
                    continue
                if clock != 60 * decision["posted" if p["delta"] > 0 else "previous"] or (
                    p["delta"] > 0 and leg.get("posterSource") != decision["sourceKey"]
                ):
                    raise ValueError(f"站图未与行程端点对应 {p}")
                changed.append(decision["firstEventId"])
        if not changed or (p["avoidDisputed"] and best["boardingWarnings"]):
            raise ValueError(f"未能将临界时刻差异归入已核对事件 {p}")
        entry = outcome.setdefault(
            p["mode"],
            dict(cases=0, earlier=0, later=0, largestChange=0, zeroSlack=0, origins=Counter()),
        )
        entry["earlier" if p["delta"] < 0 else "later"] += 1
        entry["cases"] += 1
        entry["largestChange"] = max(entry["largestChange"], abs(p["delta"]))
        entry["zeroSlack"] += int(bool(tight))
        entry["origins"][p["from"]] += 1
        traces.append(
            dict(
                origin=p["from"],
                destination=p["to"],
                day=p["day"],
                mode=p["mode"],
                delta=p["delta"],
                firstEventIds=sorted(set(changed)),
                waitingMarginZero=tight,
                warning=bool(best["boardingWarnings"]),
                winningView="current" if p["delta"] > 0 else "previous",
            )
        )
    (REPORTS / "change_replay.json").write_bytes(encode(outcome))
    (REPORTS / "default_change_paths.jsonl").write_bytes(
        _jsonl(q for q in traces if q["mode"] == "standard")
    )
    (work / "impact_paths.jsonl").write_bytes(_jsonl(traces))
    (REPORTS / "all_change_paths.jsonl").write_bytes(_jsonl(traces))
    for name in ["default_cutoff_changes.jsonl", "default_change_paths.jsonl", "change_replay.json"]:
        shutil.copyfile(REPORTS / name, release / name)
    return outcome


def run(work=WORK, before=PREVIOUS, release=RELEASE):
    assets = release / "assets"
    verify_public(REPORTS)
    table = network_view(assets)
    if _sha(table) != load(REPORTS / "summary.json")["projectedViewSha256"]:
        raise ValueError("本次影响评估未使用同一数据包")
    (work / "engine").mkdir(exist_ok=True, parents=True)
    stats = dict(
        asOf=REVIEW_DATE,
        minuteReferenceSha256=PIN,
        productionPromotionAllowed=False,
        physicalTripIdentity="not_proven",
        frozenV11Changed=False,
        activeWarnings=sum(len(q["firstEventIds"]) for q in table["boardingGaps"]),
        retainedOriginalWarnings=sum(
            len(q["firstEventIds"]) for q in table["boardingGaps"] if q["lineId"] == "L13"
        ),
        unknownTransfers=sum(q["seconds"] is None for q in table["walks"]),
        **check_official(work, assets),
        **direct_checks(work, assets, table),
    )
    assemble_results(
        work,
        assets,
        before,
        release,
        stats,
        reviewed_asset=ASSET,
        pin=PIN,
        reports=REPORTS,
        signature_field="minuteReferenceSha256",
        change_file=work / "minute-changes.jsonl",
    )
    replay_changes(work, before, release)
    shutil.copyfile(REPORTS / "walking_sensitivity.jsonl", release / "walking_sensitivity.jsonl")
    render(
        release / "latest_departures.csv",
        release / "all_station_cutoffs.json",
        release / "last_train.html",
        estimates=(release / "transfer_cutoff_changes.csv", release / "estimated_cutoffs.json"),
    )
    return stats


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--work", type=Path, default=WORK)
    cli.add_argument("--release", type=Path, default=RELEASE)
    cli.add_argument("--before", type=Path, default=PREVIOUS)
    args = cli.parse_args()
    print(run(args.work, args.before, args.release))
