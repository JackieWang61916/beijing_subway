"""Replay station choices, onboard continuity, and four walking directions in the shipped engine."""

from collections import defaultdict
from pathlib import Path
import argparse
import csv
import shutil

from .departure_impact import assemble_results
from .line15_sources import verify_public
from .minute_sources import _jsonl, load, _sha
from .minute_transfers import WALKS, replay_sensitivity, cutoff_for, _legs
from .p0_all_pairs import DATES
from .p0_matrix_report import render, service_minute
from .p0_refresh import digest, rows, encode
from .p0_report import _run_engine
from .pareto_reference import RoundReference
from .platform_evidence import (
    ASSET,
    BASE,
    DATE,
    PIN,
    REPORTS,
    RELEASE,
    WORK,
    reviewed_view,
    reference_walks,
)
from .transfer_profile import ASSET as WALK_ASSET, expand_walks


def _engine(assets, work, questions, name):
    work.mkdir(exist_ok=True, parents=True)
    result = _run_engine(assets, work, questions, [], name)
    for query, actual in zip(questions, result["cases"], strict=True):
        if any(actual[k] != v for k, v in query.items()):
            raise ValueError(f"输入与输出的顺序或内容不一致 {name}")
    return result


def boarding_checks(assets, work):
    notices = rows(REPORTS / "event_evidence.jsonl")
    firsts = rows(REPORTS / "first_boundary_checks.jsonl")
    queries = []

    def direct(a, b, t, d, strict):
        queries.append(
            {
                "from": a,
                "to": b,
                "day": d,
                "minute": t,
                "limit": 1,
                "platformLine": "L15",
                "avoidDisputed": strict,
            }
        )

    for r in notices:
        for d in (6, 7):
            for strict in (False, True):
                direct(r["station"], r["nextStation"], r["candidate"], d, strict)
            direct(r["previousStation"], r["nextStation"], r["leftMinute"], d, True)
    for row in firsts:
        for d in sorted(DATES.keys() & set(row["weekdays"])):
            for strict in (False, True):
                direct("望京西", "关庄", row["publishedFirst"], d, strict)
    actual = iter(_engine(assets, work, queries, "station-guards")["cases"])
    results = []
    for r in notices:
        for d in (6, 7):
            a, b, c = next(actual), next(actual), next(actual)
            (first,) = a["options"]
            (ride,) = first["steps"]
            (passing,) = c["options"]
            (through,) = passing["steps"]
            if (
                ride["firstEvent"] != r["firstEventId"]
                or ride["direction"] != r["direction"]
                or ride["start"] != r["candidate"] * 60
                or ride["end"] != r["rightMinute"] * 60
                or not first["boardingWarnings"]
                or through["firstEvent"] != ride["firstEvent"]
                or passing["boardingWarnings"]
                or through["start"] != r["leftMinute"] * 60
                or through["end"] != ride["end"]
                or any(
                    x["boardingWarnings"] or x["steps"][0]["firstEvent"] == ride["firstEvent"]
                    for x in b["options"]
                )
            ):
                raise ValueError(f"争议过滤越过站位或错配到另一班 {r['firstEventId']}")
            results.append(
                dict(
                    firstEventId=r["firstEventId"],
                    node=r["node"],
                    day=d,
                    sourceKey=r["sourceKey"],
                    candidateConfirmedInApp=True,
                    warningShown=True,
                    excludedInStrictMode=True,
                    passageKept=True,
                    laterChoiceAvailable=b["reachable"],
                    retimed=False,
                )
            )
    early = []
    for r in firsts:
        for d in sorted(DATES.keys() & set(r["weekdays"])):
            a, b = next(actual), next(actual)
            ride = a["options"][0]
            alternative = b["options"][0]
            if (
                ride["steps"][0]["firstEvent"] != r["firstEventId"]
                or not ride["boardingWarnings"]
                or ride["steps"][0]["start"] != r["minute"] * 60
                or alternative["boardingWarnings"]
                or alternative["steps"][0]["start"] <= r["minute"] * 60
            ):
                raise ValueError("望京西首班提醒或避开争议后的行程不符")
            early.append(
                dict(
                    day=d,
                    firstEventId=r["firstEventId"],
                    published=r["publishedFirst"],
                    posted=r["minute"],
                    candidate=r["minute"],
                    strictFirst=alternative["steps"][0]["start"] // 60,
                )
            )
    if len(results) != 384 or len(early) != 4 or next(actual, None) is not None:
        raise ValueError("缺少日期组或站位回归")
    (REPORTS / "station_mode_checks.jsonl").write_bytes(_jsonl(results))
    data = dict(
        reference=PIN,
        events=len(notices),
        chains=len({r["firstEventId"] for r in notices}),
        stationModeChecks=len(results) * 2,
        otherStopChecks=len(results),
        firstBoundaryChecks=2 * len(early),
        firstBoundaryResults=early,
        mismatches=0,
        morningConflictRetained=True,
        unchangedClock=True,
    )
    (REPORTS / "boarding_checks.json").write_bytes(encode(data))
    return data


