"""Build the P0 review queue for withheld timetable and transfer evidence."""
from __future__ import annotations
import argparse,json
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
        "sourceId": "mtr_line1_timetable_current",
        "publisher": "北京京港地铁有限公司",
        "url": "https://www.mtr.bj.cn/service/line/timetable/line-1.html",
        "publishedAt": None,
        "evidence": "现行1号线站序与四惠、四惠东边界关系",
        "sourceMonthMatch": False,
    },
]
CONFIRMED_L8_MINUTES={437,465,493,521,549,577,605,633,661,689,717,745,773,801,829,585}
ARCHIVE_CONFLICTS={("L8","工作日","木樨园","海户屯",1401),
                   ("L8","双休日","金鱼胡同","王府井",1212)}

# These four transfer edges are usable for topology, but their walk duration is
# still missing. Keep the evidence in the same review queue as timetable issues
# so a future measured or same-month source can close the record without
# changing the routing graph silently.
TRANSFER_REVIEW_ITEMS = [
    {
        "queueId": "p0-transfer-023",
        "lineId": "FS↔YF",
        "direction": "房山线→燕房线",
        "dateGroup": "全日期组",
        "station": "阎村东",
        "toStation": "阎村东",
        "issueType": "transfer_direction_and_type",
        "eventIds": [],
        "currentCandidate": {
            "fromNode": "FS:code:9543",
            "toNode": "YF:code:9237",
            "transferType": "in_station",
            "availableForTopologyQuery": True,
            "timingSeconds": None,
        },
        "sourceCandidates": [
            {
                "sourceId": "beijing_transport_2017_line_openings",
                "publisher": "北京市交通委员会",
                "url": "https://jtw.beijing.gov.cn/xxgk/xwfbh/201912/t20191209_1007565.html",
                "publishedAt": "2017-12-29",
                "evidence": "阎村东同台换乘，跨过站台约10米",
                "sourceMonthMatch": False,
            },
            {
                "sourceId": "beijing_traffic_yanfang_cross_platform_design",
                "publisher": "北京市公安局交通管理局（转载北京日报）",
                "url": "https://jtgl.beijing.gov.cn/jgj/jgxx/94246/mtlj/463145/index.html",
                "publishedAt": "2016-07-12",
                "evidence": "房山线与燕房线同台换乘设计",
                "sourceMonthMatch": False,
            },
        ],
        "reviewStatus": "verified_topology_withheld_time",
        "conclusion": "official_direction_and_in_station_confirmed_walk_seconds_missing",
        "manualReview": {"checkedOn": "2026-12-19", "sameMonthSource": False,
                          "directionConfirmed": True, "transferTypeConfirmed": True,
                          "secondsEvidence": False},
        "allowedActions": ["verified_topology", "withheld_time", "source_missing"],
        "doNotDo": ["do_not_invent_walk_seconds", "do_not_promote_without_same_month_evidence"],
    },
    {
        "queueId": "p0-transfer-024",
        "lineId": "YF↔FS",
        "direction": "燕房线→房山线",
        "dateGroup": "全日期组",
        "station": "阎村东",
        "toStation": "阎村东",
        "issueType": "transfer_direction_and_type",
        "eventIds": [],
        "currentCandidate": {
            "fromNode": "YF:code:9237",
            "toNode": "FS:code:9543",
            "transferType": "in_station",
            "availableForTopologyQuery": True,
            "timingSeconds": None,
        },
        "sourceCandidates": [
            {
                "sourceId": "beijing_transport_2017_line_openings",
                "publisher": "北京市交通委员会",
                "url": "https://jtw.beijing.gov.cn/xxgk/xwfbh/201912/t20191209_1007565.html",
                "publishedAt": "2017-12-29",
                "evidence": "阎村东同台换乘，跨过站台约10米",
                "sourceMonthMatch": False,
            },
            {
                "sourceId": "beijing_traffic_yanfang_cross_platform_design",
                "publisher": "北京市公安局交通管理局（转载北京日报）",
                "url": "https://jtgl.beijing.gov.cn/jgj/jgxx/94246/mtlj/463145/index.html",
                "publishedAt": "2016-07-12",
                "evidence": "房山线与燕房线同台换乘设计",
                "sourceMonthMatch": False,
            },
        ],
        "reviewStatus": "verified_topology_withheld_time",
        "conclusion": "official_direction_and_in_station_confirmed_walk_seconds_missing",
        "manualReview": {"checkedOn": "2026-12-19", "sameMonthSource": False,
                          "directionConfirmed": True, "transferTypeConfirmed": True,
                          "secondsEvidence": False},
        "allowedActions": ["verified_topology", "withheld_time", "source_missing"],
        "doNotDo": ["do_not_invent_walk_seconds", "do_not_promote_without_same_month_evidence"],
    },
    {
        "queueId": "p0-transfer-025",
        "lineId": "YZ↔YZ-T1",
        "direction": "亦庄线→亦庄T1线",
        "dateGroup": "全日期组",
        "station": "荣昌东街",
        "toStation": "荣昌东街",
        "issueType": "transfer_direction_and_type",
        "eventIds": [],
        "currentCandidate": {
            "fromNode": "YZ:code:9637",
            "toNode": "YZ-T1:code:7929",
            "transferType": "out_of_station",
            "availableForTopologyQuery": True,
            "timingSeconds": None,
        },
        "sourceCandidates": [
            {
                "sourceId": "beijing_transport_yizhuang_t1_transfer",
                "publisher": "北京市交通委员会",
                "url": "https://jtw.beijing.gov.cn/xxgk/dtxx/202005/t20200508_1892343.html",
                "publishedAt": "2020-05-07",
                "evidence": "荣昌东街站可换乘地铁亦庄线",
                "sourceMonthMatch": False,
            },
            {
                "sourceId": "beijing_major_projects_yizhuang_t1_opening",
                "publisher": "北京市重大项目建设指挥部办公室",
                "url": "https://zdb.beijing.gov.cn/zdxmjs/gdjtjs/202503/t20250328_4048602.html",
                "publishedAt": "2020-12-31",
                "evidence": "T1为地面站台，荣昌东街站可与地铁亦庄线换乘",
                "sourceMonthMatch": False,
            },
            {
                "sourceId": "beijing_transport_yizhuang_access_20261012",
                "publisher": "北京市交通委员会",
                "url": "https://jtw.beijing.gov.cn/xxgk/dtxx/202610/t20261012_4898280.html",
                "publishedAt": "2026-10-12",
                "evidence": "紧邻亦庄线荣昌东街站的地面接驳与过街设施",
                "sourceMonthMatch": False,
            },
        ],
        "reviewStatus": "verified_topology_withheld_time",
        "conclusion": "official_direction_and_out_of_station_confirmed_walk_seconds_missing",
        "manualReview": {"checkedOn": "2026-12-19", "sameMonthSource": False,
                          "directionConfirmed": True, "transferTypeConfirmed": True,
                          "secondsEvidence": False},
        "allowedActions": ["verified_topology", "withheld_time", "source_missing"],
        "doNotDo": ["do_not_invent_walk_seconds", "do_not_promote_without_same_month_evidence"],
    },
    {
        "queueId": "p0-transfer-026",
        "lineId": "YZ-T1↔YZ",
        "direction": "亦庄T1线→亦庄线",
        "dateGroup": "全日期组",
        "station": "荣昌东街",
        "toStation": "荣昌东街",
        "issueType": "transfer_direction_and_type",
        "eventIds": [],
        "currentCandidate": {
            "fromNode": "YZ-T1:code:7929",
            "toNode": "YZ:code:9637",
            "transferType": "out_of_station",
            "availableForTopologyQuery": True,
            "timingSeconds": None,
        },
        "sourceCandidates": [
            {
                "sourceId": "beijing_transport_yizhuang_t1_transfer",
                "publisher": "北京市交通委员会",
                "url": "https://jtw.beijing.gov.cn/xxgk/dtxx/202005/t20200508_1892343.html",
                "publishedAt": "2020-05-07",
                "evidence": "荣昌东街站可换乘地铁亦庄线",
                "sourceMonthMatch": False,
            },
            {
                "sourceId": "beijing_major_projects_yizhuang_t1_opening",
                "publisher": "北京市重大项目建设指挥部办公室",
                "url": "https://zdb.beijing.gov.cn/zdxmjs/gdjtjs/202503/t20250328_4048602.html",
                "publishedAt": "2020-12-31",
                "evidence": "T1为地面站台，荣昌东街站可与地铁亦庄线换乘",
                "sourceMonthMatch": False,
            },
            {
                "sourceId": "beijing_transport_yizhuang_access_20261012",
                "publisher": "北京市交通委员会",
                "url": "https://jtw.beijing.gov.cn/xxgk/dtxx/202610/t20261012_4898280.html",
                "publishedAt": "2026-10-12",
                "evidence": "紧邻亦庄线荣昌东街站的地面接驳与过街设施",
                "sourceMonthMatch": False,
            },
        ],
        "reviewStatus": "verified_topology_withheld_time",
        "conclusion": "official_direction_and_out_of_station_confirmed_walk_seconds_missing",
        "manualReview": {"checkedOn": "2026-12-19", "sameMonthSource": False,
                          "directionConfirmed": True, "transferTypeConfirmed": True,
                          "secondsEvidence": False},
        "allowedActions": ["verified_topology", "withheld_time", "source_missing"],
        "doNotDo": ["do_not_invent_walk_seconds", "do_not_promote_without_same_month_evidence"],
    },
]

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

