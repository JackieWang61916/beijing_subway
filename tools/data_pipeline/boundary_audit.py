"""Join the December operating evidence to a dated refresh, without changing runs."""

from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit
from hashlib import sha256
import argparse
import re
from .line10_loop import WRAPS, EXTRAS, normalize_poster
from .minute_coverage import _column, _readings, _supplement
from .minute_review import REPORTS as DEC
from .minute_sources import load, _jsonl
from .p0_refresh import PUBLIC, ARCHIVE, digest, rows, encode
from .p0_evidence import service_departures
from .official_crosscheck import published_boundaries
from .platform_evidence import RELEASE as BASE, reviewed_view
from .json5_adapter import parse_line_json5

WORK = Path("data/staging/p0-boundaries-2027-01-02")
OUT = Path("data/sources/boundaries_2027-01-02")
RELEASE = Path("data/releases/beijing-p0-2027-01-02-boundaries")
DEC_RAW = Path("data/staging/p0-minute-2026-12-31/sources")
DATE = "2027-01-02"
GH = {
    "L1-BT": "line1",
    "L2": "line2",
    "L7": "line7",
    "L8": "line8",
    "L10": "line10",
    "L15": "line15",
    "L22": "line22",
    "XJ": "xijiao-line",
    "YZ-T1": "yizhuang-t1-line",
    "YZ": "yizhuang-line",
    "CP": "changping-line",
    "FS": "fangshan-line",
    "DAE": "daxing-airport-express",
}
HOLD = {
    "unequal_station_counts": "short_or_partial_route_station_count",
    "non_increasing_time": "adjacent_station_same_minute",
    "official_chart_conflict": "official_chart_conflict",
}


def classify(printed, official, candidate):
    if official == candidate:
        raise ValueError("边界已一致")
    if printed is None:
        return "summary_only"
    if printed == official:
        return "published_only"
    if printed == candidate:
        return "poster_conflict"
    raise ValueError("站图与两个来源均不符")


def ledger(root):
    prior = {q["key"]: q for q in rows(DEC / "network_revalidation.jsonl")}
    prior.update({q["key"]: q for q in rows(DEC / "december_followup.jsonl")})
    records = {}

    def ingest(key, path):
        r = load(Path(str(path) + ".meta"))
        if (
            digest(path) != r["sha256"]
            or not r["url"].startswith("https://")
            or r["bytes"] != path.stat().st_size
        ):
            raise ValueError(key)
        old = (
            prior.get(key)
            or prior.get(key.removesuffix(".json"))
            or prior.get(key.removesuffix(".html"))
        )
        if key.startswith("images/") and (
            not old or old["url"] != r["url"] or old["sha256"] != r["sha256"]
        ):
            raise ValueError(f"站图变化，须重新核对 {key}")
        if key in (
            "official/getTimeinfos.json",
            "official/lineStations.json",
            "moa/bounds-26.html",
        ) and (not old or old["sha256"] != r["sha256"]):
            raise ValueError(f"汇总来源变化 {key}")
        rec = dict(
            r,
            key=key,
            provider=urlsplit(r["url"]).hostname,
            licenseStatus="public_review_only_third_party_terms_pending",
            decemberSha256=old["sha256"] if old else None,
        )
        if rec["provider"] == "raw.githubusercontent.com":
            rec["revision"] = urlsplit(r["url"]).path.split("/")[3]
            rec["licenseStatus"] = "MIT_third_party_data_rights_pending"
        records[key] = rec

    for meta in sorted(root.rglob("*.meta")):
        p = meta.with_suffix("")
        ingest(p.relative_to(root).as_posix(), p)
    for n in GH.values():
        ingest("december/" + n + ".json5", DEC_RAW / ("gh/" + n + ".json5"))
    ingest("december/line22.html", DEC_RAW / "extra/line22-stations.html")
    return records


