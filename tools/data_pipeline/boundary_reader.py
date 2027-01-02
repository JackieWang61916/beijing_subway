"""Build the local HTML pages and ScreenBench screens from the same verified lookups."""

from pathlib import Path
from base64 import b64encode
import argparse
import gzip
import re
import shutil
from . import p0_matrix_report as matrix
from .boundary_audit import BASE, OUT, WORK, RELEASE, DATE, verify
from .line15_lookup import assemble
from .minute_sources import load
from .p0_refresh import digest, encode, rows

DESIGN = Path("design/components")
SCENES = {
    "departures": "逐站发车",
    "first-last": "首末班对照",
    "cutoffs": "末班接续",
    "walk": "换乘时间",
}


def attach(columns, edges, gaps):
    by_key = {(q["node"], q["direction"], q["group"]): q for q in columns}
    if len(by_key) != len(columns):
        raise ValueError("站位重复")
    for item in edges + gaps:
        c = by_key.get((item["node"], item["direction"], item["dateGroup"]))
        if not c or c["station"] != item["station"]:
            raise ValueError("证据与站位不符")
        if "day" not in item:
            if c["sourceKeys"] or c.get("missing") or item["boardingCount"] != len(c["times"]):
                raise ValueError("缺图标记越界")
            c["missing"] = True
            continue
        day = str(item["day"])
        limits = c.setdefault("boundaries", {})
        if (
            day in limits
            or item["day"] not in c["days"]
            or item["poster"]
            and item["poster"] not in c["sourceKeys"]
            or any(
                item["candidate" + k] != c["times"][i][0]
                or c["times"][i][1] not in item[k.lower() + "Events"]
                for k, i in (("First", 0), ("Last", -1))
            )
        ):
            raise ValueError("日期组、来源图或首末事件错误")
        limits[day] = {
            k: item[k]
            for k in ("officialFirst", "officialLast", "postedFirst", "postedLast", "decision", "id")
        }


def scenarios(work=WORK):
    from .network_route_quality import certify as compare

    for label, trial in (("estimates", False), ("directional", True)):
        compare(BASE / "assets", work / label, BASE, directional_trial=trial, report_dir=work / "cert")


def certify(root=RELEASE, work=WORK):
    """Reject a different clock, a partially covered comparison or a stale matrix."""
    summary = verify()
    if load(root / "sqlite/manifest.json")["inputs"] != summary["assetSha256"] or any(
        digest(root / "assets" / name) != v for name, v in summary["assetSha256"].items()
    ):
        raise ValueError("新数据包与重放输入不同")
    combos = set()
    checks = 0
    files = {}
    for directory, meta, table, mode in [
        ("all-pairs", "all_station_cutoffs", "latest_departures", None),
        ("estimates", "estimated_cutoffs", "transfer_cutoff_changes", "estimates"),
        ("directional", "directional_cutoffs", "directional_cutoff_changes", "directional"),
    ]:
        src = work / directory
        cert = (work / "cert" if mode else src) / (meta + ".json")
        values = load(cert)
        csv = src / (table + ".csv")
        if (
            values != load(BASE / cert.name)
            or values["mismatches"]
            or values["productionPromotionAllowed"]
            or digest(csv) != values["csvSha256"]
            or digest(BASE / csv.name) != digest(csv)
        ):
            raise ValueError(f"末班边界发生变化 {meta}")
        for row in values["rows"]:
            pair = mode or row["scenario"], row["day"]
            if pair in combos or row["checks"] != 2 * 440 * 439:
                raise ValueError("日期组或站对不完整")
            checks += row["checks"]
            combos.add(pair)
        files[cert.name] = cert
        files[csv.name] = csv
    if combos != {
        (mode, d)
        for mode in ("standard", "cautious", "margin", "slow_walk", "estimates", "directional")
        for d in (1, 5, 6, 7)
    }:
        raise ValueError("末班测试缺少场景")
    for p in files.values():
        shutil.copyfile(p, root / p.name)
    result = dict(
        checkedOn=DATE,
        dateGroups=[1, 5, 6, 7],
        modeCount=6,
        orderedPairs=440 * 439,
        cutoffChecks=checks,
        mismatches=0,
        changedDatePairs=0,
        productionPromotionAllowed=False,
        reference=BASE.name,
        inputSha256=summary["assetSha256"],
        proof={k: digest(v) for k, v in files.items()},
    )
    (OUT / "checks.json").write_bytes(encode(result))
    return result


