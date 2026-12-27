"""Tests of apply_change. No model is called."""
import copy

import pytest

from conftest import ALL, TOOLS, edit, good_plan
from trip_team.checks import apply_change, check_access, check_structure
from trip_team.world import load_scenario


def test_a_swap_clears_the_violation_and_keeps_the_original():
    scenario = load_scenario("s2")
    plan = edit(good_plan(), "days.0.items.0.activity_id", "A-ETH-05")
    before = copy.deepcopy(plan)
    assert [v["code"] for v in check_access(plan, scenario)] == ["vegetarian"]

    fixed = apply_change(plan, {"remove": "A-ETH-05", "add": "A-ETH-06"})
    assert plan == before
    for check in [check_structure, *TOOLS]:
        assert check(fixed, scenario) == []
    assert fixed["days"][0]["items"] == good_plan()["days"][0]["items"]


def test_a_change_can_move_only_some_travelers():
    plan = apply_change(good_plan(), {"remove": "A-ETH-07", "traveler_ids": ["ran"]})
    assert plan["days"][2]["items"][1]["traveler_ids"] == ["itai"]

    plan = apply_change(good_plan(), {"remove": "H-ETH-1", "add": "H-ETH-2", "traveler_ids": ["itai", "ran"]})
    assert [(stay["hotel_id"], len(stay["rooms"])) for stay in plan["lodging"]] == [("H-ETH-1", 2), ("H-ETH-2", 1)]
    assert check_structure(plan, load_scenario("s2")) == []


def test_added_activity_gets_its_end_and_a_ticket_swap_keeps_the_rest():
    plan = apply_change(good_plan(), {"add": "A-ETH-01", "date": "2027-03-15", "start": "09:00", "traveler_ids": ["noa"]})
    assert plan["days"][4]["items"][0] == {"activity_id": "A-ETH-01", "start": "09:00", "end": "12:00",
                                          "traveler_ids": ["noa"]}
    plan = apply_change(good_plan(), {"remove": "T-ETH-F1", "add": "T-ETH-B1"})
    assert {"transport_id": "T-ETH-B1", "date": "2027-03-11", "traveler_ids": ALL} in plan["transport"]
    assert len(plan["transport"]) == 2


@pytest.mark.parametrize("change, reason", [
    ({}, "needs remove, add"),
    ({"remove": "A-XXX"}, "Unknown id"),
    ({"remove": "A-ETH-03"}, "matches 0 places"),
    ({"remove": "A-ETH-06"}, "matches 2 places"),
    ({"remove": "A-ETH-01", "add": "T-ETH-F1"}, "same kind"),
    ({"add": "A-ETH-01", "date": "2027-03-14"}, "give start, traveler_ids"),
    ({"remove": "H-ETH-1"}, "only be swapped"),
    ({"remove": "H-ETH-1", "add": "H-ETH-2", "traveler_ids": ["itai"]}, "split a room"),
])
def test_an_impossible_change_says_why(change, reason):
    with pytest.raises(ValueError, match=reason):
        apply_change(good_plan(), change)