def versions(root, receipts):
    head = load(root / "git/bst.json")[0]["sha"]
    for line, n in GH.items():
        old = "december/" + n + ".json5"
        key = "git/" + (head[:10] + "-" if line == "L22" else "today/") + n + ".json5"
        if receipts[key]["revision"] != head or not receipts[old]["collectedAt"].startswith("2026-12"):
            raise ValueError("修订版本不符")
        a = DEC_RAW / ("gh/" + n + ".json5")
        b = root / key
        # Calendar declarations may change. Compare every pre-existing regular schedule.
        if line == "L22":
            first, second = map(parse_line_json5, (a, b))
            if first["train_routes"] != second["train_routes"] or second["date_groups"]["节日"][
                "kinds"
            ] != ["Holiday"]:
                raise ValueError("交路或节日日历变化")
            same = all(
                second["timetable"][st][dr][g] == v
                for st, dirs in first["timetable"].items()
                for dr, groups in dirs.items()
                for g, v in groups.items()
            )
        else:

            def timetable(path):
                return re.split(r"(?m)^\s*timetable\s*:", path.read_text("utf8"), maxsplit=1)[1]

            same = timetable(a) == timetable(b)
        if not same:
            raise ValueError(f"上游常规时刻改变 {line}")
        yield dict(
            lineId=line,
            decemberKey=old,
            currentKey=key,
            regularColumnsAgree=same,
            oldRevision=receipts[old]["revision"],
            newRevision=head,
            oldSha256=digest(a),
            newSha256=digest(b),
            serviceMonth=None,
        )


def holidays(root, receipts):
    def images(f):
        return re.findall(
            'data-original="(https://www.bii.com.cn/[^"]+.jpg)"[^>]*?alt="([^"]+)"', f.read_text("utf8")
        )

    before = images(DEC_RAW / "extra/line22-stations.html")
    after = images(root / "extra/line22-stations.html")
    known = {r["url"] for k, r in receipts.items() if k.startswith("images/m31-")}
    if (
        len(before) != 76
        or len(after) != 114
        or not set(before) <= set(after)
        or known != {url for url, _ in before}
    ):
        raise ValueError("22 号线常规图有变更")
    for i, (url, st) in enumerate(after):
        if (url, st) in before:
            continue
        key = f"moa/new-{i}.jpg"
        if receipts[key]["url"] != url or "/2027/01/01/" not in url:
            raise ValueError(key)
        yield dict(
            sourceKey=key,
            station=st,
            lineId="L22",
            dateGroup="节日",
            sha256=receipts[key]["sha256"],
            comparedWith="git/41.json",
            routingEligible=False,
            serviceDate=None,
        )


