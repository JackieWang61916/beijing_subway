"""Build the P0 review queue for withheld timetable and transfer evidence."""
from __future__ import annotations
import argparse,json
from collections import defaultdict
from pathlib import Path
from typing import Any

REPO_URL="https://github.com/MuNingWang/beijing-subway-timetables"
COMMIT="974a979d8a522cb657be9c8c17796030d075fd3b"
DEPARTURES_PATH="data/2026/2026-10/processed/bjsubway_departures.jsonl"
FIRST_LAST_PATH="data/2026/2026-10/processed/first_last.jsonl"
DEPARTURES_SHA256="10BF450374A3801EF8740079CBBC29911247124781B42982090680AA1C2F94AA"
FIRST_LAST_SHA256="C52B906DDEE0F3746652DAE41E385B035AF138F4FF439BFCCF610431BA71C759"
LINE_NAMES={"L8":"8号线","L1-BT":"1号线八通线"}
L1_OFFICIAL_SOURCES = [
    {
        "sourceId": "beijing_subway_line1_station_202603",
        "publisher": "北京市地铁运营有限公司",
        "url": "https://www.bjsubway.com/station/xltcx/line1/2013-08-19/14.html",
        "publishedAt": "2026-03",
        "evidence": "复兴门页面列出苹果园、环球度假区方向及四惠东半程末车",
        "sourceMonthMatch": False,
    },
    {
        "sourceId": "mtr_line1_distances",
        "publisher": "北京京港地铁有限公司",
        "url": "https://www.mtr.bj.cn/service/line/timetable/line-1.html",
        "publishedAt": None,
        "evidence": "站序与站间距参考，不提供可登乘班次证据",
        "sourceMonthMatch": False,
    },
    {
        "sourceId": "beijing_government_line1_segment_operation_202611",
        "publisher": "北京市人民政府门户网站（来源：北京地铁）",
        "url": "https://www.beijing.gov.cn/fuwu/bmfw/sy/jrts/202611/t20261114_4945882.html",
        "publishedAt": "2026-11-14",
        "evidence": "官方公告确认特定施工时段分段运营，并调整苹果园与环球度假区方向终点",
        "sourceMonthMatch": False,
        "appliesToCandidateServiceDate": False,
    },
    {
        "sourceId": "beijing_government_line1_station_closure_202612",
        "publisher": "北京市人民政府门户网站（来源：北京地铁）",
        "url": "https://www.beijing.gov.cn/fuwu/bmfw/sy/jrts/202612/t20261208_4976250.html",
        "publishedAt": "2026-12-08",
        "evidence": "官方公告确认天安门西站 B 口临时封闭，但未改变列车时刻或短交路身份",
        "sourceMonthMatch": True,
        "appliesToCandidateServiceDate": False,
    },
]
CONFIRMED_L8_MINUTES={437,465,493,521,549,577,605,633,661,689,717,745,773,801,829,585}
ARCHIVE_CONFLICTS={("L8","工作日","木樨园","海户屯",1401),
                   ("L8","双休日","金鱼胡同","王府井",1212)}

TRANSFER_QUEUE_PATH = Path(__file__).resolve().parents[2] / "data/sources/network_transfer_review_queue.jsonl"
P0 = TRANSFER_QUEUE_PATH.parent / "p0_2026-12-27"

def _load_jsonl(path: Path|None)->list[dict[str,Any]]:
    if not path or not path.is_file(): return []
    return [json.loads(x) for x in path.read_text(encoding="utf8").splitlines() if x.strip()]

def _source_candidate(path,digest,record=None):
    result={"repository":REPO_URL,"commit":COMMIT,"file":path,"fileSha256":digest,"licenseStatus":"unknown_pending_review"}
    if record:
        result.update({"sourceImage":record.get("source_image"),"sourceImageUrl":record.get("source_url"),
            "sourceImageSha256":record.get("source_image_sha256"),"transcriptionStatus":record.get("transcription_status"),
            "uncertainRows":record.get("uncertain_rows")})
    return result

