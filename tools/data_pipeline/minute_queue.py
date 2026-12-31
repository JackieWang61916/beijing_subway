"""Merge reviewed minutes and proof gaps into the active queue, retaining historical IDs."""

from collections import defaultdict
from copy import deepcopy
import json

from .departure_review import apply_reference
from .line10_loop import line10_view
from .minute_review import REVIEW_DATE, REPORTS, apply_minutes
from .minute_sources import verify_public
from .p0_refresh import PUBLIC, digest, rows

TRANSFER_FILE = REPORTS.parent / "network_transfer_review_queue.jsonl"
LOCKED = dict(
    checkedOn=REVIEW_DATE, physicalTripConfirmed=False, secondsEvidence=False, serviceMonthProven=False
)


def _evidence():
    # Keep primary dated receipts for earlier readings, prefer latest dated confirmations when present.
    docs = {r["key"]: r for r in rows(PUBLIC / "poster_inventory.jsonl")}
    for fn in ("receipts", "walking_receipts", "line4_receipts", "december_followup"):
        for r in rows(REPORTS / (fn + ".jsonl")):
            docs[r["key"]] = r

    def attach(*keys):
        fields = ("key", "url", "sha256", "provider", "licenseStatus", "collectedAt")
        return [
            {k: docs[name][k] for k in fields if k in docs[name]}
            for name in dict.fromkeys(keys)
            if name
        ]

    return attach


def transfer_items(items):
    attach = _evidence()
    by_edge = defaultdict(list)
    for r in rows(REPORTS / "walking_evidence.jsonl"):
        by_edge[r["fromNode"], r["toNode"]].append(r)
    for item in items:
        cp = item["currentCandidate"]
        approaches = by_edge.pop((cp["fromNode"], cp["toNode"]))
        if not approaches or any(
            r["transferType"] != cp["transferType"]
            or r["plannerGapSeconds"] != cp["plannerGapSec"]
            or r["seconds"] is not None
            or r["walkMeasured"]
            or r["sameMonthWalk"]
            for r in approaches
        ):
            raise ValueError("换乘方向、规划差值或秒数依据不符")
        cp.update(
            timingSeconds=None,
            assumptionSeconds=300,
            assumptionAdjustable=True,
            timeRestrictions="not_confirmed",
            approaches=[
                {
                    k: r[k]
                    for k in (
                        "origin",
                        "destination",
                        "fromDirection",
                        "toDirection",
                        "requiresExit",
                        "samePlatform",
                        "reentryRequired",
                        "basis",
                        "estimateSeconds",
                        "walkMeasured",
                        "probes",
                        "controlKeys",
                    )
                }
                for r in approaches
            ],
        )
        item["manualReview"].update(
            checkedOn=REVIEW_DATE,
            sameMonthSource=False,
            secondsEvidence=False,
            measuredWalkingTime=False,
            sameMonthPlanner=True,
            transferTypeConfirmed=True,
            directionConfirmed=True,
            controlsChecked=True,
            plannerTimeIsWalkingTime=False,
            sourceArchive="minute_review_2026-12-31/walking_receipts.jsonl",
        )
        direct = [v for v in item["sourceCandidates"] if "key" not in v]
        item["sourceCandidates"] = direct + attach(
            *approaches[0]["sourceKeys"], approaches[0]["probes"][0]["key"]
        )
    if by_edge:
        raise ValueError("遗漏步行换乘方向")
    return items