def build(root=WORK / "raw"):
    receipts = ledger(root)
    revisions = list(versions(root, receipts))
    supplemental = list(holidays(root, receipts))
    table = reviewed_view(BASE / "assets")
    events = service_departures(table)
    inventory = {q["key"]: q for q in rows(PUBLIC / "poster_inventory.jsonl")}
    panel, clocks = _readings(ARCHIVE)
    aux = _supplement(ARCHIVE)
    records = rows(DEC / "boarding_coverage.jsonl")
    match = {(q["lineId"], q["station"], q["direction"], q["dateGroup"]): q for q in records}
    daymap = {
        (p["lineId"], p["direction"], n, dd): p["dateGroup"]
        for p in table["patterns"]
        for n in p["nodes"]
        for dd in p["weekdays"]
    }

    def photo(q):
        (k,) = q["sourceKeys"]
        if receipts[k]["sha256"] != inventory[k]["sha256"]:
            raise ValueError(k)
        labels = q["lineId"], q["station"], q["direction"], q["dateGroup"]
        times, _ = _column(labels, inventory[k], events[q["node"], *labels[2:]], panel, clocks, aux)
        if k in WRAPS.keys() | EXTRAS.keys():
            times = normalize_poster(k, times)
        return k, times

    summary = published_boundaries(load(root / "official/getTimeinfos.json")["data"])
    result = []
    for x in rows(DEC / "boundary_exceptions.jsonl"):
        if "diff" not in x["status"]:
            continue
        line, station, dr, day = [x[k] for k in ("lineId", "station", "direction", "day")]
        (q,) = [
            q
            for q in records
            if (q["lineId"], q["station"], q["direction"]) == (line, station, dr)
            and daymap.get((line, dr, q["node"], day)) == q["dateGroup"]
        ]
        published = summary[line, station, dr]
        src = "official/getTimeinfos.json"
        if line == "DAE" and day == 7:
            src = "moa/bounds-26.html"
            if "每周日大兴机场线大兴机场站末班车时间延长至23:30" not in (root / src).read_text("utf8"):
                raise ValueError("周日例外失效")
            published = dict(published, officialLast=1410, officialFullLast=1410)
        if (x["officialFirst"], x["officialLast"]) != (
            published["officialFirst"],
            published["officialLast"],
        ):
            raise ValueError("官网首末时间已变")
        k, times = photo(q) if q["sourceKeys"] else (None, [])
        if not times and line != "XJ":
            raise ValueError("缺少原图")
        first, last = (min(times), max(times)) if times else (None, None)
        active = events[q["node"], dr, q["dateGroup"]]
        if (min(active.values()), max(active.values())) != (x["candidateFirst"], x["candidateLast"]):
            raise ValueError(x)
        choices = {
            classify(moment, x["official" + field], x["candidate" + field])
            for field, moment in [("First", first), ("Last", last)]
            if x["official" + field] != x["candidate" + field]
        }
        (decision,) = choices
        result.append(
            dict(
                x,
                id="edge-" + str(len(result) + 1),
                node=q["node"],
                dateGroup=q["dateGroup"],
                postedFirst=first,
                postedLast=last,
                poster=k,
                officialKey=src,
                decision=decision,
                firstEvents=[e for e, m in active.items() if m == x["candidateFirst"]],
                lastEvents=[e for e, m in active.items() if m == x["candidateLast"]],
                retimed=False,
            )
        )
    stations = {
        (l["lineCnName"], s["stationName"]): s["accLocation"]
        for l in load(root / "official/lineStations.json")["data"]
        for s in l["stations"]
    }
    gaps = []
    for q in records:
        if q["status"] != "candidate_without_panel":
            continue
        line, st, dr = q["lineId"], q["station"], q["direction"]
        xj = line == "XJ"
        code = stations["西郊线" if xj else "亦庄T1线", st]
        detail = f"detail/{code}.json"
        info = load(root / detail)["data"]
        boundaries = summary.get((line, st, dr), {})
        if info["station"]["stationName"] != st:
            raise ValueError("站名不符")
        if xj:
            (row,) = [
                v
                for v in info["lines"]
                if v["lineCode"] == "89" and v["direction"] == (1 if dr == "进城" else 2)
            ]

            def minutes(clock):
                h, m = map(int, clock.split(":"))
                return h * 60 + m

            if [minutes(row[k]) for k in ("firstTime", "lastTime")] != [
                boundaries["officialFirst"],
                boundaries["officialLast"],
            ]:
                raise ValueError("西郊线两处官方来源有冲突")
        elif (
            line != "YZ-T1"
            or boundaries
            or any(r["lineCode"] != "96" or st != "荣昌东街" for r in (info["lines"] or []))
        ):
            raise ValueError("T1 新增线路资料，重新核对")
        gaps.append(
            dict(
                id="missing-" + str(len(gaps) + 1),
                lineId=line,
                node=q["node"],
                station=st,
                direction=dr,
                dateGroup=q["dateGroup"],
                detailKey=detail,
                summaryAvailable=xj,
                officialFirst=boundaries.get("officialFirst"),
                officialLast=boundaries.get("officialLast"),
                poster=None,
                boardingCount=q["boardingCount"],
                candidateSha256=q["candidateSha256"],
                retimed=False,
            )
        )
    held = []
    for x in table["withheldDetails"]:
        line, dr, dy = x["lineId"], x["direction"], x["dateGroup"]
        item = dict(
            id="hold-" + str(len(held) + 1),
            lineId=line,
            direction=dr,
            dateGroup=dy,
            reason=x["reason"],
            routeNames=x["routeNames"],
            released=False,
            physicalTripConfirmed=False,
            sourceKeys=[],
        )
        if line == "L8":
            item["eventIds"] = [x["fromEventId"], x["toEventId"]]
            for edge, tag in (("from", "left"), ("to", "right")):
                k, times = photo(match[line, x[edge + "Station"], dr, dy])
                tm = x[edge + "Minute"]
                if tm not in times:
                    raise ValueError("8 号线站图缺少原同分钟位置")
                item[tag + "Printed"] = tm
                item[tag + "Station"] = x[edge + "Station"]
                item["sourceKeys"].append(k)
        elif line == "L1-BT":
            item.update(
                eventIds=x["heldEventIds"],
                missingTerminal=x["missingTerminal"],
                fromStation=next(iter(x["stationCounts"])),
                lastObserved="古城",
                first=x["heldFirstMinute"],
                last=x["heldLastMinute"],
            )
            for st, tm in [(item["fromStation"], item["first"]), ("古城", item["last"])]:
                k, times = photo(match[line, st, dr, dy])
                if tm not in times:
                    raise ValueError("始发或末个有证据的站位未匹配")
                item["sourceKeys"].append(k)
        elif line == "L22":
            item.update(eventIds=x["heldEventIds"], first=x["firstMinute"], conflicts=x["conflicts"])
            for q in x["conflicts"]:
                k, times = photo(match[line, q["station"], dr, dy])
                if k != q["sourceKey"] or q["minute"] in times:
                    raise ValueError("工作日冲突发生变化")
                item["sourceKeys"].append(k)
        else:
            raise ValueError(line)
        held.append(item)
    return {
        "boundaries": result,
        "withheld": held,
        "missing_panels": gaps,
        "holiday_panels": supplemental,
        "revisions": revisions,
        "receipts": list(receipts.values()),
    }