def build_queue(timetable,departures=(),first_last=(),transfer_reviews=None,*,station_reference=None,loop_reference=None,departure_reference=None,minute_reference=None,platform_evidence=None):
    queue=[]
    for detail in timetable.get("withheldDetails",[]):
        line=detail.get("lineId");reason=detail["reason"]
        if line=="L8" and reason!="non_increasing_time":continue
        if line=="L1-BT" and reason!="unequal_station_counts":continue
        if line not in {"L8","L1-BT"}:continue
        station = detail.get("fromStation") or detail.get("station")
        counts = detail.get("stationCounts")
        if station is None and isinstance(counts, dict) and counts:
            station = next(iter(counts))
        destination = detail.get("toStation")
        if destination is None and isinstance(counts, dict) and counts:
            destination = next(reversed(counts))
        source_records=[r for r in departures if r.get("line_name")==LINE_NAMES[line] and
            r.get("station") in {station,destination} and r.get("date_group")==detail.get("dateGroup")]
        first_last_records=[r for r in first_last if r.get("line_name")==LINE_NAMES[line] and r.get("station") in {station,destination}]
        evidence=[_source_candidate(DEPARTURES_PATH,DEPARTURES_SHA256,r) for r in source_records[:8]]
        if line == "L1-BT":
            evidence.extend(L1_OFFICIAL_SOURCES)
        if first_last_records:evidence.append(_source_candidate(FIRST_LAST_PATH,FIRST_LAST_SHA256))
        from_minute=detail.get("fromMinute")
        conflict_key=(line,detail.get("dateGroup"),station,destination,from_minute)
        if conflict_key in ARCHIVE_CONFLICTS:
            review_status="withheld_archive_month_mismatch"
            conclusion="source_month_conflict_no_current_month_seconds"
        elif line=="L8" and from_minute in CONFIRMED_L8_MINUTES:
            review_status="withheld_confirmed_minute_no_seconds"
            conclusion="source_image_confirms_same_minute_no_seconds"
        elif line=="L1-BT":
            review_status="withheld_current_month_notice_scope_unresolved"
            conclusion="current_month_notice_found_candidate_event_scope_unresolved"
        else:
            review_status="pending_manual_review"
            conclusion=None
        item={"queueId":f"p0-{line.lower()}-{len(queue)+1:03d}","lineId":line,"direction":detail.get("direction"),
            "dateGroup":detail.get("dateGroup"),"station":station,"toStation":destination,
            "issueType":"adjacent_station_same_minute" if reason=="non_increasing_time" else "short_or_partial_route_station_count",
            "reason":reason,"eventIds":[v for k in ("fromEventId","toEventId") if (v:=detail.get(k)) is not None],
            "currentCandidate":{k:detail[k] for k in ("fromMinute","toMinute","ordinal","stationCounts","routeNames") if k in detail},
            "sourceCandidates":evidence,"reviewStatus":review_status,"conclusion":conclusion,
            "manualReview":({"checkedOn":"2026-12-19","archiveMonth":"2026-10",
                             "secondsEvidence":False,"sameMinuteVisible":True}
                            if review_status=="withheld_confirmed_minute_no_seconds" else
                            {"checkedOn":"2026-12-19","archiveMonth":"2026-10",
                             "secondsEvidence":False,"sameMinuteVisible":False}
                            if review_status=="withheld_archive_month_mismatch" else
                            {"checkedOn":"2026-12-19","sameMonthSource":True,
                             "boundaryEvidence":True,"routeIdentityConfirmed":False,
                             "eventScopeConfirmed":False}
                            if review_status=="withheld_current_month_notice_scope_unresolved" else None),
            "allowedActions":["verified","withheld","source_missing"],
            "doNotDo":["do_not_add_one_minute_automatically","do_not_use_planner_duration_as_arrival",
                       "do_not_extend_a_short_route_to_full_route"]}
        if not evidence:item["sourceCandidates"].append({"status":"source_candidate_not_downloaded","repository":REPO_URL,
            "commit":COMMIT,"licenseStatus":"unknown_pending_review"})
        queue.append(item)
    if transfer_reviews is None:
        transfer_reviews = _load_jsonl(TRANSFER_QUEUE_PATH)
    queue.extend(transfer_reviews)
    if timetable.get("auditStatus") == "p0_crosschecked_2026-12-27":
        _current_checks(queue, timetable)
    if station_reference is not None:
        _apply_line9_review(queue,timetable,station_reference)
    if loop_reference is not None:
        from .line10_queue import apply_reviews
        apply_reviews(queue,timetable,loop_reference)
        if departure_reference is None:
            from .station_trials import apply_findings
            apply_findings(queue)
    if departure_reference is not None:
        from .departure_review import apply_to_queue
        apply_to_queue(queue,timetable,departure_reference)
    if minute_reference is not None:
        from .minute_queue import apply_reviews as apply_minutes
        apply_minutes(queue,timetable,station_reference,loop_reference,departure_reference,minute_reference)
    if platform_evidence is not None:
        from .line15_queue import apply_reviews as apply_platform
        apply_platform(queue,minute_reference,platform_evidence)
        from .boundary_audit import apply_reviews as apply_boundaries
        apply_boundaries(queue)
    return queue