def _append_checks(queue, active, attach):
    groups = defaultdict(list)
    for row in rows(REPORTS / "line2_seams.jsonl"):
        groups[row["direction"], row["dateGroup"]].append(row)
    scopes = rows(REPORTS / "boarding_coverage.jsonl")
    labels = {r["node"]: r["station"] for r in scopes}
    for i, ((dr, group), links) in enumerate(sorted(groups.items()), 1):
        a, b = links[0]["fromNode"], links[0]["toNode"]
        left, right = [
            next(r for r in scopes if (r["node"], r["direction"], r["dateGroup"]) == (node, dr, group))
            for node in (a, b)
        ]
        origins = {
            row[0]
            for p in active["patterns"]
            if p["lineId"] == "L2"
            and p["direction"] == dr
            and p["dateGroup"] == group
            and p["nodes"][0] == b
            for row in p["runs"]
        }
        linked = {x["nextEventId"] for x in links}
        if len(linked) != len(links) or not linked <= origins:
            raise ValueError("环线接续并非唯一有向匹配")
        queue.append(
            dict(
                queueId=f"p0-l2-seam-{i:02d}",
                lineId="L2",
                direction=dr,
                dateGroup=group,
                station=labels[a],
                toStation=labels[b],
                issueType="loop_seam_inference",
                eventIds=[r["firstEventId"] for r in links],
                reviewStatus="inferred_ordered_seam",
                currentCandidate=dict(
                    links=len(links),
                    pairedIds=[r["nextEventId"] for r in links],
                    unassignedStarts=len(origins - linked),
                    independentStartIds=sorted(origins - linked),
                    retimed=False,
                ),
                conclusion="ordered_suffixes_only_no_physical_identity",
                manualReview=dict(**LOCKED),
                sourceCandidates=attach(*left["sourceKeys"], *right["sourceKeys"], "gh/line2.json5"),
            )
        )
    for lid in ("YZ-T1", "XJ"):
        missing = [r for r in scopes if not r["sourceKeys"] and r["lineId"] == lid]
        (source,) = [r for r in rows(REPORTS / "december_followup.jsonl") if r.get("lineId") == lid]
        queue.append(
            dict(
                queueId="p0-coverage-" + lid.lower(),
                lineId=lid,
                direction="双向",
                dateGroup="全日期组",
                station="全线",
                toStation="全线",
                issueType="no_operator_station_chart",
                eventIds=[],
                reviewStatus="source_missing",
                currentCandidate=dict(
                    scopes=len(missing),
                    boardings=sum(q["boardingCount"] for q in missing),
                    retimed=False,
                ),
                manualReview=dict(**LOCKED),
                conclusion="candidate_minutes_only_no_independent_station_image",
                sourceCandidates=attach(source["key"]),
            )
        )
    for r in rows(REPORTS / "service_exceptions.jsonl"):
        queue.append(
            dict(
                queueId="p0-special-" + r["lineId"].lower(),
                lineId=r["lineId"],
                direction="按公告",
                dateGroup=r["serviceDate"],
                station="、".join(r["namedBoardingStations"]),
                toStation="按公告",
                issueType="temporary_service",
                eventIds=[],
                reviewStatus="excluded_regular_schedule",
                currentCandidate=dict(applied=False, annual=False, retimed=False),
                manualReview=dict(**LOCKED),
                conclusion=r["reason"],
                sourceCandidates=attach(r["sourceKey"]),
            )
        )
    for i, r in enumerate(rows(REPORTS / "virtual_links.jsonl"), 1):
        a, b = r["fromNode"].split(":")[0], r["toNode"].split(":")[0]
        queue.append(
            dict(
                queueId=f"p0-virtual-{i:02d}",
                lineId=a + "→" + b,
                direction=a + "→" + b,
                dateGroup="全日期组",
                station=r["fromStation"],
                toStation=r["toStation"],
                issueType="candidate_walk_link",
                eventIds=[],
                reviewStatus="candidate_only",
                currentCandidate=r,
                manualReview=dict(**LOCKED),
                conclusion="directional_estimate_not_official_transfer",
                sourceCandidates=attach("gh/metadata.json5"),
            )
        )