def direction_requests(directions):
    requests = []
    for item in directions:
        for day in DATES:
            for n in WALKS:
                for trial in (False, True):
                    for estimates in (False, True):
                        for margin in (0, 120):
                            requests.append(
                                {
                                    "from": item["origin"],
                                    "to": item["destination"],
                                    "day": day,
                                    "minute": 465,
                                    "unknown": n * 60,
                                    "buffer": margin,
                                    "directionalTrial": trial,
                                    "estimates": estimates,
                                    "frontier": True,
                                    "showBudget": True,
                                }
                            )
    return requests


def require_direction(request, ref, walk, ride):
    active = request["directionalTrial"] and ref["estimateSeconds"] is not None
    expected = ref["estimateSeconds"] if active else request["unknown"]
    source = {"东北行": 219, "西南行": 220}[ref["toDirection"]] if active else None
    available = ride["start"] - walk["start"] - walk["buffer"]
    slack = available - expected
    if (
        ride["direction"] != ref["toDirection"]
        or walk["nodes"] != [ref["fromNode"], ref["toNode"]]
        or walk["walkBasis"] != ("directional_trial" if active else "unknown")
        or walk["sourceRow"] != source
        or walk["end"] - walk["start"] != expected
        or expected <= 0
        or slack < 0
        or ride["wait"] != slack
        or (
            request.get("showBudget")
            and (walk.get("availableSeconds") != available or walk.get("slackSeconds") != slack)
        )
    ):
        raise ValueError("换乘站、方向、实际使用的假设或余量不符")
    return available, slack


