"""Identify mixed Line 15 weekend columns without silently assigning departures."""

from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote
import re

from .json5_adapter import parse_line_json5
from .minute_sources import load
from .official_crosscheck import published_boundaries
from .p0_evidence import service_departures, minute_digest
from .p0_refresh import PUBLIC, rows, digest
from .platform_evidence import DATE
from .service_day import explicit_schedule

TARGETS = {("奥林匹克公园", "东行"), ("奥林匹克公园", "西行"), ("望京西", "东行"), ("望京西", "西行")}
WEEKEND = "双休日"
WORKDAY = "工作日"


def _ordered(times):
    if (
        not times
        or any(type(m) is not int or not 0 <= m < 2880 for m in times)
        or any(a >= b for a, b in zip(times, times[1:]))
    ):
        raise ValueError("分钟列有缺失、重复或倒序")


def compare_panel_versions(printed, earlier, later):
    for col in (printed, earlier, later):
        _ordered(col)
    if printed == earlier == later:
        return "unchanged"
    if printed == earlier:
        return "earlier_sequence"
    if printed == later:
        return "later_sequence"
    return "neither_sequence"


def align_column(active, left, right, printed, warning_ids):
    """The two neighbors have matched passenger ranks. The older chart does not.

    Inspect their open interval. A unique old print is evidence about that
    publication only. Never synthesize a departure or shift subsequent ranks.
    """
    for seq in (left, right, printed, [m for m, _ in active]):
        _ordered(seq)
    if (
        len(set(e for _, e in active)) != len(active)
        or len(left) != len(right)
        or len(left) != len(active)
    ):
        raise ValueError("相邻站列数或首事件编号不一致")
    changes = []
    for i, ((tm, e), lo, hi) in enumerate(zip(active, left, right, strict=True), 1):
        if not lo < tm < hi:
            raise ValueError("候选上车分钟与相邻站时间顺序矛盾")
        interior = [m for m in printed if lo < m < hi]
        if len(interior) > 1:
            raise ValueError("邻站时间内有多个不同印次，需单独复核")
        if tm in printed:
            continue
        changes.append(
            dict(
                firstEventId=e,
                ordinal=i,
                leftMinute=lo,
                candidate=tm,
                rightMinute=hi,
                betweenPrinted=interior,
                observedDeparture=None,
                retimed=False,
                warning=True,
                disposition="unconfirmed_other_print" if interior else "no_compatible_print",
            )
        )
    if sorted(r["firstEventId"] for r in changes) != sorted(warning_ids):
        raise ValueError("既有 15 号线风险清单与完整分钟列不匹配")
    return changes


def audit_chain(p, run, direction, disputed, book):
    if (
        p["lineId"] != "L15"
        or p["direction"] != direction
        or p["dateGroup"] != WEEKEND
        or p["weekdays"] != [6, 7]
        or p["passing"]
        or p["routeNames"] != ["全程车"]
        or p["boardLimit"] != len(p["nodes"])
        or len(run) != len(p["nodes"]) + 2
        or run[1] != 0
        or not disputed <= set(p["nodes"][:-1])
    ):
        raise ValueError("待核事件不属于同方向双休日全程乘客交路")
    _ordered(run[2:])
    sites = 0
    for st, m in zip(p["nodes"][:-1], run[2:-1], strict=True):
        if st in disputed:
            continue
        if book[st].count(m) != 1:
            raise ValueError(f"相邻或沿线站图未唯一出现该发车位置 {st}")
        sites += 1
    return sites


def _column(doc, st, dr, group, path=()):
    if st in path:
        raise ValueError("上游派生时刻出现循环")
    row = doc["timetable"][st][dr]
    spec = row if "derive_from" in row else row[group]
    if "derive_from" in spec:
        rule = spec["derive_from"]
        if (
            set(rule) - {"name", "station", "offset"}
            or rule.get("name", group) != group
            or type(rule["offset"]) is not int
        ):
            raise ValueError("未核实的跨日期派生规则")
        parent, _ = _column(doc, rule["station"], dr, group, (*path, st))
        return [(m + rule["offset"], roles) for m, roles in parent], rule
    values = explicit_schedule(spec, doc["train_routes"][dr])
    return list(values.values()), None