def build_queue(timetable,departures=(),first_last=()):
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
            review_status="withheld_official_boundary_unresolved_route"
            conclusion="official_boundary_found_short_route_identity_unresolved"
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
                            {"checkedOn":"2026-12-19","sameMonthSource":False,
                             "boundaryEvidence":True,"routeIdentityConfirmed":False}
                            if review_status=="withheld_official_boundary_unresolved_route" else None),
            "allowedActions":["verified","withheld","source_missing"],
            "doNotDo":["do_not_add_one_minute_automatically","do_not_use_planner_duration_as_arrival",
                       "do_not_extend_a_short_route_to_full_route"]}
        if not evidence:item["sourceCandidates"].append({"status":"source_candidate_not_downloaded","repository":REPO_URL,
            "commit":COMMIT,"licenseStatus":"unknown_pending_review"})
        queue.append(item)
    queue.extend(TRANSFER_REVIEW_ITEMS)
    return queue

def markdown(queue):
    lines=["# P0 全网时刻与换乘复核队列","","本队列列出 8 号线相同分钟、1 号线八通线短交路，以及四条换乘方向和站内/站外属性记录。",
        "候选来源来自固定提交和官方页面。未取得同月秒级到发或步行测量前，不覆盖产品数值。","",
        "| ID | 线路 | 方向 | 日期组 | 车站 | 问题 | 事件 | 状态 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for item in queue:
        events=", ".join(str(x) for x in item.get("eventIds", [])) or "无"
        lines.append(f"| {item['queueId']} | {item['lineId']} | {item['direction']} | {item['dateGroup']} | {item['station']} → {item['toStation']} | {item['issueType']} | {events} | {item['reviewStatus']} |")
    lines += ["","## 复核规则","","- 先核对原始官方图片和图片 SHA-256。",
        "- 相邻站相同分钟只有在原图或秒级来源明确时才改写。",
        "- 短交路不能补成全程车，必须确认可登乘范围和终点。",
        "- 换乘方向和站内/站外属性可先按官方拓扑确认，步行秒数仍需同月或实测来源。",
        "- 结论只能写 verified、withheld 或 source_missing。",
        "- 未完成复核的记录不设置 routingEligible=true。","",f"候选仓库：{REPO_URL}，提交：{COMMIT}。"]
    return "\n".join(lines)+"\n"

def main(argv=None):
    root=Path(__file__).resolve().parents[2];parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timetable",type=Path,default=root/"apps/mobile/assets/network_timetable.json")
    parser.add_argument("--departures",type=Path);parser.add_argument("--first-last",type=Path)
    parser.add_argument("--jsonl",type=Path,required=True);parser.add_argument("--markdown",type=Path,required=True)
    args=parser.parse_args(argv);queue=build_queue(json.loads(args.timetable.read_text(encoding="utf8")),
        _load_jsonl(args.departures),_load_jsonl(args.first_last))
    args.jsonl.write_text("".join(json.dumps(x,ensure_ascii=False)+chr(10) for x in queue),encoding="utf8",newline=chr(10))
    args.markdown.write_text(markdown(queue),encoding="utf8",newline=chr(10));print(len(queue));return 0
if __name__=="__main__":raise SystemExit(main())