def direction_checks(assets, work, table):
    refs = rows(REPORTS / "transfer_directions.jsonl")
    by_pair = {(r["origin"], r["destination"]): r for r in refs}
    table_doc = load(assets / ASSET)
    general = load(assets / WALK_ASSET)
    baseline = replay_sensitivity(assets, work, table, refs)
    (REPORTS / "walking_sensitivity.jsonl").write_bytes(_jsonl(baseline))
    queries = direction_requests(refs)
    result = _engine(assets, work, queries, "direction-profiles")
    groups = {q["name"]: q["ids"] for q in result["groups"]}
    checking = defaultdict(list)
    for r in result["cases"]:
        checking[r["day"], r["estimates"], r["directionalTrial"]].append(r)
    records = []
    for (day, extra, trial), cases in checking.items():
        views = {**table, "walks": expand_walks(table, general, day)} if extra else table
        if trial:
            views = {**views, "walks": reference_walks(views, table_doc)}
        oracle = RoundReference(views, day)
        for r in cases:
            ref = by_pair[r["from"], r["to"]]
            expected = oracle.frontier(
                groups[r["from"]],
                groups[r["to"]],
                r["minute"],
                margin=r["buffer"],
                unknown=r["unknown"],
            )
            seen = [(q["steps"][-1]["end"], q["transfers"], q["walk"]) for q in r["options"]]
            if not seen or expected != seen:
                raise ValueError(f"有向步行与独立参考算法不符 {r['from']} {r['to']} {expected} {seen}")
            best = r["options"][0]
            before, walk, next_ = best["steps"]
            available, slack = require_direction(r, ref, walk, next_)
            if (
                before["direction"] != ref["fromDirection"]
                or not best["assumption"]
                or walk["buffer"] != r["buffer"]
                or walk["start"] != before["end"] + walk["wait"]
            ):
                raise ValueError("方向试算混入其他换乘或被当作实测")
            records.append(
                dict(
                    origin=r["from"],
                    destination=r["to"],
                    day=day,
                    otherEstimates=extra,
                    trial=trial,
                    fallbackSeconds=r["unknown"],
                    margin=r["buffer"],
                    basis=walk["walkBasis"],
                    walkSeconds=best["walk"],
                    nextBoard=next_["start"] // 60,
                    availableSeconds=available,
                    slackSeconds=slack,
                    sourceRowId=walk["sourceRow"],
                    fromDirection=before["direction"],
                    toDirection=next_["direction"],
                    measured=False,
                )
            )
    samples = []
    late = []
    for d in DATES:
        legs = _legs(table, d, False)
        for item in refs:
            sec = item["estimateSeconds"] or 300
            t, e, f = cutoff_for(
                legs[item["originNode"], item["fromNode"], item["fromDirection"]],
                legs[item["toNode"], item["targetNode"], item["toDirection"]],
                sec,
            )
            samples.append(
                dict(
                    origin=item["origin"],
                    destination=item["destination"],
                    day=d,
                    applied=item["estimateSeconds"] is not None,
                    referenceSeconds=item["estimateSeconds"],
                    cutoff=t,
                    firstEvent=e,
                    nextEvent=f,
                )
            )
            for m in (t, t + 1):
                late.append(
                    {
                        "from": item["origin"],
                        "to": item["destination"],
                        "day": d,
                        "minute": m,
                        "limit": 1,
                        "directionalTrial": True,
                        "unknown": 300,
                        "showBudget": True,
                    }
                )
    checked = _engine(assets, work, late, "direction-boundaries")["cases"]
    for row, a, b in zip(samples, checked[::2], checked[1::2], strict=True):
        if not a["reachable"] or b["reachable"]:
            raise ValueError("转乘末班与下一分钟可达性不一致")
        earlier, walk, later = a["options"][0]["steps"]
        require_direction(a, by_pair[row["origin"], row["destination"]], walk, later)
        if earlier["firstEvent"] != row["firstEvent"] or later["firstEvent"] != row["nextEvent"]:
            raise ValueError("临界换乘并非指定班次")
    uses = [q for q in records if q["basis"] == "directional_trial"]
    reverse = [
        q for q in uses if by_pair[q["origin"], q["destination"]]["sourceDirection"] == "reverse_only"
    ]
    stat = dict(
        reference=PIN,
        approaches=len(refs),
        dateGroups=list(DATES),
        walkAssumptions=[v * 60 for v in WALKS],
        walkMeasured=False,
        defaultEnabled=False,
        trialUses=len(uses),
        reversedTrialUses=len(reverse),
        stationaryZeroUses=sum(r["walkSeconds"] == 0 for r in records),
        trialChecks=len(late),
        fallbackBoundaryChecks=len(baseline) * 2,
        independentFrontierChecks=len(records),
        mismatches=0,
    )
    if len(uses) != 448 or reverse or len(records) != 2240:
        raise ValueError("换乘场景覆盖不完整")
    (REPORTS / "direction_profiles.jsonl").write_bytes(_jsonl(records))
    (REPORTS / "directional_samples.json").write_bytes(encode(samples))
    (REPORTS / "direction_checks.json").write_bytes(encode(stat))
    return stat


def exercise(assets, work):
    verify_public()
    table = reviewed_view(assets)
    if _sha(table) != load(REPORTS / "summary.json")["reviewedViewSha256"]:
        raise ValueError("本次核验与安装包资料不匹配")
    print(boarding_checks(assets, work), flush=True)
    print(direction_checks(assets, work, table), flush=True)


def _replay_trial(assets, work):
    report = load(REPORTS / "directional_cutoffs.json")
    path = work / "directional-checks/directional_cutoff_changes.csv"
    if (
        digest(path) != report["csvSha256"]
        or report["scenario"] != "directional_trial"
        or report["platformEvidenceSha256"] != PIN
        or report["measured"] is not False
    ):
        raise ValueError("方向对照表版本不匹配")
    reverse = {v: k for k, v in DATES.items()}
    plans = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        next(reader)
        for date, a, b, start, end, delta in reader:
            t, u = service_minute(start), service_minute(end)
            if int(delta) != u - t or u <= t:
                raise ValueError("本场景只比对默认 5 分钟与正向估值")
            plans.append(
                {
                    "from": a,
                    "to": b,
                    "day": reverse[date],
                    "minute": u,
                    "oldCutoff": t,
                    "limit": 1,
                    "showBudget": True,
                }
            )
    if len(plans) != report["changedDatePairs"]:
        raise ValueError("未覆盖全部有变化的站对")
    base = _engine(assets, work / "engine", plans, "manual-reference")["cases"]
    alt = _engine(
        assets, work / "engine", [{**q, "directionalTrial": True} for q in plans], "trial-reference"
    )["cases"]
    results = []
    for q, x, y in zip(plans, base, alt, strict=True):
        if x["reachable"] or not y["reachable"]:
            raise ValueError("同一出发分钟未重放出差异")
        (trip,) = y["options"]
        legs = trip["steps"]
        (match,) = [i for i, s in enumerate(legs) if s["walkBasis"] == "directional_trial"]
        walk = legs[match]
        ride = legs[match + 1]
        duration = walk["end"] - walk["start"]
        seconds, source = {"东北行": (210, 219), "西南行": (180, 220)}[ride["direction"]]
        if (
            not trip["assumption"]
            or duration != seconds
            or source != walk["sourceRow"]
            or walk["nodes"] != [report["fromNode"], report["toNode"]]
            or ride["wait"] < 0
            or ride["wait"] != walk["slackSeconds"]
        ):
            raise ValueError("变化行程没有经过所登记的正向站台")
        results.append(
            dict(
                origin=q["from"],
                destination=q["to"],
                day=q["day"],
                before=q["oldCutoff"],
                after=q["minute"],
                toDirection=ride["direction"],
                walkSeconds=duration,
                availableSeconds=walk["availableSeconds"],
                spareSeconds=walk["slackSeconds"],
                sourceRowId=source,
                firstEventId=legs[match - 1]["firstEvent"],
                nextEventId=ride["firstEvent"],
                measured=False,
            )
        )
    (REPORTS / "trial_change_paths.jsonl").write_bytes(_jsonl(results))
    return dict(
        trialChanged=len(results),
        trialReplays=len(results) * 2,
        trialChangedOD=report["changedOD"],
        trialNoMoreThanOneMinuteSpare=sum(r["spareSeconds"] <= 60 for r in results),
        trialMaxDelayMinutes=max((r["after"] - r["before"] for r in results), default=0),
    )


