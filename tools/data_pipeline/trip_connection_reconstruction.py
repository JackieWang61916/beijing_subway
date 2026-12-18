"""V9: audit ordered timetable chains for Shahe to Jiulongshan, entirely offline."""

from __future__ import annotations

import argparse
import json
import sqlite3
import statistics
import tempfile
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .connection_case import evaluate_case, select_corridors
from .fastest_route_quality import _percentile, _sha256
from .service_day import load_service_day
from .trip_chains import Chain, reconstruct_chains
from .trip_connection_audit import BASELINE, BASELINE_VERSION, INDEX_SCHEMA, V6_INDEX


CONTRACT = Path("contracts/golden_tests/shahe_jiulongshan_v9.json")
OPERATOR_CHECKS = Path("data/sources/shahe_jiulongshan_operator_2026-12-12.json")
VIRTUAL_RUNS = Path("data/sources/shahe_jiulongshan_virtual_runs_2026-12-12.json")
STATION_CHARTS = Path("data/sources/shahe_jiulongshan_mtr_2026-12-12.json")
V8 = Path("data/staging/fastest_route/2026-12-11-v8")
DEFAULT_OUTPUT = Path("data/staging/fastest_route/2026-12-12-v9")
DATABASE = "trip_connection_candidates.sqlite"

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE chains (
    chain_key TEXT PRIMARY KEY, line_id TEXT NOT NULL, direction TEXT NOT NULL,
    date_group TEXT NOT NULL, route_signature TEXT NOT NULL, ordinal INTEGER NOT NULL,
    event_count INTEGER NOT NULL CHECK (event_count >= 2),
    physical_trip_identity TEXT NOT NULL DEFAULT 'not_proven' CHECK (physical_trip_identity='not_proven'),
    routing_eligible INTEGER NOT NULL DEFAULT 0 CHECK (routing_eligible=0),
    UNIQUE (line_id, direction, date_group, route_signature, ordinal)
);
CREATE TABLE events (
    event_id INTEGER PRIMARY KEY, chain_key TEXT NOT NULL REFERENCES chains,
    position INTEGER NOT NULL, station TEXT NOT NULL, service_minute INTEGER NOT NULL,
    day_offset INTEGER GENERATED ALWAYS AS (service_minute / 1440) STORED,
    time_kind TEXT NOT NULL, derivation TEXT NOT NULL,
    UNIQUE (chain_key, position), UNIQUE (chain_key, position, event_id),
    CHECK (service_minute BETWEEN 0 AND 2879)
);
CREATE TABLE connections (
    chain_key TEXT NOT NULL, position INTEGER NOT NULL,
    next_position INTEGER GENERATED ALWAYS AS (position + 1) STORED,
    origin_event_id INTEGER NOT NULL UNIQUE, destination_event_id INTEGER NOT NULL UNIQUE,
    departure_delta_sec INTEGER NOT NULL CHECK (departure_delta_sec > 0),
    arrival_minute INTEGER CHECK (arrival_minute IS NULL),
    planner_delta_sec INTEGER, observation_id TEXT,
    residual_sec INTEGER GENERATED ALWAYS AS (departure_delta_sec - planner_delta_sec) STORED,
    alternative_if_order_relaxed INTEGER NOT NULL CHECK (alternative_if_order_relaxed IN (0, 1)),
    routing_eligible INTEGER NOT NULL DEFAULT 0 CHECK (routing_eligible = 0),
    PRIMARY KEY (chain_key, position),
    FOREIGN KEY (chain_key, position, origin_event_id) REFERENCES events(chain_key, position, event_id),
    FOREIGN KEY (chain_key, next_position, destination_event_id) REFERENCES events(chain_key, position, event_id)
);
CREATE INDEX events_station ON events(station, service_minute);
CREATE VIEW connection_details AS
    SELECT c.line_id, c.direction, c.date_group, c.route_signature, c.ordinal,
           k.chain_key, k.position, a.station AS from_station, b.station AS to_station,
           k.origin_event_id, k.destination_event_id, a.service_minute AS from_minute,
           b.service_minute AS to_minute, a.time_kind AS from_kind, b.time_kind AS to_kind,
           k.departure_delta_sec, k.planner_delta_sec, k.residual_sec, k.observation_id,
           k.alternative_if_order_relaxed, c.physical_trip_identity, k.routing_eligible
    FROM connections k JOIN chains c USING (chain_key)
    JOIN events a ON a.event_id=k.origin_event_id JOIN events b ON b.event_id=k.destination_event_id;