def _versions(root, parse):
    recent = load(root / "git/history-line15.json")
    files = {"base": "git/base-line15.json5", "latest": "git/current/line15.json5"}
    files.update(
        {
            q["sha"][:10]: f"git/history/{q['sha'][:10]}-line15.json5"
            for q in recent
            if q["commit"]["committer"]["date"][:4] >= "2025"
        }
    )
    if not {"558971e55b", "4c40d92cf5", "c1865540ec"} <= files.keys():
        raise ValueError("缺少版本断点")
    payloads = {}
    memo = {}
    revisions = []
    for alias, key in files.items():
        src = root / key
        sha = digest(src)
        if sha not in memo:
            memo[sha] = parse(src)
        doc = memo[sha]
        if doc["name"] != "15号线":
            raise ValueError("版本文件与线路不一致")
        payloads[alias] = doc
        meta = load(root / (key + ".meta"))
        summary = []
        for st, dr in sorted(TARGETS):
            seq, formula = _column(doc, st, dr, WEEKEND)
            times = [m for m, _ in seq]
            _ordered(times)
            summary.append(
                dict(
                    station=st,
                    direction=dr,
                    group=WEEKEND,
                    count=len(times),
                    digest=minute_digest(times),
                    derivedFrom=formula,
                )
            )
        rev = meta["url"].split("/")[5]
        if alias not in ("base", "latest") and rev != next(
            x["sha"] for x in recent if x["sha"].startswith(alias)
        ):
            raise ValueError("历史文件与 Git 版本不一致")
        title = src.read_text("utf8")[:170]
        revisions.append(
            dict(
                key=key,
                revision=rev,
                sha256=sha,
                versionLabel=(
                    re.search("新[0-9]+版", title)[0] if re.search("新[0-9]+版", title) else None
                ),
                serviceMonth=None,
                columns=summary,
            )
        )
    return payloads, revisions


def _details(root):
    roster = next(
        r for r in load(root / "official/lineStations.json")["data"] if r["lineCnName"] == "15号线"
    )
    result = {}
    for s in roster["stations"]:
        loc = s["accLocation"]
        key = f"official/detail/{loc}.json"
        detail = load(root / key)["data"]
        if detail["station"]["stationName"] != s["stationName"]:
            raise ValueError("线路站点与车站详情名称不同")
        for item in detail["station"]["trainSchedules"] or []:
            if item["lineCode"] != "15":
                continue
            image = f"images/{item['id']}.jpg"
            if image in result:
                raise ValueError("站图身份重复")
            result[image] = (key, item)
    if len(roster["stations"]) != 20 or len(result) != 76:
        raise ValueError("15 号线站位不完整")
    return result


