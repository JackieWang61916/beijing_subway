"""The public evidence is sufficient to reconstruct and check the two supplements."""

import json
import hashlib
from pathlib import Path

from tools.data_pipeline.line10_loop import CHECKS, ASSET, FLAGS, CHANGE
from tools.data_pipeline.transfer_profile import ASSET as WALK_ASSET, REPORTS, FLAGS as PROFILE_FLAGS
from tools.data_pipeline.p0_refresh import encode, rows


def supplements():
    summary = json.loads((CHECKS / "summary.json").read_bytes())
    loop = dict(
        **FLAGS,
        baseTimetableSha256=summary["baseTimetableSha256"],
        receiptsSha256=summary["receiptsSha256"],
        change=CHANGE,
        terminalConflicts=rows(CHECKS / "terminal_conflicts.jsonl"),
        boundaryIssues=rows(CHECKS / "boundary_issues.jsonl"),
    )
    estimates = dict(
        **PROFILE_FLAGS,
        baseTimetableSha256=summary["baseTimetableSha256"],
        entries=rows(REPORTS / "transfer_estimates.jsonl"),
    )
    return {ASSET: loop, WALK_ASSET: estimates}


def test_public_supplement_digests_and_qualification():
    docs = supplements()
    digests = json.loads((REPORTS / "route_quality.json").read_bytes())
    matrix = json.loads(Path("contracts/golden_tests/last_train_reachability_matrix.json").read_bytes())
    for name, ref in docs.items():
        schema = json.loads(Path("contracts/schemas", name.replace(".json", ".schema.json")).read_bytes())
        assert set(schema["required"]) == set(ref)
        assert schema["properties"]["schema"]["const"] == ref["schema"]
        assert schema["additionalProperties"] is False
        assert schema["properties"]["productionPromotionAllowed"]["const"] is False
        sha = hashlib.sha256(encode(ref)).hexdigest()
        expected = matrix["loopReferenceSha256"] if name == ASSET else digests["transferReferenceSha256"]
        assert expected == sha
        local = Path("apps/mobile/assets") / name
        if local.exists():
            assert encode(ref) == local.read_bytes()
    assert (
        "loopReferenceSha256"
        in json.loads(Path("contracts/schemas/last_train_reachability_matrix.schema.json").read_bytes())[
            "properties"
        ]
    )


def test_full_json_schema_validation_if_installed():
    import pytest

    validator = pytest.importorskip("jsonschema").Draft202012Validator
    docs = supplements()
    docs["last_train_reachability_matrix.json"] = json.loads(
        Path("contracts/golden_tests/last_train_reachability_matrix.json").read_bytes()
    )
    for name, ref in docs.items():
        schema = json.loads(Path("contracts/schemas", name.replace(".json", ".schema.json")).read_bytes())
        validator.check_schema(schema)
        check = validator(schema)
        check.validate(ref)
        assert not check.is_valid({**ref, "productionPromotionAllowed": True})
