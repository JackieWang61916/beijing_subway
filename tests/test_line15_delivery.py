import zipfile
from pathlib import Path

from tools.data_pipeline.platform_evidence import RELEASE
from tools.data_pipeline.p0_refresh import digest, rows


def test_package_scope_rejects_other_builds_and_raw_inputs():
    from tools.data_pipeline.line15_delivery import FILES, APK

    assert {
        "assets/platform_evidence.json",
        "reports/acceptance.json",
        "reports/receipts.jsonl",
        "sqlite/beijing.sqlite",
        "directional_cutoff_changes.csv",
        "trial_change_paths.jsonl",
        APK,
    } <= FILES
    assert len([p for p in FILES if p.startswith("assets/")]) == 9
    assert not any(
        p.endswith((".jpg", ".json5", ".jks", ".keystore", "debug.apk")) or ".." in p for p in FILES
    )


def test_public_artifact_manifests_are_safe_and_current():
    from tools.data_pipeline.line15_delivery import LOCAL, PUBLIC, FILES, ZIP, APK

    records = rows(LOCAL)
    assert {r["path"] for r in records} == {(RELEASE / p).as_posix() for p in FILES} | {
        ZIP.as_posix(),
        ZIP.as_posix() + ".sha256",
    }
    assert all(
        r["status"] == "local_only_not_distributed" and r["productionPromotionAllowed"] is False
        for r in records
    )
    public = rows(PUBLIC)
    assert len(public) == len({r["path"] for r in public})
    assert {LOCAL.as_posix(), "data/sources/line15_2026-12-31/acceptance.json", "README.md"} <= {
        r["path"] for r in public
    }
    from tools.data_pipeline.platform_evidence import REPORTS

    assert {p.as_posix() for p in REPORTS.glob("*") if p.is_file()} <= {r["path"] for r in public}
    for r in public:
        p = Path(r["path"])
        assert (
            not p.is_absolute()
            and ".." not in p.parts
            and p.stat().st_size == r["bytes"]
            and digest(p) == r["sha256"]
        )
    if ZIP.is_file():
        for r in records:
            assert digest(Path(r["path"])) == r["sha256"]
        with zipfile.ZipFile(ZIP) as z:
            assert set(z.namelist()) == FILES and z.testzip() is None