def _check_posters(work, docs, previous, ids, receipts):
    root = work / "sources"
    index = {r["key"]: r for r in rows(PUBLIC / "poster_inventory.jsonl") if r["lineId"] == "L15"}
    details = _details(root)
    if index.keys() != details.keys():
        raise ValueError("运营方已更换站图清单")
    manual = load(work / "manual-targets.json")
    charts = load(root / "explore/andy/bj-full.json")
    operator = published_boundaries(load(root / "official/getTimeinfos.json")["data"])
    service = service_departures(previous)
    panels = {}
    minutes = {}
    for key, q in sorted(index.items()):
        st, dr, day = q["station"], q["direction"], q["dateGroup"]
        node = ids[st]
        detail, photo = details[key]
        archive = "git/october/" + Path(key).name
        if (
            receipts[key]["sha256"] != q["sha256"]
            or receipts[key]["url"] != q["url"]
            or unquote(q["url"]) != photo["imagePath"]
            or st != photo["stationNameCn"]
            or receipts[archive]["sha256"] != q["octoberSha256"]
            or unquote(receipts[archive]["url"].split("/")[-1]) != unquote(q["url"].split("/")[-1])
        ):
            raise ValueError(f"站图或历史来源未能锁定 {key}")
        target = (st, dr) in TARGETS and day == WEEKEND
        early, _ = _column(docs["558971e55b"], st, dr, day)
        later, _ = _column(docs["4c40d92cf5"], st, dr, day)
        latest, rule = _column(docs["latest"], st, dr, day)
        peer = [v for v, _ in latest]
        # On the 72 remaining panels this reconstructs a sequence only when its
        # entire prior independent reading matches the unchanged operator image.
        observed = manual.pop(key) if target else peer
        if len(observed) != q["observedCount"] or minute_digest(observed) != q["observedSha256"]:
            raise ValueError(f"12 月图的整列复核结果不符 {key}")
        ea = [m for m, _ in early]
        la = [m for m, _ in later]
        version = compare_panel_versions(observed, ea, la)
        active = sorted(service[node, dr, day].values())
        _ordered(active)
        if target:
            if (
                version != "earlier_sequence"
                or len(active) != 150
                or la != active
                or not rule
                or abs(rule["offset"]) != 3
            ):
                raise ValueError("双休日四图与旧版、参考版的关系已变化")
        elif not set(active) <= set(observed) or rule is not None:
            raise ValueError("独立旁证中有未匹配或同源派生的分钟")
        if not target:
            ends = [
                m
                for m, roles in latest
                if any(
                    docs["latest"]["train_routes"][dr][role].get("ends_with") == st for role in roles
                )
            ]
            if sorted((Counter(observed) - Counter(active)).elements()) != sorted(ends):
                raise ValueError(f"终点或中途折返事件未被单独隔离 {key}")
        second = charts[st]["15"]["俸伯" if dr == "东行" else "清华东路西口"][
            "e" if day == WEEKEND else "w"
        ]
        bound = operator["L15", st, dr]
        record = dict(
            sourceKey=key,
            detailKey=detail,
            lineId="L15",
            station=st,
            node=node,
            direction=dr,
            dateGroup=day,
            checkedOn=DATE,
            target=target,
            manualRead=target,
            imageSha256=q["sha256"],
            archiveKey=archive,
            archiveSha256=q["octoberSha256"],
            octoberSameBytes=q["sha256"] == q["octoberSha256"],
            earlierSha256=minute_digest(ea),
            laterSha256=minute_digest(la),
            version=version,
            peerDerivedFrom=rule,
            printedCount=len(observed),
            printedSha256=q["observedSha256"],
            boardingCount=len(active),
            boardingSha256=minute_digest(active),
            commonCount=len(set(active) & set(observed)),
            candidateOnly=len(set(active) - set(observed)),
            posterOnly=len(set(observed) - set(active)),
            secondArchiveMatches=second == observed,
            peerCount=len(peer),
            peerSha256=minute_digest(peer),
            stationFirst=active[0],
            stationLast=active[-1],
            officialFirst=bound["officialFirst"],
            officialLast=bound["officialLast"],
            serviceMonth=None,
        )
        panels[node, dr, day] = record
        minutes[node, dr, day] = observed
    if manual or len(panels) != 76:
        raise ValueError("图列重复或方向遗漏")
    return panels, minutes


