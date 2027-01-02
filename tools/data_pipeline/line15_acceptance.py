"""Check the public station audit independently of raw posters, packages and APK."""

import argparse
from collections import Counter

from .line15_sources import verify_public
from .minute_acceptance import public_gate as check_baseline
from .minute_review import REPORTS as PREVIOUS
from .minute_sources import load
from .p0_refresh import digest, encode, rows
from .platform_evidence import ASSET, DATE, PIN, REPORTS

AUDITS = (
    "boarding_checks.json",
    "direction_checks.json",
    "direction_profiles.jsonl",
    "station_mode_checks.jsonl",
    "trial_change_paths.jsonl",
    "directional_samples.json",
    "all_station_cutoffs.json",
    "estimated_cutoffs.json",
    "directional_cutoffs.json",
    "network_summary.json",
    "route_quality.json",
    "profile_checks.jsonl",
    "impact.json",
    "route_comparison.jsonl",
    "walking_sensitivity.jsonl",
    "summary.json",
)


def summary(folder=REPORTS):
    previous = check_baseline(PREVIOUS)
    board = verify_public(folder)

    def report(name):
        return load(folder / (name + ".json"))

    def records(name):
        return rows(folder / (name + ".jsonl"))

    impact = report("impact")
    network = report("network_summary")
    base, estimate, trial, quality = [
        report(n)
        for n in ("all_station_cutoffs", "estimated_cutoffs", "directional_cutoffs", "route_quality")
    ]
    if (
        base["sourceSha256"][ASSET] != PIN
        or any(
            r["sourceSha256"] != base["sourceSha256"] or r["productionPromotionAllowed"] is not False
            for r in (base, estimate, trial, quality)
        )
        or any(r["mismatches"] for r in (base, estimate, trial))
        or quality["differences"]
        or network["platformEvidenceSha256"] != PIN
        or network["officialReachKnown"] != 0
        or impact["referenceSha256"] != PIN
        or impact["allModeDeltas"]
        or impact["changedDatePairs"]
        or impact["afterDigest"] != impact["beforeDigest"]
        or impact["afterDigest"] != base["csvSha256"]
        or impact["finalAcceptance"] is not False
        or trial["scenario"] != "directional_trial"
        or any(
            r["defaultEnabled"] is not False or r["measured"] is not False for r in (estimate, trial)
        )
    ):
        raise ValueError("末班对照与资料版本或适用范围不符")
    pairs = previous["stationGroups"] * (previous["stationGroups"] - 1)
    if (
        base["orderedPairs"] != pairs
        or base["checks"] != 32 * pairs
        or any(
            r["checks"] != 8 * pairs
            or {k["day"] for k in r["rows"]} != {1, 5, 6, 7}
            or len(r["rows"]) != 4
            or any(k["checks"] != 2 * pairs for k in r["rows"])
            for r in (estimate, trial)
        )
    ):
        raise ValueError("末班日期或站对检查不完整")
    events = records("event_evidence")
    guards = records("station_mode_checks")
    ids = {(q["firstEventId"], q["node"], q["sourceKey"], day) for q in events for day in (6, 7)}
    if (
        len(ids) != 384
        or len(guards) != len(ids)
        or ids != {(q["firstEventId"], q["node"], q["sourceKey"], q["day"]) for q in guards}
        or any(
            not (q["warningShown"] and q["excludedInStrictMode"] and q["passageKept"]) or q["retimed"]
            for q in guards
        )
        or Counter(q["disposition"] for q in events)
        != {"unconfirmed_other_print": 112, "no_compatible_print": 80}
        or len({r["firstEventId"] for r in events}) != 96
        or board["physicalTripConfirmed"] is not False
    ):
        raise ValueError("争议上车与经停检查未逐一对应")
    directions = report("direction_checks")
    morning = report("boarding_checks")
    if (
        any(r["mismatches"] or r["reference"] != PIN for r in (directions, morning))
        or directions["reversedTrialUses"]
        or directions["stationaryZeroUses"]
        or directions["walkMeasured"] is not False
        or directions["defaultEnabled"] is not False
        or len(records("direction_profiles")) != directions["independentFrontierChecks"]
        or len(records("profile_checks")) != quality["requestPairs"]
        or 2 * quality["requestPairs"] != quality["profilesCompared"]
        or morning["firstBoundaryChecks"] != 8
        or morning["unchangedClock"] is not True
        or board["unknownWalkDirections"] != 4
        or board["verifiedWalkingSeconds"] != 0
        or board["additionalFirstWarnings"] != len(records("first_boundary_checks"))
    ):
        raise ValueError("首班或步行条件缺少验证")
    changed = records("trial_change_paths")
    slots = {(r["origin"], r["destination"], r["day"]) for r in changed}
    daily = Counter(r["day"] for r in changed)
    od = {(a, b) for a, b, _ in slots}
    margins = Counter()
    for r in changed:
        if (
            r["measured"] is not False
            or r["after"] <= r["before"]
            or r["day"] not in {1, 5}
            or (r["toDirection"], r["sourceRowId"], r["walkSeconds"]) != ("东北行", 219, 210)
            or r["spareSeconds"] != r["availableSeconds"] - r["walkSeconds"]
            or r["spareSeconds"] < 0
        ):
            raise ValueError("末班估值与换乘方向或时间余量不符")
        margins[str(r["spareSeconds"])] += 1
    if (
        len(changed) != len(slots)
        or len(slots) != trial["changedDatePairs"]
        or len(od) != trial["changedOD"]
        or len(slots) != impact["trialChanged"]
        or any(r["earlier"] or r["later"] != daily[r["day"]] for r in trial["rows"])
        or slots != {(a, b, day) for a, b in od for day in (1, 5)}
        or margins != {"30": 1816}
    ):
        raise ValueError("方向试算的重放范围不完整")
    return dict(
        schema="metromind.line15_acceptance.v1",
        checkedOn=DATE,
        platformEvidenceSha256=PIN,
        previousAcceptanceSha256=digest(PREVIOUS / "acceptance.json"),
        candidateChecksPass=True,
        finalMinuteAccepted=False,
        productionPromotionAllowed=False,
        sameServiceMonthProven=False,
        physicalTripIdentity=previous["physicalTripIdentity"],
        retimed=board["retimedBoardings"],
        knownVersionConflicts=len(events),
        guardedBoardings=previous["allMarkedBoardings"] + board["additionalFirstWarnings"],
        newConfirmedWalkingTimes=board["verifiedWalkingSeconds"],
        unknownWalkSeconds=board["unknownWalkDirections"],
        unknownServiceChains=previous["pendingServiceChains"],
        inferredSeams=previous["loopLinksInferred"],
        missingChartScopes=previous["scopeStatus"]["candidate_without_panel"],
        boundaryDifferences=previous["boundaryDifferences"],
        orderedPairs=pairs,
        sixScenarioChecks=sum(q["checks"] for q in [base, estimate, trial]),
        defaultChanges=impact["changedDatePairs"],
        trialChangedDatePairs=len(slots),
        trialChangedOD=len(od),
        trialSlackSeconds=dict(margins),
        blockers=previous["blockers"],
        proof={f: digest(folder / f) for f in AUDITS},
    )


def public_gate(folder=REPORTS):
    computed = summary(folder)
    if encode(computed) != encode(load(folder / "acceptance.json")):
        raise ValueError("公开验收摘要、检查范围或下游状态发生变化")
    return computed


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--public-only", action="store_true")
    if not cli.parse_args().public_only:
        (REPORTS / "acceptance.json").write_bytes(encode(summary()))
    print({k: v for k, v in public_gate().items() if k != "proof"})
