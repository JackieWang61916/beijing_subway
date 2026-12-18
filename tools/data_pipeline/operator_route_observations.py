"""Archive and replay elapsed-time observations from the operator's route planner."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from time import sleep
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET


PLANNER_PAGE = "https://map.bjsubway.com/"
PLANNER_ENDPOINT = PLANNER_PAGE + "searchstartend"
DEFAULT_ARCHIVE = Path("data/raw/bjsubway_route_observations")
FULL_ARCHIVE = DEFAULT_ARCHIVE / "full"
DEFAULT_XML = Path("data/raw/bjsubway_map/beijing.xml")
TIMING_SEMANTICS = "operator_planner_elapsed_seconds_difference"
RING_CODES = {"02", "10"}
SHORT_QUERY_LINE_CODES = RING_CODES | {"13"}
REPRESENTATIVE_CASES = {
    "l1-east": ("01", ("南礼士路", "复兴门", "西单")),
    "l1-west": ("01", ("西单", "复兴门", "南礼士路")),
    "l1-closed-station": ("01", ("古城", "八角游乐园", "八宝山")),
    "l2-ring-seam": ("02", ("车公庄", "西直门")),
    "l6-tongyunmen-east": ("06", ("通州北关", "通运门", "北运河西")),
    "l6-tongyunmen-west": ("06", ("北运河西", "通运门", "通州北关")),
    "l6-extension-outbound": ("06", ("潞城", "潞阳")),
    "l6-extension-inbound": ("06", ("潞阳", "潞城")),
    "l10-ring-seam": ("10", ("首经贸", "丰台站")),
    "l11-linear": ("11", ("模式口", "金安桥", "北辛安", "新首钢")),
    "l14-unopened-station": ("14", ("永定门外", "陶然桥", "北京南站", "景风门")),
    "l17-pass-through-south": ("17", ("永安里", "潘家园西")),
    "l17-pass-through-north": ("17", ("潘家园西", "永安里")),
    "l18-east": ("73", ("马连洼", "上地软件园", "东北旺", "龙泽西", "回龙观西大街", "文华路",
                        "回龙观东大街", "霍营东", "天通苑", "太平庄", "天通苑东")),
    "capital-airport-outbound": ("98", ("北新桥", "东直门", "三元桥", "3号航站楼", "2号航站楼")),
    "capital-airport-inbound": ("98", ("2号航站楼", "三元桥", "东直门", "北新桥")),
    "t1-official-variant": ("79", ("泰河路", "鹿圈东")),
}


def full_route_cases(xml_path):
    """Plan terminal or short-arc queries for the reviewed 28-line map snapshot."""
    xml = ET.parse(xml_path)
    cases = {}
    for line in xml.getroot().findall("l"):
        code = line.attrib["lcode"]
        if code == "98":
            for case_id in ("capital-airport-outbound", "capital-airport-inbound"):
                cases[case_id] = REPRESENTATIVE_CASES[case_id]
            continue

        stations = tuple(point.attrib["lb"] for point in line.findall("p")
                         if point.get("st") == "true" and (code, point.get("lb")) != ("79", "老观里"))
        if code in RING_CODES:
            stations += stations[:1]
        span = 5 if code in SHORT_QUERY_LINE_CODES else len(stations) - 1
        for start in range(0, len(stations) - 1, span):
            chunk = stations[start:start + span + 1]
            cases[f"line-{code}-{start}-forward"] = (code, chunk)
            cases[f"line-{code}-{start}-reverse"] = (code, chunk[::-1])
    return cases


def _nonnegative_integer(value):
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal():
        raise ValueError("查询器路径包含无效时间或站序")
    return int(value)


def _matching_stops(plan, line_code, expected_stops):
    path = plan.get("p") if isinstance(plan, dict) else None
    if not isinstance(path, list) or len(path) != 1 or not isinstance(path[0], list):
        return None
    rows = path[0]
    if len(rows) != len(expected_stops):
        return None
    stops = []
    previous_elapsed = -1
    for name, row in zip(expected_stops, rows):
        if not isinstance(row, list) or len(row) < 5 or row[:2] != [line_code, name]:
            return None
        try:
            elapsed = _nonnegative_integer(row[2])
            sequence_index = _nonnegative_integer(row[3])
        except ValueError:
            return None
        if (not stops and elapsed != 0) or elapsed <= previous_elapsed or row[4] not in ("true", "false"):
            return None
        stops.append({
            "stationName": name,
            "sourceSequenceIndex": sequence_index,
            "cumulativeSec": elapsed,
            "stopping": row[4] == "true",
        })
        previous_elapsed = elapsed
    return stops


def parse_route_response(payload, expected_line_code, expected_stops):
    """Read one exact, single-leg path while retaining the planner's stop flags."""
    if len(expected_stops) < 2:
        raise ValueError("至少需要两个预期路径站点")
    response = json.loads(payload)
    if not isinstance(response, dict) or response.get("result") not in ("success", "error"):
        raise ValueError("查询器响应格式无效")
    plans = response.get("fangan", []) if response["result"] == "success" else []
    if not isinstance(plans, list):
        raise ValueError("查询器返回的方案列表无效")
    matching = [stops for plan in plans
                if (stops := _matching_stops(plan, expected_line_code, expected_stops)) is not None]
    result = {
        "status": "no_matching_path",
        "planCount": len(plans),
        "matchingPlanCount": len(matching),
        "stops": [],
        "edges": [],
    }
    if not matching:
        return result
    if any(stops != matching[0] for stops in matching[1:]):
        result["status"] = "conflicting_matching_paths"
        return result

    stops = matching[0]
    result.update(status="matched", stops=stops, edges=[
        {
            "fromStation": origin["stationName"],
            "toStation": destination["stationName"],
            "plannerDeltaSec": destination["cumulativeSec"] - origin["cumulativeSec"],
        }
        for origin, destination in zip(stops, stops[1:])
    ])
    return result


