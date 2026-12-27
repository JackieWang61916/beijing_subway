"""Compare two local timetable candidate packages without promoting either one."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


def _digest(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def _pattern_key(pattern: dict[str, Any]) -> str:
    return "|".join(str(pattern.get(key, "")) for key in ("lineId", "direction", "dateGroup"))


def _walk_key(walk: dict[str, Any]) -> str:
    return "|".join(str(walk.get(key, "")) for key in ("fromNode", "toNode"))


def diff_documents(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    def grouped(document):
        groups = {}
        for pattern in document.get("patterns", []):
            groups.setdefault(_pattern_key(pattern), []).append(_digest(pattern))
        return {k: _digest(sorted(values)) for k, values in groups.items()}

    before_patterns, after_patterns = grouped(before), grouped(after)
    before_walks = {_walk_key(item): _digest(item) for item in before.get("walks", [])}
    after_walks = {_walk_key(item): _digest(item) for item in after.get("walks", [])}

    def changes(left: dict[str, str], right: dict[str, str]) -> dict[str, list[str]]:
        return {
            "added": sorted(set(right) - set(left)),
            "removed": sorted(set(left) - set(right)),
            "changed": sorted(key for key in set(left) & set(right) if left[key] != right[key]),
        }

    return {
        "schema": "metromind.network_data_diff.v1",
        "beforeSchema": before.get("schema"),
        "afterSchema": after.get("schema"),
        "patterns": {
            "before": len(before.get("patterns", [])),
            "after": len(after.get("patterns", [])),
            **changes(before_patterns, after_patterns),
        },
        "walks": {
            "before": len(before_walks),
            "after": len(after_walks),
            **changes(before_walks, after_walks),
        },
        "withheld": {
            "before": before.get("withheld", {}),
            "after": after.get("withheld", {}),
        },
        "promotionChanged": (
            before.get("productionPromotionAllowed") != after.get("productionPromotionAllowed")
            or before.get("routingEligible") != after.get("routingEligible")
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    result = diff_documents(
        json.loads(args.before.read_text(encoding="utf8")),
        json.loads(args.after.read_text(encoding="utf8")),
    )
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf8", newline="\n")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
