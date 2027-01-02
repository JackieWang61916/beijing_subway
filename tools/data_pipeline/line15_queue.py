"""Add dated review findings to the existing queue without renumbering earlier events."""

from collections import defaultdict
import json

from .line15_sources import verify_public
from .minute_queue import TRANSFER_FILE
from .minute_review import PIN as MINUTE_PIN
from .minute_sources import _sha
from .platform_evidence import DATE, REPORTS, PIN
from .p0_refresh import rows

CHECKED = dict(
    checkedOn=DATE,
    sameServiceMonthProven=False,
    retimed=False,
    secondsEvidence=False,
    physicalTripConfirmed=False,
)


def _sources():
    receipts = {q["key"]: q for q in rows(REPORTS / "receipts.jsonl")}

    def attach(*keys):
        return [
            {k: r[k] for k in ("key", "url", "sha256", "licenseStatus", "collectedAt", "provider")}
            for r in (receipts[key] for key in dict.fromkeys(keys))
        ]

    return attach


def transfer_reviews(items):
    verify_public()
    grouped = defaultdict(list)
    for r in rows(REPORTS / "transfer_directions.jsonl"):
        grouped[r["fromNode"], r["toNode"]].append(r)
    attach = _sources()
    for item in items:
        cp = item["currentCandidate"]
        values = grouped.pop((cp["fromNode"], cp["toNode"]))
        if (
            cp["timingSeconds"] is not None
            or cp["assumptionSeconds"] != 300
            or not values
            or any(
                q["transferType"] != cp["transferType"]
                or q["plannerGapSeconds"] != cp["plannerGapSec"]
                or q["seconds"] is not None
                or q["walkMeasured"]
                for q in values
            )
        ):
            raise ValueError("不可更改官方拓扑或将累计时间改为实测值")
        eligible = any(r["estimateSeconds"] is not None for r in values)
        cp.update(
            trialAllowed=eligible,
            trialDefaultEnabled=False,
            approaches=[
                {
                    field: r[field]
                    for field in (
                        "origin",
                        "destination",
                        "fromDirection",
                        "toDirection",
                        "requiresExit",
                        "reentryRequired",
                        "samePlatform",
                        "estimateSeconds",
                        "sourceDirection",
                        "walkMeasured",
                        "basis",
                        "probeKeys",
                        "controls",
                    )
                }
                for r in values
            ],
        )
        item["manualReview"].update(
            checkedOn=DATE,
            plannerQueries=sum(r["probeCount"] for r in values),
            controlsChecked=True,
            measuredWalkingTime=False,
            sameMonthSource=False,
            sourceArchive="line15_2026-12-31/transfer_directions.jsonl",
            reverseTimingCopied=False,
        )
        original = [r for r in item["sourceCandidates"] if not r.get("key")]
        # Preserve the original receipt ID for comparison with the previous release.
        prior = [r for r in item["sourceCandidates"] if r.get("key") == "gh/metadata.json5"]
        if not prior:
            from .minute_review import REPORTS as earlier

            prior = [r for r in rows(earlier / "receipts.jsonl") if r["key"] == "gh/metadata.json5"]
        item["sourceCandidates"] = (
            original + prior + attach(*values[0]["sourceKeys"], *[q["probeKeys"][0] for q in values])
        )
    if grouped:
        raise ValueError("换乘复核队列缺少方向")
    return items