def apply_reviews(queue, base, weekend, loop, departures, reference):
    if any(v is None for v in (weekend, loop, departures)):
        raise ValueError("复核队列缺少上一版发车资料")
    source = apply_reference(base, departures, line10_view(base, loop, station_reference=weekend))
    active = apply_minutes(source, reference)
    verify_public(REPORTS)
    if (
        digest(REPORTS / "walking_evidence.jsonl") != reference["walkEvidenceSha256"]
        or digest(REPORTS / "boarding_coverage.jsonl") != reference["coverageSha256"]
    ):
        raise ValueError("复核队列证据与安装包不同")
    attach = _evidence()
    scopes = {r["sourceKey"]: r for r in reference["stations"]}
    alerts = {r["sourceKey"]: r for r in reference["additionalCautions"]}
    details = {r["sourceKey"]: r for r in rows(REPORTS / "panels.jsonl")}
    through = {r["conflictEventId"]: r for r in reference["connections"]}
    notices = {q["node"] for q in reference["matchedBoundaries"]}
    extension = reference["turnback"]
    turn = rows(REPORTS / "line4_observations.jsonl")
    meta = {r["lineId"]: r["key"] for r in rows(REPORTS / "december_followup.jsonl") if r.get("lineId")}
    for item in queue:
        issue = item["issueType"]
        cp = item["currentCandidate"]
        if issue == "station_boundary_discrepancy":
            refs = [
                r
                for r in reference["matchedBoundaries"]
                if r["direction"] == item["direction"]
                and any(
                    s["node"] == r["node"]
                    and s["station"] == item["station"]
                    and s["lineId"] == item["lineId"]
                    for s in reference["stations"]
                )
            ]
            if refs:
                (ref,) = refs
                notices.remove(ref["node"])
                readings = [s for s in reference["stations"] if s["node"] == ref["node"]]
                changes = [e for s in readings for e in s["decisions"] if e["boundary"]]
                cp["previousComparisons"] = deepcopy(cp["comparisons"])
                for r in cp["comparisons"]:
                    r["status"] = "match"
                    for e in changes:
                        field = {
                            "first": "candidateFirst",
                            "full_last": "candidateFullLast",
                            "short_last": "candidateLast",
                        }[e["boundary"]]
                        r[field] = e["posted"]
                item.update(
                    eventIds=[e["firstEventId"] for e in changes],
                    reviewStatus="confirmed_station_boundary",
                    conclusion="summary_and_station_departure_agree",
                    manualReview=dict(**LOCKED, minuteViewOnly=True),
                    sourceCandidates=attach(
                        "official/getTimeinfos.json", *[s["sourceKey"] for s in readings]
                    ),
                )
            continue
        if issue == "through_station_minute_conflict":
            link = through.pop(cp["eventId"])
            if item["eventIds"] != [link["firstEventId"], link["conflictEventId"], link["nextEventId"]]:
                raise ValueError("跨线争议事件引用有误")
            (pair,) = [
                p for p in active["throughServices"] if p["firstEventId"] == link["firstEventId"]
            ]
            cp.update(
                previousMinute=cp["candidateMinute"],
                candidateMinute=link["posted"],
                retimed=False,
                throughEnabled=True,
                transferCount=0,
                stationMarkersChecked=len(pair["sourceKeys"]),
            )
            item.update(
                reviewStatus="restored_poster_through_candidate",
                conclusion="linked_at_equal_seam_verified_23_posters",
                manualReview=dict(**LOCKED, minuteViewOnly=True),
                sourceCandidates=attach(
                    link["sourceKey"],
                    "images/1017.jpg",
                    "images/415.jpg",
                    "official/through-announcement.html",
                    "gh/line9.json5",
                    "gh/fangshan-line.json5",
                ),
            )
            continue
        if issue == "official_boarding_dispute":
            item["manualReview"].update(**LOCKED, downstreamPanels=7, downstreamConfirmsBoarding=False)
            item["sourceCandidates"] = attach(
                "images/m24-31.jpg",
                "moa/bounds-24.html",
                *[f"images/m24-{i}.jpg" for i in range(29, 4, -4)],
            )
            continue
        if issue not in ("poster_sequence_difference", "dwell_supplement_scope"):
            continue
        key = item["sourceCandidates"][0]["key"]
        if key in scopes:
            s = scopes.pop(key)
            edits = s["decisions"]
            ids = [e["firstEventId"] for e in edits if e["flagged"]]
            if s["lineId"] == "L13":
                if sorted(ids) != sorted(cp["warningEventIds"]):
                    raise ValueError("13 号线边界警告变化")
                item["manualReview"].update(**LOCKED, retainedOriginalWarnings=len(ids))
                item["sourceCandidates"] = (
                    attach(
                        key,
                        "official/getTimeinfos.json",
                        "detail/150998293.json",
                        "gh/line13.json5",
                        "gh/issue-30.json",
                        details[key]["archiveKey"],
                    )
                    + item["sourceCandidates"][1:]
                )
                continue
            if sorted(ids) != item["eventIds"]:
                raise ValueError("旧预警与上车时刻不匹配")
            linked = [e["firstEventId"] for e in edits if not e["flagged"]]
            cp.update(
                warningAtBoarding=False,
                resolvedWarningIds=ids,
                linkedEventIds=linked,
                appliedBoardings=len(edits),
                minuteChanges=[[e["firstEventId"], e["previous"], e["posted"]] for e in edits],
            )
            evidence = details[key]
            item.update(
                eventIds=sorted(ids + linked),
                reviewStatus="reviewed_departure_minutes",
                conclusion="posted_departures_only_keep_original_arrival_scope",
                manualReview=dict(**LOCKED, minuteViewOnly=True, checkedAdjacentStations=True),
                sourceCandidates=attach(
                    key,
                    evidence["detailKey"],
                    evidence["archiveKey"],
                    evidence["oldKey"],
                    evidence["peerKey"],
                    *s["linkedPanels"],
                    *[k for e in edits for k in e["adjacentKeys"]],
                ),
            )
        elif key in alerts:
            warning = alerts.pop(key)
            cp.update(
                warningAtBoarding=True,
                warningEventIds=warning["firstEventIds"],
                eventMinutesSha256=warning["eventMinutesSha256"],
            )
            item["manualReview"].update(**LOCKED)
            item.update(
                eventIds=warning["firstEventIds"],
                reviewStatus="warn_unmatched_boarding",
                conclusion=warning["category"],
                sourceCandidates=attach(
                    key,
                    *[q["key"] for q in item["sourceCandidates"] if q["key"].startswith("images/")],
                    meta[item["lineId"]],
                    "gh/TODO.md",
                    "gh/issue-34.json",
                ),
            )
        elif key == turn[-2]["sourceKey"]:
            item.update(
                eventIds=[extension["firstEventId"]],
                reviewStatus="restrict_unproven_tail",
                conclusion="no_public_2106_boarding_to_xingong",
                manualReview=dict(
                    **LOCKED, markersToXingong=2, markersToGongyixiqiao=21, absentOnwardBoards=2
                ),
                sourceCandidates=attach(
                    key,
                    "gh/issue-32.json",
                    "gh/line4.json5",
                    "gh/versions/629ce448-line4.json5",
                    *[r["sourceKey"] for r in turn],
                ),
            )
            cp.update(
                retainedTerminal="公益西桥",
                heldTerminal="新宫",
                heldBoardingMinute=1266,
                warningAtBoarding=False,
            )
    if scopes or alerts or through or notices:
        raise ValueError("分钟复核队列未覆盖全部目标")
    transfer_items([q for q in queue if q["issueType"] == "transfer_direction_and_type"])
    _append_checks(queue, active, attach)
    if len(queue) != len({r["queueId"] for r in queue}):
        raise ValueError("复核项编号重复")


if __name__ == "__main__":
    result = transfer_items(rows(TRANSFER_FILE))
    TRANSFER_FILE.write_text(
        "".join(json.dumps(q, ensure_ascii=False) + "\n" for q in result), encoding="utf8", newline="\n"
    )