def _apply_line9_review(queue,timetable,reference):
    from .line9_weekend import CHECKS,reference_view
    reference_view(timetable,reference)
    checks={s["sourceKey"]:s for s in _load_jsonl(CHECKS/"station_checks.jsonl")}
    sources={r["key"]:r for r in _load_jsonl(CHECKS/"receipts.jsonl")}
    active={s["sourceKey"]:s for dr in reference["directions"]for s in dr["stations"]}
    if len(active)!=24 or active.keys()!=checks.keys():
        raise ValueError("9号线逐站记录不齐")
    for item in queue:
        if item["lineId"]!="L9" or item["dateGroup"]!="双休日" or item["issueType"]!="poster_sequence_difference":
            continue
        key=item["sourceCandidates"][0]["key"]
        review=checks[key]
        new=active.pop(key)
        if (review["manualSha256"]!=new["minutesSha256"] or review["imageSha256"]!=new["imageSha256"]
                or review["differentMinutes"]!=len(item["eventIds"]) or item["station"]!=new["station"]
                or item["direction"]!=review["direction"]):
            raise ValueError(f"9号线复核与已安装站图不符 {key}")
        item["sourceCandidates"]=[sources[k] for k in (
            key,review["detailKey"],"getTimeinfos.json","github/october/"+Path(key).name,
            "github/c043ddcd-line9.json5","github/4a2dcec6-line9.json5")]
        item["reviewStatus"]="verified_weekend_station_minutes"
        item["conclusion"]="use_published_departures_in_weekend_trial_only"
        item["currentCandidate"].update(warningAtBoarding=False,retimed=False,minuteReference=True,
            referenceNode=new["node"],activeCount=len(new["minutes"]),confirmedDifferences=review["differentMinutes"])
        item["eventIdBasis"]="historical_first_event_id_before_station_reference"
        item["manualReview"].update(checkedOn=review["collectedAt"][:10],serviceMonthProven=False,
            completeImageRead=True,firstLastMatch=True,terminalArrivalConfirmed=False,
            note="原图发车分钟已与本月官网及开源修订逐项核对。保留冻结事件编号用于追溯。")
    if active:
        raise ValueError("9号线有记录未关联原始差异")