def package_results(assets, work, release, base):
    verify_public()
    profile = load(REPORTS / "route_quality.json")
    directed = load(REPORTS / "directional_cutoffs.json")
    platform = load(REPORTS / "summary.json")
    modes = load(REPORTS / "boarding_checks.json")
    transfer = load(REPORTS / "direction_checks.json")
    if (
        profile["sourceSha256"][ASSET] != PIN
        or profile["differences"]
        or directed["mismatches"]
        or _sha(reviewed_view(assets)) != platform["reviewedViewSha256"]
        or directed["sourceSha256"] != profile["sourceSha256"]
        or modes["mismatches"]
        or transfer["mismatches"]
        or modes["reference"] != PIN
        or transfer["reference"] != PIN
    ):
        raise ValueError("专项核验与站图补充表不符")
    summary = dict(
        asOf=DATE,
        referenceSha256=PIN,
        physicalTripConfirmed=False,
        serviceMonthProven=False,
        retimedBoardings=0,
        walkMeasured=False,
        unknownDirections=4,
        productionPromotionAllowed=False,
        finalAcceptance=False,
        previousPackage=base.name,
        directionalTrialChecks=directed["checks"],
        stationModeChecks=modes["stationModeChecks"],
        throughChecks=modes["otherStopChecks"],
        firstCheckCount=modes["firstBoundaryChecks"],
        paretoChecks=profile["profilesCompared"],
        walkProfileChecks=transfer["independentFrontierChecks"],
        confirmedRetimings=0,
        activeWarningPositions=256,
        **_replay_trial(assets, work),
    )
    assemble_results(
        work,
        assets,
        base,
        release,
        summary,
        reviewed_asset=ASSET,
        pin=PIN,
        reports=REPORTS,
        signature_field="platformEvidenceSha256",
        change_file=work / "old-vs-new.jsonl",
    )
    if summary["allModeDeltas"] != 0 or summary["beforeDigest"] != summary["afterDigest"]:
        raise ValueError("常规条件的末班发生了预期外的变动，须逐条复核")
    for name in (
        "walking_sensitivity.jsonl",
        "directional_samples.json",
        "directional_cutoffs.json",
        "trial_change_paths.jsonl",
    ):
        shutil.copyfile(REPORTS / name, release / name)
    shutil.copyfile(
        work / "directional-checks/directional_cutoff_changes.csv",
        release / "directional_cutoff_changes.csv",
    )
    render(
        release / "latest_departures.csv",
        release / "all_station_cutoffs.json",
        release / "last_train.html",
        estimates=(release / "transfer_cutoff_changes.csv", release / "estimated_cutoffs.json"),
    )
    return summary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--work", type=Path, default=WORK)
    cli.add_argument("--release", type=Path, default=RELEASE)
    cli.add_argument("--before", type=Path, default=BASE)
    cli.add_argument("--mode", choices=("exercise", "assemble", "all"), default="all")
    opts = cli.parse_args()
    if opts.mode != "assemble":
        exercise(opts.release / "assets", opts.work / "extra")
    if opts.mode != "exercise":
        print(package_results(opts.release / "assets", opts.work, opts.release, opts.before))
