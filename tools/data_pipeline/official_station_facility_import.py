"""Normalize official station facility and exit rows with provenance fields."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
from typing import Any

REQUIRED = {
    "lineName",
    "stationName",
    "kind",
    "type",
    "detail",
    "sourceUrl",
    "sourceUpdatedAt",
    "verificationStatus",
}


def parse_facility_csv(path: str | Path) -> list[dict[str, Any]]:
    source = Path(path)
    with source.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        headers = set(reader.fieldnames or ())
        missing = sorted(REQUIRED - headers)
        if missing:
            raise ValueError(f"设施/出口 CSV 缺少字段: {', '.join(missing)}")
        records: list[dict[str, Any]] = []
        seen: set[tuple[str, str, str, str]] = set()
        for row_index, row in enumerate(reader, start=2):
            values = {key: (row.get(key) or "").strip() for key in REQUIRED}
            if any(not values[key] for key in REQUIRED):
                raise ValueError(f"CSV 第 {row_index} 行存在空字段")
            if values["kind"] not in {"facility", "exit"}:
                raise ValueError(f"CSV 第 {row_index} 行 kind 无效: {values['kind']}")
            key = (values["lineName"], values["stationName"], values["kind"], values["type"])
            if key in seen:
                raise ValueError(f"CSV 第 {row_index} 行重复记录: {key}")
            seen.add(key)
            records.append({**values, "sourceRowIndex": row_index})
    return records


def build_candidate(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    records = parse_facility_csv(source)
    return {
        "schema": "metromind.official_station_facility_candidates.v1",
        "sourceFile": source.name,
        "sourceSha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "recordCount": len(records),
        "records": records,
        "routingEligible": False,
        "productionPromotionAllowed": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    args.output.write_text(
        json.dumps(build_candidate(args.input), ensure_ascii=False, indent=2) + "\n",
        encoding="utf8",
        newline="\n",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