def _current_checks(queue, timetable):
    receipts = {s["key"]: s for s in _load_jsonl(P0 / "receipts.jsonl")}
    images = {x["sha256"]: x for x in receipts.values() if x["key"].startswith("images/")}
    prior = {(s["direction"], s["dateGroup"], *s["stations"]): s["candidates"]
             for s in _load_jsonl(P0 / "prior_images.jsonl")}
    transfers = {(s["fromNode"], s["toNode"]): s for s in _load_jsonl(P0 / "transfers.jsonl")}
    details = timetable["withheldDetails"]
    check_date = "2026-12-27"

    def source(key):
        return {**receipts[key], "licenseStatus": "publicly_viewable_reuse_permission_pending_review",
                "evidenceLevel": "operator_publication"}

    held = [r for r in details if r["lineId"] in {"L1-BT","L8"}]
    original = [r for r in queue if r["lineId"] in {"L1-BT","L8"}]
    for item, detail in zip(original, held, strict=True):
        if detail["lineId"] != item["lineId"]:
            raise ValueError("暂扣队列与事件不对应")
        item["manualReview"]["checkedOn"] = check_date
        if detail["lineId"] == "L1-BT":
            key = {("复兴门", "工作日"): "2095", ("复兴门", "双休日"): "2096",
                   ("四惠东", "工作日"): "2129", ("四惠", "工作日"): "2217"}[item["station"], item["dateGroup"]]
            item["eventIds"] = detail["heldEventIds"]
            item["currentCandidate"].update({k: detail[k] for k in
                ("heldOrdinal", "heldFirstMinute", "heldLastMinute", "missingTerminal", "recoveredCompleteRuns")})
            item["reviewStatus"] = "withheld_missing_terminal_event"
            item["conclusion"] = "complete_ranks_recovered_missing_terminal_not_padded"
            item["manualReview"].update(lastObservedStation="古城", boardingConfirmed=False,
                                        sameServiceMonthProven=False, sameMonthSourceScope="station_notice_only",
                                        trace="p0_2026-12-27/short_turn_events.jsonl",
                                        physicalTripConfirmed=False, derivedTerminalMissing=True)
            item["sourceCandidates"].extend([source("getTimeinfos"), source("images/" + key + ".jpg"),
                source("images/2102.jpg" if item["dateGroup"] == "工作日" else "images/2104.jpg")])
        else:
            key = (item["direction"], item["dateGroup"], item["station"], item["toStation"])
            minutes = {("北行", "工作日", "海户屯", "木樨园"): {585},
                       ("南行", "双休日", "金鱼胡同", "王府井"): {*range(437, 830, 28), 1212},
                       ("南行", "工作日", "木樨园", "海户屯"): {1401}}
            minute = detail["fromMinute"]
            if minute not in minutes.get(key, set()) or minute != detail["toMinute"]:
                raise ValueError(f"相邻站时刻超出原图复核范围 {key} {minute}")
            item["sourceCandidates"] = [source(images[s["sourceImageSha256"]]["key"]) for s in prior[key]]
            item["reviewStatus"] = "withheld_confirmed_minute_no_seconds"
            item["conclusion"] = "same_minute_confirmed_by_both_official_images"
            item["manualReview"] = dict(checkedOn=check_date, clock=f"{minute//60:02}:{minute%60:02}",
                sameMinuteVisible=True, secondsEvidence=False, physicalTripConfirmed=False,
                sameServiceMonthProven=False, previousArchiveImageSha256Match=True)
    for item in (r for r in queue if r["issueType"]=="transfer_direction_and_type"):
        current = item["currentCandidate"]
        observation = transfers[current["fromNode"], current["toNode"]]
        gap, = observation["observedGapsSec"]
        current.update(plannerGapSec=gap, timingSeconds=None)
        item["sourceCandidates"] = [s for s in item["sourceCandidates"] if not s.get("key")]
        item["sourceCandidates"].append(source(observation["observations"][0]))
        item["manualReview"].update(checkedOn=check_date, sameMonthPlanner=True, measuredWalkingTime=False)
    for detail in (r for r in details if r["lineId"] not in {"L1-BT","L8"}):
        if detail["reason"] != "official_chart_conflict":
            raise ValueError(f"未分类的暂扣事件 {detail['reason']}")
        queue.append(dict(queueId=f"p0-l22-{len(queue)+1:03d}", lineId=detail["lineId"],
            direction=detail["direction"], dateGroup=detail["dateGroup"], station=detail["fromStation"],
            toStation=detail["toStation"], eventIds=detail["heldEventIds"], issueType=detail["reason"],
            currentCandidate=dict(firstMinute=detail["firstMinute"], conflicts=detail["conflicts"]),
            sourceCandidates=[source(x["sourceKey"]) for x in detail["conflicts"]],
            reviewStatus="withheld_official_image_disagreement",
            conclusion="quarantined_entire_chain_without_retiming", manualReview=dict(checkedOn=check_date,
                physicalTripConfirmed=False, secondsEvidence=False)))
    for link in timetable.get("withheldThroughServices", []):
        for conflict in link["conflicts"]:
            queue.append(dict(queueId=f"p0-through-{conflict['eventId']}", lineId="L9→FS", direction="南行→出城",
                dateGroup=link["dateGroup"], station=conflict["station"],toStation="阎村东",
                issueType="through_station_minute_conflict", eventIds=[link["firstEventId"],conflict["eventId"],link["nextEventId"]],
                currentCandidate=dict(**conflict,seamMinute=link["seamMinute"]),sourceCandidates=[
                    source(conflict["sourceKey"]),source("images/415.jpg"),source("images/1017.jpg")],
                reviewStatus="withheld_through_link",conclusion="do_not_link_at_guogongzhuang_or_edit_station_time",
                manualReview=dict(checkedOn=check_date,physicalTripConfirmed=False,secondsEvidence=False)))
    for dispute in timetable.get("boardingDisputes", []):
        if dispute["node"] != "YF:code:9237" or dispute["firstEventId"] != 383976:
            raise ValueError("未登记的上车争议，请补齐车站和方向证据")
        queue.append(dict(queueId=f"p0-boarding-{dispute['firstEventId']}", lineId="YF",
            direction=dispute["direction"], dateGroup=dispute["dateGroup"], station="阎村东", toStation="燕山",
            eventIds=[dispute["firstEventId"]], issueType="official_boarding_dispute",
            currentCandidate={k: dispute[k] for k in ("node", "publishedLast", "chartLast", "message")},
            sourceCandidates=[source(k) for k in dispute["sourceKeys"]], reviewStatus="warning_candidate_only",
            conclusion="warn_on_boarding_compare_alternative_without_retiming",
            manualReview=dict(checkedOn=check_date, nextStop="紫草坞", nextStopLast=1352,
                              physicalTripConfirmed=False, secondsEvidence=False, boardingConfirmed=False)))
    exceptions = defaultdict(list)
    for r in _load_jsonl(P0 / "boundary_exceptions.jsonl"):
        exceptions[r["lineId"], r["station"], r["direction"]].append(r)
    for i, ((line, station, direction), records) in enumerate(sorted(exceptions.items()), 1):
        missing = all(r["status"] == "no_public_boundary" for r in records)
        keys = {r.get("sourceKey", "getTimeinfos") for r in records}
        if line == "DAE" and station == "大兴机场":
            keys.update(["images/m26-6.jpg", "images/m26-7.jpg", "moa/bounds-26"])
        if missing:
            keys.add("lineStations")
        queue.append(dict(queueId=f"p0-boundary-{i:03d}", lineId=line, direction=direction,
            dateGroup=",".join(str(r["day"]) for r in records), station=station,
            toStation=records[0].get("fullTo") or station, eventIds=[],
            issueType="missing_public_boundary" if missing else "station_boundary_discrepancy",
            currentCandidate={"comparisons":records}, sourceCandidates=[source(k) for k in sorted(keys)],
            reviewStatus="source_missing" if missing else "withheld_boundary_difference",
            conclusion="no_matching_public_first_last" if missing else "keep_reference_separate_from_trip_events"))

    gaps={r["sourceKey"]:r["firstEventIds"] for r in timetable.get("boardingGaps",[])}
    peer={r["lineId"]:r for r in _load_jsonl(P0/"peer_versions.jsonl")}
    photos={p["key"]:p for p in _load_jsonl(P0/"poster_inventory.jsonl")}
    for key,photo in photos.items():
        if photo["status"] not in {"operator_conflict","review_required"}:
            continue
        dwell = photo["status"]=="review_required"
        attached = [photos[k] for k in [key,*photo.get("linkedPanels",[])]]
        sources=[{k:r[k] for k in ("url","key","sha256","collectedAt","licenseStatus")} for r in attached]
        if photo.get("peerStatus"):
            sources.append(peer[photo["lineId"]])
        candidate = {k:photo[k] for k in ("observedCount","referenceCount","observedSha256","referenceSha256",
                     "sampleReferenceMinute","sampleImageMinute","peerStatus") if k in photo}
        candidate.update(retimed=False, warningAtBoarding=key in gaps)
        queue.append(dict(queueId="p0-poster-"+Path(key).stem, lineId=photo["lineId"],direction=photo["direction"],
            dateGroup=photo["dateGroup"],station=photo["station"],toStation=photo["station"],
            issueType="dwell_supplement_scope" if dwell else "poster_sequence_difference",
            eventIds=gaps.get(key,[]), eventIdBasis="first_event_of_affected_run",
            currentCandidate=candidate,sourceCandidates=sources,
            reviewStatus="warning_candidate_only" if key in gaps else "withheld_clock_update",
            conclusion="review_supplemental_stop_scope" if dwell else "no_same_month_second_level_arrival_evidence",
            manualReview=dict(checkedOn=check_date, note=photo["note"],secondsEvidence=False,
                              physicalTripConfirmed=False)))