FILES = ("boundaries", "withheld", "missing_panels", "holiday_panels", "revisions", "receipts")


def validate(data):
    bound, held, gaps, holidays, versions, ledger = [data[k] for k in FILES]
    refs = {q["key"]: q for q in ledger}
    if len(refs) != len(ledger) or any(
        not r["url"].startswith("https://")
        or not r["licenseStatus"]
        or not re.fullmatch("[a-f0-9]{64}", r["sha256"])
        for r in ledger
    ):
        raise ValueError("来源重复或缺少指纹")
    original = [r for r in rows(DEC / "boundary_exceptions.jsonl") if "diff" in r["status"]]
    if len(bound) != 142 or len({(r["node"], r["direction"], r["day"]) for r in bound}) != 142:
        raise ValueError("边界范围不完整")
    for old, q in zip(original, bound, strict=True):
        if (
            not old.items() <= q.items()
            or q["officialKey"] not in refs
            or q["retimed"] is not False
            or q["poster"] is not None
            and q["poster"] not in refs
            or (q["poster"] is None) != (q["lineId"] == "XJ")
        ):
            raise ValueError("时间或来源不一致")
        for field in ("First", "Last"):
            a, b = q["official" + field], q["candidate" + field]
            if a != b and classify(q["posted" + field], a, b) != q["decision"]:
                raise ValueError("与站图结论不符")
    if Counter(q["decision"] for q in bound) != {
        "published_only": 65,
        "poster_conflict": 37,
        "summary_only": 40,
    }:
        raise ValueError("首末班证据分类变动")
    if Counter(q["lineId"] for q in held) != {"L1-BT": 4, "L8": 18, "L22": 2} or any(
        q["released"] is not False
        or q["physicalTripConfirmed"] is not False
        or not q["eventIds"]
        or not set(q["sourceKeys"]) <= refs.keys()
        for q in held
    ):
        raise ValueError("暂扣交路证据失效")
    for q in gaps:
        if (
            q["poster"] is not None
            or q["detailKey"] not in refs
            or q["retimed"]
            or q["summaryAvailable"] != (q["lineId"] == "XJ")
            or any((q[k] is None) == q["summaryAvailable"] for k in ("officialFirst", "officialLast"))
        ):
            raise ValueError("缺图方向引用了别的线路或未核实的时刻")
    if (
        Counter(q["lineId"] for q in gaps) != {"XJ": 20, "YZ-T1": 26}
        or len({r["id"] for r in bound + held + gaps}) != 212
    ):
        raise ValueError("复核项目重复或缺失")
    if (
        len({q["sha256"] for q in holidays}) != 38
        or len(holidays) != 38
        or any(
            q["routingEligible"] is not False
            or q["dateGroup"] != "节日"
            or q["serviceDate"] is not None
            or q["sha256"] != refs[q["sourceKey"]]["sha256"]
            for q in holidays
        )
    ):
        raise ValueError("节日图不可混入常规日期组")
    if {q["lineId"] for q in versions} != set(GH) or any(
        not q["regularColumnsAgree"]
        or q["oldSha256"] != refs[q["decemberKey"]]["sha256"]
        or q["newSha256"] != refs[q["currentKey"]]["sha256"]
        for q in versions
    ):
        raise ValueError("开源常规版本有变化")
    return dict(
        schema="metromind.boundary_audit.v1",
        reviewedOn=DATE,
        referenceMonth="2026-12",
        sameServiceMonthProven=False,
        productionPromotionAllowed=False,
        physicalTripConfirmed=False,
        changedMinutes=0,
        restoredRuns=0,
        sources=len(refs),
        unchangedImages=sum(k.startswith("images/") for k in refs),
        boundaryChecks=len(bound),
        decisions=dict(Counter(q["decision"] for q in bound)),
        withheld=len(held),
        missingPanels=len(gaps),
        missingPanelBoardings=sum(r["boardingCount"] for r in gaps),
        separateHolidayPanels=len(holidays),
        assetSha256=previous_inputs(),
        proof={k + ".jsonl": sha256(_jsonl(data[k])).hexdigest() for k in FILES},
    )


