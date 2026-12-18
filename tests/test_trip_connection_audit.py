import pytest

from tools.data_pipeline.trip_connection_audit import analyze_departure_pair


def _event(minute, route="全程车", event_id=None):
    return {
        "eventId": event_id or str(minute),
        "departureMinute": minute,
        "departureTime": f"{minute // 60:02d}:{minute % 60:02d}",
        "routeNames": [route] if route else [],
        "routeMappingStatus": "default_route_inferred",
        "derivationStatus": "explicit",
    }


def test_schedule_alignment_uses_same_route_and_reports_gap_without_claiming_trip():
    result = analyze_departure_pair(
        [_event(360), _event(370)],
        [_event(363), _event(373)],
        120,
    )

    assert result["originEventCount"] == 2
    assert result["alignedEventCount"] == 2
    assert result["alignmentGapSeconds"]["min"] == 60
    assert result["alignmentGapSeconds"]["max"] == 60
    assert result["status"] == "schedule_alignment_candidates_not_trip_identity"
    assert result["samples"][0]["scheduleAlignmentGapSeconds"] == 60


def test_schedule_alignment_does_not_match_different_train_routes():
    result = analyze_departure_pair(
        [_event(360, "全程车")],
        [_event(363, "短线")],
        120,
    )

    assert result["alignedEventCount"] == 0
    assert result["originEventsWithoutRouteAssignment"] == 0
    assert result["originEventsWithoutLaterSameRouteDeparture"] == 0
    assert result["status"] == "no_route_compatible_schedule_alignment"


def test_schedule_alignment_counts_origin_events_without_route_assignment():
    result = analyze_departure_pair(
        [_event(360, None)],
        [_event(363)],
        120,
    )

    assert result["originEventsWithoutRouteAssignment"] == 1
    assert result["alignedEventCount"] == 0


def test_schedule_alignment_rejects_non_positive_run_time():
    with pytest.raises(ValueError):
        analyze_departure_pair([_event(360)], [_event(363)], 0)