def apply_reviews(queue, minutes, reference):
    if _sha(minutes) != MINUTE_PIN or _sha(reference) != PIN:
        raise ValueError("专项证据与原分钟补充表不匹配")
    verify_public()
    attach = _sources()
    panels = {r["sourceKey"]: r for r in rows(REPORTS / "station_checks.jsonl") if r["target"]}
    events = defaultdict(list)
    for r in rows(REPORTS / "event_evidence.jsonl"):
        events[r["sourceKey"]].append(r)
    boundary = [row for row in reference["firstBoundaries"]]
    for item in queue:
        if item["lineId"] != "L15":
            continue
        cp = item["currentCandidate"]
        if (
            item["issueType"] == "station_boundary_discrepancy"
            and item["station"] == "望京西"
            and item["direction"] == "西行"
        ):
            if {(r["candidateFirst"], r["officialFirst"]) for r in cp["comparisons"]} != {(307, 306)}:
                raise ValueError("首班记录有变化")
            item.update(
                eventIds=[r["firstEventId"] for r in boundary],
                reviewStatus="warn_earlier_first_summary",
                conclusion="preserve_first_clock_and_warn_before_boarding",
                manualReview=dict(**CHECKED, firstConflictAcrossBothGroups=True),
                sourceCandidates=attach(
                    "official/getTimeinfos.json",
                    boundary[0]["detailKey"],
                    *[q["sourceKey"] for q in boundary],
                    "git/current/line15.json5",
                ),
            )
            cp.update(
                warningAtBoarding=True,
                publishedFirst=306,
                postedFirst=307,
                retimed=False,
                warningEventIds=item["eventIds"],
            )
            boundary.clear()
        if item["issueType"] != "poster_sequence_difference":
            continue
        key = item["sourceCandidates"][0]["key"]
        if key not in panels:
            continue
        panel = panels.pop(key)
        findings = events.pop(key)
        if (
            sorted(q["firstEventId"] for q in findings) != item["eventIds"]
            or cp["warningEventIds"] != item["eventIds"]
            or any(panel[k] != item[k] for k in ("direction", "station", "dateGroup"))
        ):
            raise ValueError("双休日预警与上一版事件不匹配")
        cp.update(
            noCompatiblePrint=sorted(q["firstEventId"] for q in findings if not q["betweenPrinted"]),
            otherPrintUnconfirmed=sorted(q["firstEventId"] for q in findings if q["betweenPrinted"]),
            printedCount=panel["printedCount"],
            boardingCount=panel["boardingCount"],
            commonCount=panel["commonCount"],
            posterOnly=panel["posterOnly"],
            rawComparisonStatus="earlier_sequence",
            candidatePrecision="minute",
        )
        item.update(
            conclusion="older_poster_confirmed_no_same_month_departure_identity",
            manualReview=dict(
                **CHECKED,
                oldVersionConfirmed=True,
                verifiedOtherStopsPerChain=17,
                note="本站双休日图有 158 班，两侧对应站各 150 班。保留候选分钟并仅在本站上车时提醒。",
            ),
            sourceCandidates=attach(
                key,
                panel["detailKey"],
                findings[0]["leftKey"],
                findings[0]["rightKey"],
                panel["archiveKey"],
                "git/history/558971e55b-line15.json5",
                "git/history/4c40d92cf5-line15.json5",
                "git/current/line15.json5",
                "git/issue-34.json",
                "git/issue-35.json",
                "git/issue-35-comments.json",
                "explore/andy/bj-full.json",
                "explore/boy/imgs/" + key.split("/")[-1],
            ),
        )
    if panels or events or boundary:
        raise ValueError("仍有专项记录未合入原始队列")
    transfer_reviews([r for r in queue if r["issueType"] == "transfer_direction_and_type"])
    for q in rows(REPORTS / "derived_outliers.jsonl"):
        queue.append(
            dict(
                queueId=f"p0-l15-derived-{q['firstEventId']}-{q['kept']}",
                issueType="derived_clock_disagreement",
                lineId="L15",
                station=q["station"],
                direction=q["direction"],
                dateGroup=q["dateGroup"],
                toStation=q["sourceStation"],
                eventIds=[q["firstEventId"]],
                currentCandidate=q,
                reviewStatus="preserve_station_over_offset",
                manualReview=dict(**CHECKED),
                conclusion="offset_is_not_independent_departure_evidence",
                sourceCandidates=attach(
                    q["sourceKey"], "git/current/line15.json5", "git/issue-35-comments.json"
                ),
            )
        )
    if len({r["queueId"] for r in queue}) != len(queue):
        raise ValueError("复核编号冲突")


if __name__ == "__main__":
    result = transfer_reviews(rows(TRANSFER_FILE))
    TRANSFER_FILE.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in result), encoding="utf8", newline="\n"
    )