def audit_line(work, graph, table, receipts, parse=parse_line_json5):
    root = work / "sources"
    ids = {n["name"]: n["id"] for n in graph["nodes"] if n["lineId"] == "L15"}
    names = {v: k for k, v in ids.items()}
    docs, versions = _versions(root, parse)
    panels, minutes = _check_posters(work, docs, table, ids, receipts)
    runs = {r[0]: (p, r) for p in table["patterns"] if p["lineId"] == "L15" for r in p["runs"]}
    service = service_departures(table)
    disputes = [r for r in table["boardingGaps"] if r["lineId"] == "L15"]
    node_set = {ids[s] for s, _ in TARGETS}
    by_run = defaultdict(set)
    ledger = []
    scopes = []
    outliers = []
    for q in sorted(disputes, key=lambda row: row["sourceKey"]):
        n, dr = q["node"], q["direction"]
        panel = panels[n, dr, WEEKEND]
        first = runs[q["firstEventIds"][0]][0]
        index = first["nodes"].index(n)
        before, after = first["nodes"][index - 1], first["nodes"][index + 1]
        witnesses = [panels[node, dr, WEEKEND] for node in (before, after)]
        if (
            q["sourceKey"] != panel["sourceKey"]
            or not panel["target"]
            or any(
                not (
                    doc["version"] == "later_sequence"
                    and doc["boardingCount"] == 150
                    and doc["candidateOnly"] == doc["posterOnly"] == 0
                )
                for doc in witnesses
            )
        ):
            raise ValueError("相邻方向图不能形成独立见证")
        active = sorted((m, e) for e, m in service[n, dr, WEEKEND].items())
        lo, hi = [minutes[node, dr, WEEKEND] for node in (before, after)]
        observed = minutes[n, dr, WEEKEND]
        events = align_column(active, lo, hi, observed, q["firstEventIds"])
        derived, rule = _column(docs["latest"], names[n], dr, WEEKEND)
        for i, ((m, e), (s, roles)) in enumerate(zip(active, derived, strict=True)):
            p, r = runs[e]
            at = p["nodes"].index(n)
            if (
                r[at + 1 : at + 4] != [lo[i], m, hi[i]]
                or p["nodes"][at - 1 : at + 2] != [before, n, after]
                or p["direction"] != dr
                or p["dateGroup"] != WEEKEND
            ):
                raise ValueError("候选行与上下游原始发车列不对应")
            if s != m:
                if m not in observed or e in q["firstEventIds"]:
                    raise ValueError("新发现的邻站派生差异涉及原有争议分钟")
                outliers.append(
                    dict(
                        sourceKey=panel["sourceKey"],
                        station=names[n],
                        direction=dr,
                        firstEventId=e,
                        dateGroup=WEEKEND,
                        kept=m,
                        derived=s,
                        sourceStation=rule["station"],
                        offset=rule["offset"],
                        retimed=False,
                        observed=m,
                        reason="prefer_printed_over_derived",
                    )
                )
        scope = dict(
            node=n,
            lineId="L15",
            station=names[n],
            direction=dr,
            dateGroup=WEEKEND,
            weekdays=[6, 7],
            leftNode=before,
            rightNode=after,
            sourceKey=panel["sourceKey"],
            imageSha256=panel["imageSha256"],
            leftKey=witnesses[0]["sourceKey"],
            rightKey=witnesses[1]["sourceKey"],
            printedCount=len(observed),
            boardingCount=len(active),
            offset=rule["offset"],
            sourceStation=rule["station"],
        )
        for event in events:
            e = event["firstEventId"]
            derived_minute = derived[event["ordinal"] - 1][0]
            if event["candidate"] != derived_minute:
                raise ValueError("推定分钟与参考文件不符")
            by_run[e].add(n)
            ledger.append(
                dict(
                    **scope,
                    **event,
                    peerDerived=derived_minute,
                    physicalTripConfirmed=False,
                    previousStation=names[before],
                    nextStation=names[after],
                    serviceMonth=None,
                    sourceRevision="git/current/line15.json5",
                    checkedOn=DATE,
                )
            )
        scopes.append(
            dict(
                **scope,
                events=[
                    {
                        k: e[k]
                        for k in (
                            "firstEventId",
                            "candidate",
                            "leftMinute",
                            "rightMinute",
                            "betweenPrinted",
                        )
                    }
                    for e in events
                ],
            )
        )
    chain = []
    for e, stations in sorted(by_run.items()):
        p, r = runs[e]
        dr = p["direction"]
        if stations != node_set:
            raise ValueError("同一候选链的两处站位未共同覆盖")
        book = {n: minutes[n, dr, WEEKEND] for n in p["nodes"][:-1] if n not in node_set}
        total = audit_chain(p, r, dr, node_set, book)
        chain.append(
            dict(
                firstEventId=e,
                direction=dr,
                dateGroup=WEEKEND,
                otherStopsChecked=total,
                sourceKeys=[panels[n, dr, WEEKEND]["sourceKey"] for n in book],
                candidateSha256=minute_digest(r),
                physicalTripConfirmed=False,
            )
        )
    boundary = []
    for day, days in ((WORKDAY, [1, 2, 3, 4, 5]), (WEEKEND, [6, 7])):
        n = ids["望京西"]
        item = panels[n, "西行", day]
        tm, eid = min((m, e) for e, m in service[n, "西行", day].items())
        detail = load(root / item["detailKey"])["data"]["lines"]
        firsts = {r["firstTime"] for r in detail if r["lineCode"] == "15" and r["direction"] == 2}
        if (
            tm != 307
            or firsts != {"5:06"}
            or item["officialFirst"] != 306
            or minutes[n, "西行", day][0] != 307
        ):
            raise ValueError("望京西首班边界有新证据")
        boundary.append(
            dict(
                node=n,
                lineId="L15",
                direction="西行",
                dateGroup=day,
                weekdays=days,
                firstEventId=eid,
                sourceKey=item["sourceKey"],
                detailKey=item["detailKey"],
                imageSha256=item["imageSha256"],
                minute=tm,
                publishedFirst=306,
                retimed=False,
                status="conflicting_first_departure",
                message="望京西西行首班，官网汇总为 05:06，站图为 05:07。请在 05:06 前到站台并核对现场信息。",
            )
        )
    if len(ledger) != 192 or len(chain) != 96 or len(outliers) != 4 or len(scopes) != 4:
        raise ValueError("本次 15 号线审计的证据范围已改变")
    return dict(
        panels=list(panels.values()),
        scopes=scopes,
        events=ledger,
        chains=chain,
        boundary=boundary,
        versions=versions,
        outliers=outliers,
    )