"""


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
                    encoding="utf-8", newline="\n")


def _read_inputs(root):
    contract = json.loads((root / CONTRACT).read_bytes())
    required = (
        BASELINE / "baseline-manifest.json", V6_INDEX.parent / "quality_summary.json",
        V8 / "quality_summary.json", V8 / "trip_connection_audit.json", OPERATOR_CHECKS, VIRTUAL_RUNS,
        STATION_CHARTS,
    )
    hashes = {CONTRACT.as_posix(): _sha256(root / CONTRACT)}
    for path in required:
        digest = _sha256(root / path)
        if digest != contract["inputSha256"].get(path.as_posix()):
            raise ValueError(f"V9 输入 SHA-256 不一致: {path}")
        hashes[path.as_posix()] = digest
    baseline, v6, v8, audit, official, virtual, charts = (json.loads((root / path).read_bytes()) for path in required)
    if any(record["baselineVersion"] != BASELINE_VERSION for record in (baseline, v6, v8)):
        raise ValueError("输入基线版本不一致")
    if audit["summary"] != v8 or v8["productionPromotionAllowed"] is not False:
        raise ValueError("V8 摘要或候选状态不一致")
    if v6["inputHashes"]["baselineManifest"] != hashes[required[0].as_posix()]:
        raise ValueError("V6 引用的冻结基线不一致")
    artifacts = {row["path"]: row["sha256"] for row in baseline["artifacts"]}
    database = BASELINE / "data/normalized/beijing_rail_dataset.sqlite"
    route_graph = BASELINE / "data/normalized/beijing_route_candidate.json"
    for path in (database, route_graph):
        digest = _sha256(root / path)
        if digest != artifacts[path.relative_to(BASELINE).as_posix()]:
            raise ValueError(f"V0 SHA-256 不一致: {path}")
        hashes[path.as_posix()] = digest
    index_hash = _sha256(root / V6_INDEX)
    if index_hash != v6["nextDepartureIndex"]["sha256"] or index_hash != v8["departureIndexSha256"]:
        raise ValueError("V6 索引 SHA-256 不一致")
    hashes[V6_INDEX.as_posix()] = index_hash
    return (contract, hashes, root / database, json.loads((root / route_graph).read_bytes()),
            official, virtual, charts, v6["nextDepartureIndex"], audit["records"])


def write_chain(db: sqlite3.Connection, chain: Chain, observations: dict):
    """Serialize candidate events. Planner deltas are joined only after assignment."""
    events = chain.events
    first = events[0]
    db.execute(
        """INSERT INTO chains
           (chain_key,line_id,direction,date_group,route_signature,ordinal,event_count)
           VALUES (?,?,?,?,?,?,?)""",
        (chain.key, first.line, first.direction, first.date_group,
         _json(sorted(first.routes)), chain.ordinal, len(events)),
    )
    for i, e in enumerate(events):
        if (e.line, e.direction, e.date_group, sorted(e.routes)) != (
            first.line, first.direction, first.date_group, sorted(first.routes)
        ):
            raise ValueError(f"跨线、方向、日期组或交路混用: {chain.key}")
        kind = "passing" if e.station in chain.pass_through else "scheduled_departure"
        db.execute(
            """INSERT INTO events (event_id,chain_key,position,station,service_minute,time_kind,derivation)
               VALUES (?,?,?,?,?,?,?)""",
            (e.event_id, chain.key, i, e.station, e.minute, kind, e.derivation),
        )
        if i == 0:
            continue
        prev = events[i - 1]
        evidence = observations.get((e.line, e.direction, prev.station, e.station), {})
        db.execute(
            """INSERT INTO connections (chain_key,position,origin_event_id,destination_event_id,
               departure_delta_sec,planner_delta_sec,observation_id,alternative_if_order_relaxed)
               VALUES (?,?,?,?,?,?,?,?)""",
            (chain.key, i - 1, prev.event_id, e.event_id, (e.minute - prev.minute) * 60,
             evidence.get("plannerRunSeconds"), evidence.get("observationId"), chain.swappable_links[i - 1]),
        )


def _write_database(path, chains, observations):
    with closing(sqlite3.connect(path)) as db:
        db.executescript(SCHEMA)
        with db:
            for chain in chains:
                write_chain(db, chain, observations)
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or db.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("V9 连接库完整性验证失败")
        connections, origins, destinations, alternatives = db.execute(
            """SELECT count(*),count(DISTINCT origin_event_id),count(DISTINCT destination_event_id),
                      coalesce(sum(alternative_if_order_relaxed),0) FROM connections"""
        ).fetchone()
        event_count = db.execute("SELECT count(*) FROM events").fetchone()[0]
        if event_count != connections + len(chains) or connections != origins or connections != destinations:
            raise ValueError("V9 连接不是一对一连续链")
        residuals = [r[0] for r in db.execute("SELECT residual_sec FROM connections WHERE residual_sec IS NOT NULL")]
        return {
            "candidateChains": len(chains), "candidateEvents": event_count,
            "candidateConnections": connections,
            "duplicateOriginAssignments": connections - origins,
            "duplicateDestinationAssignments": connections - destinations,
            "linksWithAdjacentSwapIfOrderRelaxed": alternatives,
            "plannerDeltaComparison": {
                "count": len(residuals),
                "negativeCount": sum(v < 0 for v in residuals),
                "zeroCount": residuals.count(0),
                "medianSignedSeconds": statistics.median(residuals) if residuals else None,
                "p90AbsoluteSeconds": _percentile([abs(v) for v in residuals], 0.90),
                "unobservedLinks": connections - len(residuals),
            },
        }


def _analyze(database, index, expected, records, contract, graph, official, virtual, charts):
    index_meta = {key: json.loads(value) for key, value in index.execute("SELECT key,value FROM index_metadata")}
    event_count = index.execute("SELECT count(*) FROM departure_events").fetchone()[0]
    if (index_meta["schema"] != INDEX_SCHEMA or expected["schema"] != INDEX_SCHEMA
            or event_count != expected["eventCount"] or index_meta["eventCount"] != event_count):
        raise ValueError("V6 索引类型或发车事件数不匹配")
    observations, diagnostics = {}, {}
    for row in records:
        if row["status"] != "audited_schedule_alignment_only":
            continue
        key = row["lineId"], row["fromStation"], row["toStation"]
        if key in observations:
            raise ValueError(f"V8 区间方向不唯一: {key}")
        observations[key] = row
        diagnostics[row["lineId"], row["timetableDirection"],
                    row["fromTimetableStation"], row["toTimetableStation"]] = row
    codes = dict(database.execute("SELECT operator_map_code,line_id FROM lines"))
    routes = select_corridors(contract, graph, official, codes, observations)
    requested = {(leg["lineId"], leg["direction"]) for route in routes for leg in route["legs"]}
    changes, chains, issues, services = [], [], [], []
    replayed = 0
    for line, raw, source in database.execute(
        "SELECT line_id,payload_json,source_json FROM service_candidates ORDER BY line_id"
    ):
        payload = json.loads(raw)
        events, corrections = load_service_day(index, line, payload)
        replayed += len(events) + sum(c["action"] == "excluded_after_replay" for c in corrections)
        changes.extend(corrections)
        for direction in payload["train_routes"]:
            if (line, direction) not in requested:
                continue
            subset = [e for e in events.values()
                      if e.direction == direction and e.date_group in contract["dateGroups"]]
            sequences, problems = reconstruct_chains(payload, subset)
            chains.extend(sequences)
            issues.extend(problems)
            linked = sum(len(chain.events) for chain in sequences)
            services.append({
                "lineId": line, "direction": direction,
                "source": json.loads(source), "indexEventsInScope": len(subset),
                "candidateChains": len(sequences), "candidateEvents": linked,
                "withheldEvents": len(subset) - linked,
            })
    if replayed != event_count or {(s["lineId"], s["direction"]) for s in services} != requested:
        raise ValueError("索引重放不完整或案例线路缺失")
    corrected = [c for c in changes if c["action"] == "corrected"]
    clock_changes = [c for c in corrected if c["serviceMinute"] != c["v6Minute"]]
    day_audit = {
        "summary": {
            "indexEventCount": event_count, "correctedRows": len(corrected),
            "clockCorrections": len(clock_changes),
            "inheritedClockCorrections": sum(c["derivation"] == "inherited" for c in clock_changes),
            "routeCorrections": sum(c["v6Routes"] != c["routes"] for c in corrected),
            "excludedAfterReplay": sum(c["action"] == "excluded_after_replay" for c in changes),
            "missingInV6": sum(c["action"] == "missing_in_v6" for c in changes),
        },
        "changes": changes,
    }
    line_names = dict(database.execute("SELECT line_id,name FROM lines"))
    case = evaluate_case(contract, routes, official, chains, diagnostics, virtual, line_names, charts)
    return day_audit, case, chains, issues, services, diagnostics


def _report(summary, case, sources):
    day = summary["serviceDay"]
    comparison = summary["plannerDeltaComparison"]
    charts = case["operatorTimetableChecks"]
    order = case["sectionOrderAudit"]
    lines = [
        "# V9 沙河至九龙山列车连接审计",
        "",
        "本轮重建的是时刻表候选链。每个事件最多接入一次、接出一次。"
        "换乘处保留证据缺口，真实列车身份、旅客到达时刻和全程最快用时仍待核验。",
        "",
        f"在 {len(summary['directions'])} 个运行方向的工作日、双休日时刻表中，"
        f"保留 {summary['candidateChains']:,} 条完整候选链、{summary['candidateEvents']:,} 个事件和"
        f" {summary['candidateConnections']:,} 条连接。起点重复分配 {summary['duplicateOriginAssignments']} 次，"
        f"终点重复分配 {summary['duplicateDestinationAssignments']} 次。统计包含案例涉及的完整单向交路。",
        "",
        "## 沙河 → 巩华城",
        "",
        "| 日期组 | 起点发车数 | V8 对齐 | V8 不同终点事件 | V8 共用终点的起点数 | V9 一对一 | V9 不同终点事件 | 放宽顺序后可交换 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, row in case["firstSectionComparison"].items():
        lines.append(
            f"| {name} | {row['v8OriginCount']} | {row['v8AlignedCount']} | {row['v8DistinctDestinations']} | "
            f"{row['v8OriginsSharingDestination']} | {row['v9MatchedCount']} | {row['v9DistinctDestinations']} | "
            f"{row['v9LinksWithAdjacentAlternative']} |"
        )
    lines.extend([
        "",
        "### 逐班复核",
        "",
        "| 日期组 | 站序 | 服务日时刻 | V6 事件 ID | 首段残差（秒） | 开源虚拟车次对照 |",
        "|---|---|---|---|---:|---|",
    ])
    for sample in case["regressions"]:
        ref = sample["virtualReference"]
        verdict = "一致" if ref["matched"] else "有差异"
        lines.append(
            f"| {sample['dateGroup']} | {' → '.join(sample['stations'])} | "
            f"{' → '.join(sample['serviceTimes'])} | {' → '.join(map(str, sample['eventIds']))} | "
            f"{sample['v9ResidualSec']:+d} | {ref['virtualRun']} {verdict} |"
        )
    lines.extend([
        "",
        "时刻以服务日起点计，24:xx 落在次日凌晨，日期组仍属于发车服务日。表内列示时刻表记录，"
        "终点记录也不自动认定为实际到站时刻。跨午夜到朱辛庄终止的短交路不会继续接上出库车。",
        "",
        "## 三条案例路径的分段结果",
        "",
        "每段独立统计停靠起点且能连续到达目标站位的候选链。分母只含通过时间检查的候选。"
        "不同段的首班候选不可直接拼接。"
        "冻结拓扑分别选择九龙山的两个线路站位，运营商查询补充站序，重复路径合并。",
    ])
    for route in case["routes"]:
        names = ["沙河", *(b["station"] for b in route["transferBoundaries"]), "九龙山"]
        lines.extend([
            "", f"### {' → '.join(names)}", "", f"依据 {', '.join(route['sources'])} 的站序核对。", "",
            "| 线路与方向 | 乘车段 | 工作日可连续 / 可登乘 | 双休日可连续 / 可登乘 |",
            "|---|---|---:|---:|",
        ])
        for leg in route["legs"]:
            cells = [
                f"{leg['dateGroups'][name]['continuousChainCount']} / {leg['dateGroups'][name]['boardingChainCount']}"
                for name in ("工作日", "双休日")
            ]
            lines.append(f"| {leg['lineId']} {leg['direction']} | {leg['fromStation']} → {leg['toStation']} | "
                         f"{' | '.join(cells)} |")
        missing = [b["station"] for b in route["transferBoundaries"] if not b["hasForwardTopologyEdge"]]
        if missing:
            lines.extend(["", f"运营商方案列出在{'、'.join(missing)}换乘。冻结拓扑只记录了反向边，"
                          "不自动翻转方向或推断换乘用时。"])
    lines.extend([
        "",
        "## 方法与限制",
        "",
        "同线、同方向、同日期组、完整交路标签集合一致的班次，按源站序和服务日时序配对。"
        "仅在应经过的各站事件数一致时使用相同序位。对始发、回库、越站、待避和多标签交路逐项检查。"
        "环线仅追踪本次有站序证据的区间，不跨周回拼接。",
        "",
        f"将不同交路放在一起按起点时刻排序，比较相邻班次在下站的先后顺序。案例含 {order['caseSectionCount']} "
        f"个有向区间，实际核对 {order['caseGroupsChecked']} 个区间与日期组组合，"
        f"{order['caseOrderReversals']} 组相邻班次次序颠倒。案例外另有 "
        f"{len(order['orderReversals']) - order['caseOrderReversals']} 处次序颠倒，"
        "见逐段核对文件内的 `sectionOrderAudit`。通过不停的时刻不能用于上下车。",
        "",
        f"假定同交路班次保持次序。若允许相邻班次交换后续记录，{summary['linksWithAdjacentSwapIfOrderRelaxed']:,}"
        " 条连接在时间上仍有另一种可能。该检查只识别局部可交换情况，其他连接仍需物理车次证据。",
        "",
        f"全网只读重放 {day['indexEventCount']:,} 条 V6 事件。{day['clockCorrections']} 条归入次日，"
        f"其中 {day['inheritedClockCorrections']} 条来自继承。重放筛选后 {day['routeCorrections']:,} 条交路标签有变化。"
        f"两类修正有重叠，共影响 {day['correctedRows']:,} 条。另隔离 {day['excludedAfterReplay']} 条失效继承，"
        f"登记 {day['missingInV6']} 条源规则应有而 V6 缺少的记录，未分配虚构的 V6 编号。",
        "",
        f"严格时间检查暂扣 {summary['withheldEvents']:,} 个事件，详见 [待核记录](withheld_patterns.json)。"
        "不把相邻站的同分钟记录改成零秒运行，也不补秒。",
        "",
        f"连接确定后，{comparison['count']:,} 条连接可与 V8 的运营商区间秒差对照。"
        f"相邻站时刻表时间差减去运营商秒差，中位数为 {comparison['medianSignedSeconds']} 秒，绝对值 P90 为 "
        f"{comparison['p90AbsoluteSeconds']:g} 秒。负值和正值均保留，仅用于诊断。"
        f"其余 {comparison['unobservedLinks']:,} 条缺少直接对应的观测。全程不估算候车或步行时间。",
        "",
        "## 外部核对及复查",
        "",
        "### 14 号线望京至九龙山",
        "",
        f"从[京港地铁各站时刻表](https://www.mtr.bj.cn/service/line/line-14.html#stations)单独读取"
        f" {len(charts['stations'])} 站的分钟与终点颜色标记，共 {summary['operatorTimetableRowsChecked']:,} 条。"
        f"{summary['operatorTimetableTablesMatched']}/{summary['operatorTimetableTablesChecked']} 张表与候选记录逐项一致。"
        "再将各站公布的所有班次依次排列，不按交路预先分组，核对同序位班次能否贯穿这段线路。",
        "",
        "| 日期组 | 完整序列 | 张郭庄 | 丽泽商务区 | 大瓦窑 | 跨站序列与终点 |",
        "|---|---:|---:|---:|---:|---|",
    ])
    for group, rows in charts["dateGroups"].items():
        ends = rows["terminusCounts"]
        verdict = "一致" if rows["orderedRunsMatched"] else "有差异"
        lines.append(
            f"| {group} | {rows['orderedRunCount']} | {ends.get('张郭庄', 0)} | "
            f"{ends.get('丽泽商务区', 0)} | {ends.get('大瓦窑', 0)} | {verdict} |"
        )
    lines.extend([
        "",
        "这些表未公布逐车编号。跨站核对以该段班次先后顺序不变为前提，不能推导实际到站秒数。",
        "",
        "### 昌平线、7 号线首末班与虚拟车次",
        "",
        f"运营商首末班时钟核对 {summary['operatorBoundaryMatches']}/{summary['operatorBoundaryChecks']} 项一致。"
        "同一站点页的公布时刻分别对照工作日与双休日，两次对照共享一个来源。"
        f"另有 {summary['virtualRunMatches']}/{summary['virtualRunChecks']} 组开源虚拟车次的整条站序及钟点指纹一致。"
        "虚拟车次与 V6 共享上游，不能用作独立物理车次凭证。",
        "",
        "线路时刻表和交路重建方式参见 [固定版本时刻解析](https://github.com/Mick235711/Beijing-Subway-Tools/blob/629ce448f5b749e6d7e318af3cb57ec705a4402e/src/timetable/timetable.py)"
        " 和 [列车序位构造](https://github.com/Mick235711/Beijing-Subway-Tools/blob/629ce448f5b749e6d7e318af3cb57ec705a4402e/src/routing/train.py)。"
        " [开源对照资料](https://github.com/BoyInTheSun/beijing-subway-schedule/tree/11aaff22708c2317fa6e07305c30e73ae2d04308)",
        "",
        " · ".join(f"[{item['station']}首末班]({item['url']})" for item in sources["stationChecks"]),
        "",
        "[质量摘要](quality_summary.json) · [逐段核对](shahe_jiulongshan.json) · "
        "[服务日变更](service_day_audit.json) · [SQLite 候选库](trip_connection_candidates.sqlite)",
        "",
        "以下 SQL 可查看两班沙河早高峰候选车和一班跨午夜短交路的完整记录。",
        "",
        "```sql",
        "SELECT chain_key, position, from_station, to_station, origin_event_id, destination_event_id,",
        "       from_minute, to_minute, residual_sec, alternative_if_order_relaxed",
        "FROM connection_details WHERE chain_key IN (",
        "  SELECT chain_key FROM events WHERE event_id IN (11172, 11174, 11373)",
        ") ORDER BY chain_key, position;",
        "```",
        "",
        "## 按实际运营日期核对车次",
        "",
        "在项目根目录使用 `python -X utf8 -m tools.data_pipeline.dated_trip_audit <逐车记录.json>`。"
        "复核其他批次时可加 `--directory <报告目录>`。输入格式见 "
        "[逐站到发契约](../../../../contracts/schemas/dated_stop_times_v9.schema.json)，"
        "[虚构线路样例](../../../../contracts/golden_tests/dated_trips_v9.json) 仅用于测试。",
        "",
        "同一来源每个服务日的每个车次只提交一段连续站序。显式填写运营日期和日期组，"
        "逐站记录采用带 +08:00 的当地日期时间。仅首站可缺到达，只有交路终点可缺发车。"
        "至少需要两个发车记录。逐站发车必须落在相同的服务日分钟内，到发顺序必须成立。"
        "不按最近班次修正，无法证明的越站也不自动跳过。",
        "",
        "同日重复申报车次或同日多车认领同一候选链，所有冲突项均不计入匹配。"
        "该命令只读并核对候选库哈希，结果写到标准输出。记录吻合仅表示所报片段与时刻表相容，"
        "仍需核实原始数据来源和服务日历。本轮没有取得带实际日期的运营商车次号。",
        "",
    ])
    return "\n".join(lines)


def build_reconstruction(root: Path, output: Path):
    root, output = root.resolve(), output.resolve()
    if output.exists():
        raise FileExistsError(f"已有审计目录，拒绝覆盖: {output}")
    if root / DEFAULT_OUTPUT.parent not in output.parents or any(
        path.name in {"2026-12-11-v8", *(f"2026-12-10-v{n}" for n in range(7))}
        for path in output.parents
    ):
        raise ValueError("V9 只能写入独立的 fastest_route 暂存目录")
    contract, hashes, database_path, graph, official, virtual, charts, expected, records = _read_inputs(root)
    with closing(sqlite3.connect(database_path.as_uri() + "?mode=ro", uri=True)) as database, \
         closing(sqlite3.connect((root / V6_INDEX).as_uri() + "?mode=ro", uri=True)) as index:
        day_audit, case, chains, issues, services, diagnostics = _analyze(
            database, index, expected, records, contract, graph, official, virtual, charts,
        )
    chart_groups = case["operatorTimetableChecks"]["dateGroups"].values()
    checks = [table for group in chart_groups for table in group["stations"]]
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".trip-reconstruction-") as tmp:
        staging = Path(tmp) / "report"
        staging.mkdir()
        stats = _write_database(staging / DATABASE, chains, diagnostics)
        _write_json(staging / "service_day_audit.json", day_audit)
        _write_json(staging / "shahe_jiulongshan.json", case)
        _write_json(staging / "withheld_patterns.json", issues)
        summary = {
            "schema": "metromind.trip_connection_reconstruction.v9",
            "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "baselineVersion": BASELINE_VERSION, "mode": "offline_timetable_reconstruction",
            "physicalTripIdentity": "not_proven", "productionPromotionAllowed": False,
            "routingEligible": False, "verifiedPhysicalTripCount": 0,
            "indexEventCount": expected["eventCount"], "serviceDay": day_audit["summary"],
            "directions": services, "caseRouteCount": len(case["routes"]),
            "operatorBoundaryMatches": sum(c["matched"] for c in case["operatorBoundaryChecks"]),
            "operatorBoundaryChecks": len(case["operatorBoundaryChecks"]),
            "operatorTimetableRowsChecked": sum(row["eventCount"] for row in checks),
            "operatorTimetableTablesMatched": sum(row["matched"] for row in checks),
            "operatorTimetableTablesChecked": len(checks),
            "operatorOrderedRunGroupsMatched": sum(row["orderedRunsMatched"] for row in chart_groups),
            "virtualRunMatches": sum(item["virtualReference"]["matched"] for item in case["regressions"]),
            "virtualRunChecks": len(case["regressions"]),
            "withheldReasons": dict(Counter(row["reason"] for row in issues)),
            "withheldEvents": sum(s["withheldEvents"] for s in services),
            "inputSha256": hashes, **stats,
            "artifactSha256": {p.name: _sha256(p) for p in sorted(staging.iterdir())},
        }
        (staging / "README.md").write_text(_report(summary, case, official), encoding="utf-8", newline="\n")
        summary["artifactSha256"]["README.md"] = _sha256(staging / "README.md")
        _write_json(staging / "quality_summary.json", summary)
        staging.rename(output)
    return summary


def main(argv=None):
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=root / DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    try:
        result = build_reconstruction(root, args.output)
    except (KeyError, ValueError, OSError, sqlite3.Error) as error:
        parser.error(str(error))
    print(_json({key: value for key, value in result.items() if key not in ("directions", "inputSha256")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
