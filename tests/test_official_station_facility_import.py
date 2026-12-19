from pathlib import Path

import pytest

from tools.data_pipeline.official_station_facility_import import (
    build_candidate,
    parse_facility_csv,
)


def test_facility_import_preserves_source_and_rejects_duplicates(tmp_path: Path):
    source = tmp_path / "official.csv"
    source.write_text(
        "lineName,stationName,kind,type,detail,sourceUrl,sourceUpdatedAt,verificationStatus\n"
        "1号线,复兴门,facility,toilet,东站厅付费区,https://example.test,2026-12,manual_verified\n"
        "1号线,复兴门,exit,A,复兴门外大街,https://example.test,2026-12,manual_verified\n",
        encoding="utf8",
    )
    records = parse_facility_csv(source)
    assert records[0]["sourceRowIndex"] == 2
    assert records[1]["kind"] == "exit"
    candidate = build_candidate(source)
    assert candidate["schema"] == "metromind.official_station_facility_candidates.v1"
    assert candidate["routingEligible"] is False

    duplicate = tmp_path / "duplicate.csv"
    duplicate.write_text(source.read_text(encoding="utf8") +
                         "1号线,复兴门,exit,A,另一个描述,https://example.test,2026-12,manual_verified\n",
                         encoding="utf8")
    with pytest.raises(ValueError, match="重复记录"):
        parse_facility_csv(duplicate)