def previous_inputs():
    from .line15_delivery import LOCAL

    return {Path(q["path"]).name: q["sha256"] for q in rows(LOCAL) if "/assets/" in q["path"]}


def verify(folder=OUT):
    data = {k: rows(folder / (k + ".jsonl")) for k in FILES}
    result = validate(data)
    if (
        result != load(folder / "summary.json")
        or any(digest(folder / k) != v for k, v in result["proof"].items())
        or result["assetSha256"] != previous_inputs()
    ):
        raise ValueError("站图复核摘要未与来源和时刻包对应")
    return result


def apply_reviews(queue):
    verify()
    bound = rows(OUT / "boundaries.jsonl")
    edges = {(r["lineId"], r["station"], r["direction"], r["day"]): r for r in bound}
    held = {(HOLD[r["reason"]], tuple(r["eventIds"])): r for r in rows(OUT / "withheld.jsonl")}
    gaps = defaultdict(list)
    for r in rows(OUT / "missing_panels.jsonl"):
        gaps[r["lineId"]].append(r)
    for item in queue:
        issue = item["issueType"]
        if issue == "station_boundary_discrepancy":
            records = [
                edges.pop((c["lineId"], c["station"], c["direction"], c["day"]))
                for c in item["currentCandidate"]["comparisons"]
                if "diff" in c["status"]
            ]
            if not records:
                continue
            name = "boundaries"
        elif issue in HOLD.values():
            records = [held.pop((issue, tuple(item["eventIds"])))]
            name = "withheld"
        elif issue == "no_operator_station_chart":
            records = gaps.pop(item["lineId"])
            name = "missing_panels"
        else:
            continue
        item["boundaryReview"] = dict(
            checkedOn=DATE,
            records=f"{OUT.name}/{name}.jsonl",
            ids=[q["id"] for q in records],
            decisions=sorted(
                {
                    q.get("decision")
                    or q.get("reason")
                    or ("summary_only" if q["summaryAvailable"] else "no_operator_timetable")
                    for q in records
                }
            ),
            retimed=False,
            restored=False,
        )
    if edges or held or gaps:
        raise ValueError("审计队列遗漏复核位置")


def write():
    data = build()
    summary = validate(data)
    OUT.mkdir(exist_ok=True, parents=True)
    for k in FILES:
        (OUT / (k + ".jsonl")).write_bytes(_jsonl(data[k]))
    (OUT / "summary.json").write_bytes(encode(summary))
    return verify()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-only", action="store_true")
    result = verify() if parser.parse_args().public_only else write()
    print({k: v for k, v in result.items() if k not in ("proof", "assetSha256")})
