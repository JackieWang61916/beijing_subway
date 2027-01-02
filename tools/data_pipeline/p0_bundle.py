"""Bundle frozen research assets and checked station references without rewriting V11."""

import json
from pathlib import Path

from .line9_weekend import ASSET, reference_view
from .line10_loop import ASSET as LOOP_ASSET, RAW, line10_view
from .p0_refresh import DATE, digest, encode
from .transfer_profile import ASSET as TRANSFER_ASSET, validate_reference
from .departure_review import ASSET as DEPARTURE_ASSET, apply_reference
from .minute_review import ASSET as MINUTE_ASSET, apply_minutes
from .platform_evidence import ASSET as PLATFORM, apply_evidence


def release(assets, output, ref, *, loop_reference=None, transfer_reference=None, departure_reference=None,
            minute_reference=None,platform_evidence=None):
    """Ship the three frozen assets unchanged with the independently checked supplements."""
    import tempfile
    import shutil
    from .build_candidate_sqlite_release import build
    from .network_timetable_audit import audit_documents
    from .sync_p0_bundle import ASSET_NAMES

    if output.exists():
        raise FileExistsError(f"请指定新的发布目录 {output}")
    base = json.loads((assets / "network_timetable.json").read_bytes())
    if digest(assets / "network_timetable.json") != ref["baseTimetableSha256"]:
        raise ValueError("时刻底表字节发生改变")
    graph = json.loads((assets / "beijing_route_candidate.json").read_bytes())
    if loop_reference is not None:
        active = line10_view(base, loop_reference, station_reference=ref)
        version = "beijing-p0-2026-12-29-line10"
    else:
        active = reference_view(base, ref)
        version = "beijing-p0-2026-12-27-line9"
    if transfer_reference is not None:
        if loop_reference is None:
            raise ValueError("本次网络包需要 10 号线补充表")
        validate_reference(base, transfer_reference)
        version = "beijing-p0-2026-12-29-network"
    if departure_reference is not None:
        if transfer_reference is None:
            raise ValueError("缺少本版配套换乘表")
        active = apply_reference(base, departure_reference, active)
        version = "beijing-p0-2026-12-29-13-airport"
    if minute_reference is not None:
        if departure_reference is None:
            raise ValueError("全网分钟复核需要上版发车补充表")
        active = apply_minutes(active, minute_reference)
        version = "beijing-p0-2026-12-31-minutes"
    if platform_evidence is not None:
        if minute_reference is None or platform_evidence["graphSha256"] != digest(assets/"beijing_route_candidate.json"):
            raise ValueError("站位证据与先前站图、线网版本不匹配")
        active=apply_evidence(active,platform_evidence)
        version="beijing-p0-2026-12-31-line15"
    audit = audit_documents(graph, active)
    if audit["candidateStatus"] != "structurally_valid_withheld_evidence":
        raise ValueError(audit["structuralErrors"][:3] or audit["eventIntegrity"])
    audit["stationReference"] = dict(
        asset=ASSET,
        scope="L9_weekend_only",
        baseTimetableSha256=ref["baseTimetableSha256"],
        timePrecision="minute",
        terminalTimes="estimates",
        affectedWarnings=sum(
            len(r["firstEventIds"])
            for r in base["boardingGaps"]
            if r["lineId"] == "L9" and r["dateGroup"] == "双休日"
        ),
        remainingWarnings=sum(len(r["firstEventIds"]) for r in active["boardingGaps"]),
    )
    if loop_reference is not None:
        audit["loopReference"] = dict(
            asset=LOOP_ASSET,
            scope="L10_station_posters",
            checkedOn=loop_reference["asOf"],
            baseTimetableSha256=loop_reference["baseTimetableSha256"],
            timePrecision="minute",
            loopContinuity="inferred",
            candidateMinuteChanges=1,
            terminalConflicts=len(loop_reference["terminalConflicts"]),
            boundaryIssues=len(loop_reference["boundaryIssues"]),
        )
    if transfer_reference is not None:
        audit["transferReference"] = dict(
            asset=TRANSFER_ASSET,
            measured=False,
            defaultEnabled=False,
            adjustedEdges=len(transfer_reference["entries"]),
            checkedOn=transfer_reference["asOf"],
        )
    if departure_reference is not None:
        decisions = [e for q in departure_reference["stations"] for e in q["decisions"]]
        used = sum(e["disposition"] == "use_departure" for e in decisions)
        audit["departureReference"] = dict(
            asset=DEPARTURE_ASSET,
            checkedOn=departure_reference["asOf"],
            timePrecision="minute",
            correctedBoardings=used,
            unresolved=len(decisions) - used,
            baseTimetableSha256=departure_reference["baseTimetableSha256"],
            outboundTerminalChanged=False,
        )
    if minute_reference is not None:
        audit["minuteReference"] = dict(
            asset=MINUTE_ASSET, checkedOn=minute_reference["asOf"], timePrecision="minute",
            baseTimetableSha256=minute_reference["baseTimetableSha256"], serviceMonth=None,
            correctedBoardings=sum(e["disposition"]=="use_departure"
                                   for s in minute_reference["stations"] for e in s["decisions"]),
            retainedWarnings=sum(len(r["firstEventIds"]) for r in active["boardingGaps"] if r["lineId"]=="L13"),
            additionalCautions=sum(len(r["firstEventIds"]) for r in minute_reference["additionalCautions"]),
            restrictedTailEvent=minute_reference["turnback"]["firstEventId"],
            restoredThroughServices=len(minute_reference["connections"]),
            throughServices=len(active["throughServices"]),
            walkingSecondsConfirmed=False, physicalTripIdentity="not_proven",
        )
    if platform_evidence is not None:
        audit["platformEvidence"]=dict(
            asset=PLATFORM,checkedOn=platform_evidence["asOf"],timePrecision="minute",
            reviewedBoardings=sum(len(s["events"]) for s in platform_evidence["scopes"]),
            westboundFirstWarnings=len(platform_evidence["firstBoundaries"]),retimedBoardings=0,
            walkMeasured=False,trialDefaultEnabled=False,
            trialDirections=len(platform_evidence["walkTrial"]["directionEstimates"]))
    output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        folder = Path(tmp) / "publish"
        target = folder / "assets"
        target.mkdir(parents=True)
        for name in ASSET_NAMES:
            shutil.copyfile(assets / name, target / name)
        (target / ASSET).write_bytes(encode(ref))
        if loop_reference is not None:
            (target / LOOP_ASSET).write_bytes(encode(loop_reference))
        if transfer_reference is not None:
            (target / TRANSFER_ASSET).write_bytes(encode(transfer_reference))
        if departure_reference is not None:
            (target / DEPARTURE_ASSET).write_bytes(encode(departure_reference))
        if minute_reference is not None:
            (target / MINUTE_ASSET).write_bytes(encode(minute_reference))
        if platform_evidence is not None:
            (target/PLATFORM).write_bytes(encode(platform_evidence))
        build(
            target / ASSET_NAMES[0],
            target / ASSET_NAMES[2],
            folder / "sqlite",
            version,
            schematic_path=target / ASSET_NAMES[1],
            station_reference_path=target / ASSET,
            loop_reference_path=target / LOOP_ASSET if loop_reference is not None else None,
            transfer_reference_path=target / TRANSFER_ASSET if transfer_reference is not None else None,
            departure_reference_path=target / DEPARTURE_ASSET if departure_reference is not None else None,
            minute_reference_path=target / MINUTE_ASSET if minute_reference is not None else None,
            platform_evidence_path=target / PLATFORM if platform_evidence is not None else None,
        )
        (folder / "audit.json").write_bytes(encode(audit))
        records = {
            p.relative_to(folder).as_posix(): dict(sha256=digest(p), sizeBytes=p.stat().st_size)
            for p in sorted(folder.rglob("*"))
            if p.is_file()
        }
        (folder / "bundle.json").write_bytes(
            encode(
                dict(
                    files=records,
                    asOf=minute_reference["asOf"] if minute_reference is not None else loop_reference["asOf"] if loop_reference is not None else DATE,
                    baseAsOf=base["baseAsOf"],
                    productionPromotionAllowed=False,
                    routingEligible=False,
                )
            )
        )
        folder.rename(output)
    return audit


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, default=Path("apps/mobile/assets"))
    parser.add_argument("--reference", type=Path, default=RAW / LOOP_ASSET)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--transfers", type=Path)
    parser.add_argument("--departures", type=Path)
    parser.add_argument("--minutes", type=Path)
    parser.add_argument("--platform-evidence", type=Path)
    args = parser.parse_args()
    report = release(
        args.assets,
        args.output,
        json.loads((args.assets / ASSET).read_bytes()),
        loop_reference=json.loads(args.reference.read_bytes()),
        transfer_reference=json.loads(args.transfers.read_bytes()) if args.transfers else None,
        departure_reference=json.loads(args.departures.read_bytes()) if args.departures else None,
        minute_reference=json.loads(args.minutes.read_bytes()) if args.minutes else None,
        platform_evidence=json.loads(args.platform_evidence.read_bytes()) if args.platform_evidence else None,
    )
    print(report["candidateStatus"], report.get("platformEvidence") or report.get("minuteReference") or report.get("departureReference") or report["loopReference"])
