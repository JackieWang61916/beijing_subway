from dataclasses import replace

import pytest

from tools.data_pipeline.service_day import Departure
from tools.data_pipeline.trip_chains import reconstruct_chains


def network():
    return {
        "stations": [{"name": s} for s in ("沙河", "巩华城", "朱辛庄", "生命科学园")],
        "train_routes": {
            "进城": {"全程车": {}, "回库": {"ends_with": "朱辛庄"}, "出库": {"starts_with": "朱辛庄"},
                   "晚始发": {"starts_with": "巩华城"}, "快车": {"skip": ["巩华城"]}},
            "出城": {"reversed": True, "全程车": {}},
        },
    }


def event(i, station, minute, *routes):
    return Departure(i, "CP", station, "进城", "工作日", minute, routes or ("全程车",))


def test_one_to_one_uses_the_entire_service_order_even_when_two_origins_target_one_departure():
    events = [event(1, "沙河", 467), event(2, "沙河", 471),
              event(3, "巩华城", 469), event(4, "巩华城", 474),
              event(5, "朱辛庄", 474), event(6, "朱辛庄", 478),
              event(7, "生命科学园", 479), event(8, "生命科学园", 481)]
    chains, issues = reconstruct_chains(network(), reversed(events))
    assert issues == []
    assert [[e.event_id for e in chain.events] for chain in chains] == [[1, 3, 5, 7], [2, 4, 6, 8]]
    assert chains[0].swappable_links == (False, False, True)
    assert len({e.event_id for chain in chains for e in chain.events}) == 8


def test_short_turn_does_not_join_another_train_starting_at_the_same_station():
    rows = [
        event(1, "沙河", 1437, "回库"), event(2, "巩华城", 1440, "回库"),
        event(3, "朱辛庄", 1445, "回库"), event(4, "朱辛庄", 1446, "出库"),
        event(5, "生命科学园", 1450, "出库"),
    ]
    chains, issues = reconstruct_chains(network(), rows)
    assert not issues
    assert {tuple(e.event_id for e in c.events) for c in chains} == {(1, 2, 3), (4, 5)}


def test_multilabel_route_requires_the_whole_signature_and_intersects_its_boundaries():
    rows = [event(1, "巩华城", 501, "回库", "晚始发"), event(2, "朱辛庄", 505, "晚始发", "回库")]
    chains, issues = reconstruct_chains(network(), rows)
    assert len(chains) == 1 and not issues
    chains, issues = reconstruct_chains(network(), [rows[0], replace(rows[1], routes=("回库",))])
    assert not chains
    assert len(issues) == 2


@pytest.mark.parametrize("change", [
    {"date_group": "双休日"}, {"direction": "出城"}, {"minute": 380}, {"station": "生命科学园"},
    {"routes": ("未知交路",)}, {"routes": ()},
])
def test_breaks_do_not_shift_later_ranks_or_splice_patterns(change):
    rows = [event(1, "沙河", 380, "回库"), event(2, "巩华城", 383, "回库"),
            event(3, "朱辛庄", 389, "回库")]
    rows[1] = replace(rows[1], **change)
    chains, issues = reconstruct_chains(network(), rows)
    assert not chains and issues


def test_skip_is_never_a_boarding_point_and_missing_stop_is_not_implicitly_skipped():
    events = [event(1, "沙河", 360, "快车"), event(2, "朱辛庄", 365, "快车"),
              event(3, "生命科学园", 369, "快车")]
    chains, issues = reconstruct_chains(network(), events)
    assert len(chains) == 1 and not issues
    assert [e.station for e in chains[0].events] == ["沙河", "朱辛庄", "生命科学园"]
    chains, issues = reconstruct_chains(network(), [replace(e, routes=("全程车",)) for e in events])
    assert not chains and issues[0]["reason"] == "unequal_station_counts"


def test_all_ambiguous_ordinals_are_withheld_when_one_station_lacks_a_departure():
    rows = [event(1, "沙河", 365, "回库"), event(2, "沙河", 380, "回库"),
            event(3, "巩华城", 383, "回库"), event(4, "朱辛庄", 371, "回库"),
            event(5, "朱辛庄", 390, "回库")]
    chains, issues = reconstruct_chains(network(), rows)
    assert chains == []
    assert issues[0]["stationCounts"] == {"沙河": 2, "巩华城": 1, "朱辛庄": 2}


def test_duplicate_ids_are_rejected_and_overlapping_time_order_is_quarantined():
    rows = [event(1, "朱辛庄", 411, "出库"), event(2, "生命科学园", 413, "出库")]
    with pytest.raises(ValueError):
        reconstruct_chains(network(), rows + rows)
    chains, issues = reconstruct_chains(
        network(), rows + [event(3, "朱辛庄", 411, "出库"), event(4, "生命科学园", 414, "出库")]
    )
    assert not chains and issues[0]["reason"] == "duplicate_departure_minute"


def test_explicit_station_dwell_may_reject_a_backwards_connection():
    data = network()
    data["train_routes"]["进城"]["出库"]["stopping_times"] = {"生命科学园": 4}
    rows = [event(1, "朱辛庄", 411, "出库"), event(2, "生命科学园", 413, "出库")]
    chains, issues = reconstruct_chains(data, rows)
    assert not chains and issues[0]["reason"] == "non_increasing_time"


def test_unresolved_minute_quarantines_only_the_affected_run_without_renumbering():
    rows = [event(1, "朱辛庄", 411, "出库"), event(2, "生命科学园", 411, "出库"),
            event(3, "朱辛庄", 417, "出库"), event(4, "生命科学园", 421, "出库")]
    chains, issues = reconstruct_chains(network(), rows)
    assert [chain.ordinal for chain in chains] == [2]
    assert issues[0]["fromEventId"] == 1 and issues[0]["toEventId"] == 2


def test_pass_times_are_preserved_but_never_offered_as_alighting_times():
    data = network()
    data["train_routes"]["进城"]["快车"]["skip_timetable"] = True
    rows = [event(i, st, 360 + i, "快车") for i, st in enumerate(
        ("沙河", "巩华城", "朱辛庄", "生命科学园"), 1)]
    chains, issues = reconstruct_chains(data, rows)
    assert not issues
    assert chains[0].pass_through == frozenset({"巩华城"})
    assert [e.event_id for e in chains[0].events] == [1, 2, 3, 4]