def publication(data, root):
    from .official_crosscheck import published_boundaries

    evidence = {q["key"]: q for q in rows(OUT / "receipts.jsonl")}
    for k in ("official/getTimeinfos.json", "moa/bounds-26.html"):
        if digest(WORK / "raw" / k) != evidence[k]["sha256"]:
            raise ValueError("首末班汇总已变更")
    refs = published_boundaries(load(WORK / "raw/official/getTimeinfos.json")["data"])
    sunday = (WORK / "raw/moa/bounds-26.html").read_text("utf8")
    if "大兴机场站末班车时间延长至23:30、大兴新城站（开往草桥方向）末班车时间延长至23:42" not in sunday:
        raise ValueError("机场周日末班发生变化")
    published = {}
    for c in data["columns"]:
        key = c["lineId"], c["station"], c["direction"]
        if key not in refs:
            if c["lineId"] != "YZ-T1":
                raise ValueError(key)
            continue
        q = refs[key]
        for day in (1, 5, 6, 7):
            if day not in c["days"]:
                continue
            first, last, full = q["officialFirst"], q["officialLast"], q["officialFullLast"]
            if day == 7 and key[0] == "DAE" and key[2] == "进城":
                last = full = {"大兴机场": 1410, "大兴新城": 1422}[key[1]]
            conflict = c.get("boundaries", {}).get(str(day))
            expected = (
                (conflict["officialFirst"], conflict["officialLast"])
                if conflict
                else (c["times"][0][0], c["times"][-1][0])
            )
            if expected != (first, last):
                raise ValueError((key, day, expected, first, last))
            published["|".join((*key, str(day)))] = [
                first,
                last,
                full,
                q["fullTo"],
                [list(pair) for pair in q["short"]],
            ]
    if len(published) != 4168:
        raise ValueError("缺少有上车位置的首末班对照")
    palette = {
        l["lineName"]: f'#{int(l["sourceAttributes"]["lc"],16):06x}'
        for l in load(root / "assets/official_operator_map.json")["lines"]
    }
    data.update(
        published=published,
        colors={i: palette[label.replace("/", "")] for i, label in data["labels"].items()},
    )


def prepare(root):
    summary = verify()
    if any(digest(root / "assets" / k) != v for k, v in summary["assetSha256"].items()):
        raise ValueError("查询资料版本不同")
    data = assemble(root / "assets")
    attach(data["columns"], rows(OUT / "boundaries.jsonl"), rows(OUT / "missing_panels.jsonl"))
    publication(data, root)
    base = load(root / "all_station_cutoffs.json")
    m = matrix.build_lookup(root / "latest_departures.csv", base)
    for key, csv, cert in [
        ("estimates", "transfer_cutoff_changes", "estimated_cutoffs"),
        ("trial", "directional_cutoff_changes", "directional_cutoffs"),
    ]:
        m[key] = matrix.add_estimates(m, root / (csv + ".csv"), load(root / (cert + ".json")), base)
    m["walking"] = matrix.walk_lookup(m, rows(BASE / "walking_sensitivity.jsonl"))
    m["scoped"] = matrix.trial_lookup(
        m, load(BASE / "directional_samples.json"), rows(BASE / "trial_change_paths.jsonl")
    )
    return dict(asOf=DATE, departures=data, matrix=m)


def render(root=RELEASE):
    data = prepare(root)
    blob = b64encode(gzip.compress(encode(data), compresslevel=7, mtime=0)).decode("ascii")
    source = f'<script type="application/octet-stream" id="mm-lookup-data">{blob}</script>\n'
    (DESIGN / "metro-review-data.html").write_text(source, encoding="utf8", newline="\n")
    component = (DESIGN / "metro-lookup.html").read_text("utf8")
    for scene, name in (("departures", "departures"), ("cutoffs", "last_train")):
        html = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>MetroMind · {SCENES[scene]}</title><style>body{{margin:0;background:#edf1f7}}#metro{{min-height:100dvh}}</style></head>
<body><main id="metro" data-scene="{scene}">正在打开离线查询…</main>{source}{component}</body></html>"""
        (root / (name + ".html")).write_text(html, encoding="utf8", newline="\n")


def restore(page, target=DESIGN / "metro-review-data.html"):
    """Recover only the local data payload, never execute the HTML."""
    from .boundary_delivery import LOCAL

    (expected,) = [
        q["sha256"] for q in rows(LOCAL) if q["path"] == (RELEASE / "departures.html").as_posix()
    ]
    if digest(page) != expected:
        raise ValueError("逐站发车页面与本轮清单不符")
    (data,) = re.findall(
        r'<script type="application/octet-stream" id="mm-lookup-data">([A-Za-z0-9+/=]+)</script>',
        page.read_text("utf8"),
    )
    target.write_text(
        f'<script type="application/octet-stream" id="mm-lookup-data">{data}</script>\n',
        encoding="utf8",
        newline="\n",
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--certify", action="store_true")
    mode.add_argument("--scenarios", action="store_true")
    mode.add_argument("--restore", type=Path)
    args = cli.parse_args()
    if args.restore:
        restore(args.restore)
    elif args.scenarios:
        scenarios()
    elif args.certify:
        print(certify()["cutoffChecks"])
    else:
        render()