def markdown(queue):
    lines=["# P0 全网时刻与换乘复核队列","",f"共 {len(queue)} 个复核项。日期编号 1、5、6、7 对应周一至周四、周五、周六、周日。",
        "保留原始事件与来源指纹。站点边界汇总没有单一车次 ID，具体差值见同名 JSONL。规划累计秒差不作为步行秒数。",
        "8 号线 18 组原图均可见同一分钟。服务分钟 1401 对应 23:21。1 号线 38 条完整链恢复，缺派生终点的 4 条仍暂扣。",
        "22 号线 2 条工作日东行链与逐站图冲突，整链暂扣。首末车不同口径或资料缺失另列复核。",
        "燕房线阎村东双休日站图 22:19 与汇总 22:30 不一致。仅在该站上车时提示风险，见[排除争议班次后的末班复算](last_train_reachability_matrix.md)。",
        "房山线与 9 号线工作日跨线标识共 414 个。15 对候选可接续，另 3 对各有一站相差 1 分钟，保留分段记录、暂扣直通。","",
        "站图项按图片计数，可与同站的首末班、直通或暂扣项重叠。事件列给出受影响候选链的首事件编号。原始证据见[逐图指纹](p0_2026-12-27/poster_inventory.jsonl)。","",
        "| ID | 线路 | 方向 | 日期组 | 车站 | 问题 | 事件 | 状态 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    reviewed=sum(r["reviewStatus"]=="verified_weekend_station_minutes"for r in queue)
    if reviewed:
        lines[2:2]=[f"9 号线双休日已复核 {reviewed} 个站位，按独立的站图发车分钟试算。事件列保留历史编号，工作日跨线暂扣项不变。[逐站结果](line9_weekends_2026-12-27/README.md)",""]
    if any(r["issueType"]=="loop_seam_inference" for r in queue):
        lines[2:2]=["10 号线 7 张差异图已复核。十里河双休日内环按 06:11 试算，两张跨行图沿用原值，另五个额外印次暂扣。"
            "三处终点色标保留上车提示。按四个方向与日期组合汇总 911 条推定接续，逐条结果见[专项台账](line10_2026-12-29/README.md)。",""]
    if any(r["reviewStatus"]=="adopted_station_minutes" for r in queue):
        lines[2:2]=["13 号线和首都机场线 411 处差异已核对。西直门东行采用 269 个非边界发车分钟，6 个边界仍预警。机场线进城采用 136 个发车分钟，出城终点不变。龙泽西行 05:58 始发色标另列两项。[按站位查看复核依据](line13_airport_2026-12-29/README.md)",""]
    if any(r["reviewStatus"]=="station_trial_only" for r in queue):
        lines[2:2]=["13 号线及首都机场线另核对 78 张站图。6 张图的 411 处差异已完成独立对照试算，App 保留原上车提示。[试算与限制](station_trials_2026-12-29/README.md)",""]
    if any(r["reviewStatus"]=="reviewed_departure_minutes" for r in queue):
        lines=[x.replace("工作日跨线暂扣项不变。","工作日跨线另按站图核验。") for x in lines
               if not x.startswith("房山线与 9 号线工作日跨线标识")]
        lines[2:2]=[
            "2026 年 12 月 31 日复核。原 33 处预警有 27 处得到发车分钟依据，另联动修正天宫院 1 处。13 号线西直门 6 个边界保留预警。",
            "核对 414 个跨线色标后，房山线与 9 号线工作日恢复 3 组贯通试算，双向共 18 组。2 号线 645 条接续保留推定，46 班独立起始未强行接续。",
            "4 号线工作日安河桥北 20:13 仅试算至公益西桥。全网另有 244 个候选上车分钟待核对，开启避开争议可跳过相应站位。",
            "阎村东和荣昌东街共 4 个方向仍缺实测步行时间。另有 5 条开源站外连接单列。跨年夜加车公告不套用到常规日期组。",
            "[查看逐站核验、换乘对照及验收限制](minute_review_2026-12-31/README.md)",""]
    if any(q["reviewStatus"]=="warn_earlier_first_summary" for q in queue):
        lines[2:2]=["[15 号线与四条换乘方向专项](line15_2026-12-31/README.md)复查 96 条候选链的 192 个上车位置。80 处无相容旧图印次，112 处仅有时间相近的印次。均保留预警，未改时。", "望京西西行两种日期组的首班另有 05:06 与 05:07 的冲突。四条换乘实测用时继续留空，荣昌东街仅提供地铁转 T1 的可选估值对照。",""]
    if any("boundaryReview" in q for q in queue):
        lines[2:2] = [
            "[2027 年 1 月 2 日专项](boundaries_2027-01-02/README.md)按服务日对照 142 项首末班边界。65 项站图与汇总相符但缺可接续证据，37 项站图与汇总有差异，40 项只有汇总。",
            "24 组交路继续暂扣。46 个缺图方向日期组中，西郊线 20 组有官方首末班，亦庄 T1 线 26 组尚无对应官方站表。22 号线另有 38 张节日图单列。",
            "JSONL 中的 boundaryReview.ids 对应专项明细，每个位置仅计一次。", ""]
    for item in queue:
        ids = item.get("eventIds", [])
        events = (f"{ids[0]} … {ids[-1]}（{len(ids)} 项）" if len(ids) > 2
                  else ", ".join(str(x) for x in ids) or "—")
        lines.append(f"| {item['queueId']} | {item['lineId']} | {item['direction']} | {item['dateGroup']} | {item['station']} → {item['toStation']} | {item['issueType']} | {events} | {item['reviewStatus']} |")
    lines += ["","## 复核规则","","- 先核对原始官方图片和图片 SHA-256。",
        "- 改写已有分钟必须同时取得相同服务月份、可追溯来源及秒级到发语义。分钟相同不自动加一。",
        "- 短交路不能补成全程车，必须确认可登乘范围和终点。",
        "- 换乘方向和站内/站外属性可先按官方拓扑确认，步行秒数仍需同月或实测来源。",
        "- 图示与较新参考表一致时仅对受影响的上车事件提示风险。任何站图差异均不自动写入发车分钟。",
        "- 未完成复核的记录不设置 routingEligible=true。","",f"历史指纹对照见 [MuNingWang 的十月归档]({REPO_URL}/tree/{COMMIT})。"]
    return "\n".join(lines)+"\n"

def main(argv=None):
    root=Path(__file__).resolve().parents[2];parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timetable",type=Path,default=root/"apps/mobile/assets/network_timetable.json")
    parser.add_argument("--departures",type=Path);parser.add_argument("--first-last",type=Path)
    parser.add_argument("--jsonl",type=Path,required=True);parser.add_argument("--markdown",type=Path,required=True)
    args=parser.parse_args(argv)
    ref=args.timetable.with_name("line9_weekend_reference.json")
    loop=args.timetable.with_name("line10_loop_reference.json")
    departures=args.timetable.with_name("line13_airport_reference.json")
    minutes=args.timetable.with_name("network_minute_reference.json")
    platform=args.timetable.with_name("platform_evidence.json")
    queue=build_queue(json.loads(args.timetable.read_text(encoding="utf8")),
        _load_jsonl(args.departures),_load_jsonl(args.first_last),
        station_reference=json.loads(ref.read_bytes()) if ref.is_file() else None,
        loop_reference=json.loads(loop.read_bytes()) if loop.is_file() else None,
        departure_reference=json.loads(departures.read_bytes()) if departures.is_file() else None,
        minute_reference=json.loads(minutes.read_bytes()) if minutes.is_file() else None,
        platform_evidence=json.loads(platform.read_bytes()) if platform.is_file() else None)
    args.jsonl.write_text("".join(json.dumps(x,ensure_ascii=False)+chr(10) for x in queue),encoding="utf8",newline=chr(10))
    args.markdown.write_text(markdown(queue),encoding="utf8",newline=chr(10));print(len(queue));return 0
if __name__=="__main__":raise SystemExit(main())

