import hashlib
import json
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path
import pytest
from tools.data_pipeline.boundary_audit import RELEASE, OUT
from tools.data_pipeline.p0_refresh import digest, rows


def test_examples_and_evidence_schema():
    import jsonschema

    schema = json.loads(Path("contracts/schemas/boundary_audit.schema.json").read_bytes())
    validator = jsonschema.Draft202012Validator(schema)
    validator.check_schema(schema)
    summary = json.loads((OUT / "summary.json").read_bytes())
    validator.validate(summary)
    for change in (dict(changedMinutes=1), dict(restoredRuns=1), dict(productionPromotionAllowed=True)):
        assert not validator.is_valid({**summary, **change})
    by_id = {q["id"]: q for q in rows(OUT / "boundaries.jsonl")}
    for example in json.loads(Path("contracts/golden_tests/boundary_review.json").read_bytes()):
        assert all(by_id[example["id"]][k] == v for k, v in example.items())


@pytest.mark.skipif(not (RELEASE / "sqlite/beijing.sqlite").exists(), reason="local database")
def test_versioned_review_is_not_a_service():
    folder = RELEASE / "sqlite"
    m = json.loads((folder / "manifest.json").read_bytes())
    assert m["version"] == RELEASE.name
    assert m["database"]["sha256"] == digest(folder / "beijing.sqlite")
    with closing(
        sqlite3.connect((folder / "beijing.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        assert db.execute("select value from meta where key='version'").fetchone() == (RELEASE.name,)
        checks = db.execute("select kind,count(*) from station_audit group by kind")
        assert dict(checks) == {
            "boundaries": 142,
            "withheld": 24,
            "missing_panels": 46,
            "holiday_panels": 38,
        }
        assert db.execute(
            "select count(*) from station_audit where routing_eligible!=0"
        ).fetchone() == (0,)
        assert db.execute("select count(*) from transfers where walk_sec is null").fetchone() == (4,)
        assert db.execute("pragma integrity_check").fetchone() == ("ok",)


def test_delivery_pins_public_and_private_files():
    from tools.data_pipeline.boundary_delivery import LOCAL, REGISTER, ZIP, CONTENTS

    entries = rows(REGISTER)
    assert {q["path"] for q in entries} >= {p.as_posix() for p in OUT.glob("*") if p.is_file()}
    for entry in entries:
        p = Path(entry["path"])
        assert not p.is_absolute() and ".." not in p.parts and entry["sha256"] == digest(p)
        assert entry["bytes"] == p.stat().st_size and entry["licenseStatus"]
    urls = rows(LOCAL)
    assert len(urls) == len(CONTENTS) + 2
    assert all(not q["productionPromotionAllowed"] for q in urls)
    if ZIP.exists():
        with zipfile.ZipFile(ZIP) as z:
            assert set(z.namelist()) == CONTENTS and z.testzip() is None
            for key in CONTENTS:
                assert hashlib.sha256(z.read(key)).hexdigest() == digest(RELEASE / key)
        for q in urls:
            assert digest(Path(q["path"])) == q["sha256"]
