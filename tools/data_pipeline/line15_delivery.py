"""Ship a local research bundle, publishing only digests and sanitized audit records."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from .line15_acceptance import AUDITS, public_gate
from .line15_sources import FILES as EVIDENCE
from .minute_delivery import ASSETS as BASE, build_archive, catalog as baseline_catalog, _entry
from .minute_sources import _jsonl, load
from .p0_refresh import digest
from .platform_evidence import ASSET, PIN, REPORTS, RELEASE

APK = "MetroMind-0.3.3-p0-line15-arm64.apk"
ZIP = RELEASE.parent / "MetroMind-Beijing-P0-Line15-20261231.zip"
LOCAL = REPORTS.parent / "line15_package_manifest_2026-12-31.jsonl"
PUBLIC = REPORTS.parent / "source_manifest_2026-12-31-line15.jsonl"
ASSETS = BASE | {ASSET}
AT_ROOT = {
    "directional_samples.json",
    "trial_change_paths.jsonl",
    "walking_sensitivity.jsonl",
    "impact.json",
    "route_quality.json",
    "directional_cutoffs.json",
    "estimated_cutoffs.json",
    "all_station_cutoffs.json",
}
PROOF = (set(EVIDENCE.values()) | set(AUDITS) | {"acceptance.json"}) - AT_ROOT
FILES = (
    {
        "README.md",
        "credits.txt",
        "audit.json",
        "bundle.json",
        APK,
        APK + ".sha256",
        "sqlite/manifest.json",
        "sqlite/beijing.sqlite",
        "event_decisions.csv",
        "walking_comparison.csv",
        "departures.html",
        "last_train.html",
        "latest_departures.csv",
        "transfer_cutoff_changes.csv",
        "changed_cutoffs.csv",
        "directional_cutoff_changes.csv",
    }
    | AT_ROOT
    | {"assets/" + p for p in ASSETS}
    | {"reports/" + p for p in PROOF}
)


def validate(root):
    public_gate()
    manifest = load(root / "sqlite/manifest.json")
    if set(manifest["inputs"]) != ASSETS or manifest["inputs"][ASSET] != PIN:
        raise ValueError("SQLite 清单没有绑定全部站位资料")
    with closing(
        sqlite3.connect((root / "sqlite/beijing.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        for table, asset in [
            ("platform_evidence", ASSET),
            ("timetable_package", "network_timetable.json"),
        ]:
            [(text,)] = db.execute(f"select payload_json from {table}").fetchall()
            if json.loads(text) != load(root / "assets" / asset):
                raise ValueError(f"数据库内容与输入不一致 {asset}")
    for name in AT_ROOT:
        if digest(root / name) != digest(REPORTS / name):
            raise ValueError(f"核验文件版本不同 {name}")
    for name, report in [
        ("latest_departures", "all_station_cutoffs"),
        ("transfer_cutoff_changes", "estimated_cutoffs"),
        ("directional_cutoff_changes", "directional_cutoffs"),
    ]:
        if digest(root / (name + ".csv")) != load(root / (report + ".json"))["csvSha256"]:
            raise ValueError(f"末班表与摘要不一致 {name}")


def catalog():
    baseline_catalog()
    paths = {
        LOCAL,
        Path("README.md"),
        Path("apps/mobile/README.md"),
        Path("apps/mobile/assets/credits.txt"),
        Path("contracts/golden_tests/line15_and_transfers.json"),
        Path("contracts/schemas/platform_evidence.schema.json"),
        Path("contracts/golden_tests/last_train_reachability_matrix.json"),
        Path("contracts/schemas/last_train_reachability_matrix.schema.json"),
        Path("creativelog/2026-12-31-line15.md"),
    }
    paths.update(
        REPORTS.parent / name
        for name in [
            "sources.yaml",
            "licenses.yaml",
            "field_mapping.md",
            "network_timetable_review_queue.jsonl",
            "network_timetable_review_queue.md",
            "network_transfer_review_queue.jsonl",
            "last_train_reachability_matrix.md",
        ]
    )
    paths.update(
        REPORTS / name for name in (PROOF | AT_ROOT | {"README.md", "default_cutoff_changes.jsonl"})
    )
    paths.update(Path("docs/screenshots").glob("line15-*.png"))
    PUBLIC.write_bytes(
        _jsonl(
            dict(
                **_entry(p),
                licenseStatus=(
                    "project_generated_app_screenshot"
                    if p.suffix == ".png"
                    else "project_review_summary_underlying_data_rights_pending"
                ),
            )
            for p in sorted(paths, key=lambda v: v.as_posix())
        )
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--catalog-only", action="store_true")
    if not cli.parse_args().catalog_only:
        validate(RELEASE)
        build_archive(RELEASE, ASSETS, APK, FILES, REPORTS, PROOF, ZIP, LOCAL)
    catalog()