def _case_filename(case_id):
    if not isinstance(case_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", case_id):
        raise ValueError(f"无效的观测标识: {case_id!r}")
    return case_id + ".json"


def _request_payload(url):
    request = Request(url, headers={
        "Referer": PLANNER_PAGE,
        "X-Requested-With": "XMLHttpRequest",
        "User-Agent": "MetroMind-research/1.0",
    })
    with urlopen(request, timeout=15) as response:
        return response.read(), response.geturl()


def _utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def collect_archive(archive_dir, xml_path, cases, *, full=False):
    """Fetch only the explicitly specified cases into a new raw archive directory."""
    archive = Path(archive_dir)
    if archive.exists():
        raise FileExistsError(f"已有原始观测归档: {archive}")
    xml = Path(xml_path).read_bytes()
    endpoints = {
        (line.get("lcode"), station.get("lb")): station.get("acc")
        for line in ET.fromstring(xml).findall("l") for station in line.findall("p")
        if station.get("st") == "true"
    }
    metadata = {
        "source_id": "beijing_subway_operator_route_planner",
        "source_url": PLANNER_PAGE,
        "endpoint_url": PLANNER_ENDPOINT,
        "provider": "北京市地铁运营有限公司",
        "collected_at": _utc_now(),
        "license_status": "publicly_viewable_reuse_permission_pending_review",
        "map_sha256": hashlib.sha256(xml).hexdigest(),
        "timing_semantics": TIMING_SEMANTICS,
        "scope": "reviewed_map_routes" if full else "representative_cases",
        "queries": [],
    }
    archive.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".route-observations-", dir=archive.parent) as temporary:
        staging = Path(temporary) / "archive"
        staging.mkdir()
        for case_id, (line_code, stops) in cases.items():
            raw_file = _case_filename(case_id)
            start, end = stops[0], stops[-1]
            start_acc, end_acc = endpoints.get((line_code, start)), endpoints.get((line_code, end))
            if not start_acc or not end_acc:
                raise ValueError(f"运营商线网图缺少查询端点代码: {case_id}")
            mode = "1" if full and line_code not in SHORT_QUERY_LINE_CODES else "2"
            query = dict(start=start, end=end, mintype=mode, startacc=start_acc, endacc=end_acc, time="")
            url = PLANNER_ENDPOINT + "?" + urlencode(query)
            if full and metadata["queries"]:
                sleep(0.5)
            payload, response_url = _request_payload(url)
            if response_url != url:
                raise ValueError(f"查询器重定向: {case_id}")
            parse_route_response(payload, line_code, stops)
            (staging / raw_file).write_bytes(payload)
            metadata["queries"].append({
                "id": case_id,
                "url": url,
                "rawFile": raw_file,
                "sha256": hashlib.sha256(payload).hexdigest(),
                "collectedAt": _utc_now(),
                "expectedLineCode": line_code,
                "expectedStops": list(stops),
            })
        (staging / "source.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
                                            encoding="utf-8")
        staging.rename(archive)


def read_archive(archive_dir):
    """Verify raw response hashes and replay observations without network access."""
    archive = Path(archive_dir)
    metadata = json.loads((archive / "source.json").read_bytes())
    observations = []
    seen_ids = set()
    for query in metadata["queries"]:
        case_id = query["id"]
        filename = _case_filename(case_id)
        if case_id in seen_ids or query["rawFile"] != filename:
            raise ValueError(f"原始观测文件名称无效或重复: {case_id}")
        seen_ids.add(case_id)

        url = urlsplit(query["url"])
        params = parse_qs(url.query, keep_blank_values=True)
        stops = query["expectedStops"]
        if (url._replace(query="").geturl() != PLANNER_ENDPOINT or len(stops) < 2
                or params.get("start") != [stops[0]] or params.get("end") != [stops[-1]]
                or params.get("time") != [""]):
            raise ValueError(f"原始观测的查询 URL 与预期端点不一致: {case_id}")
        payload = (archive / filename).read_bytes()
        if hashlib.sha256(payload).hexdigest() != query["sha256"]:
            raise ValueError(f"原始观测 SHA-256 不匹配: {case_id}")
        observations.append({**query, **parse_route_response(payload, query["expectedLineCode"], stops)})

    return {
        "schema": "metromind.operator_route_observations.v1",
        "source": {key: value for key, value in metadata.items() if key != "queries"},
        "timingSemantics": TIMING_SEMANTICS,
        "observations": observations,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--xml", type=Path, default=DEFAULT_XML)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--collect-representative", action="store_true")
    modes.add_argument("--collect-full", action="store_true")
    args = parser.parse_args(argv)
    archive = args.archive or (FULL_ARCHIVE if args.collect_full else DEFAULT_ARCHIVE)
    try:
        if args.collect_representative:
            collect_archive(archive, args.xml, REPRESENTATIVE_CASES)
        if args.collect_full:
            collect_archive(archive, args.xml, full_route_cases(args.xml), full=True)
        document = read_archive(archive)
    except (OSError, ValueError, KeyError, ET.ParseError) as error:
        parser.error(str(error))
    print(json.dumps(document, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
