"""Tests of the structure check. No model is called."""
import pytest

from conftest import ALL, edit, facts, good_plan, official_errors
from trip_team.checks import check_structure
from trip_team.world import load_scenario

PLAN_BREAKS = [
    # path, new value, expected violation, start of the official error
    ("destination", "XXX", ("unknown_id", None, None, "XXX", ["ETH", "ATH", "LON"]), "destination:"),
    ("transport.0.transport_id", "T-XXX", ("unknown_id", None, None, "T-XXX", None), "transport:"),
    ("days.0.items.0.activity_id", "A-ATH-02",
     ("other_destination", None, "A-ATH-02", "ATH", "ETH"), "activity:"),
    ("days.0.items.0.traveler_ids", ["bob"],
     ("unknown_traveler", None, "A-ETH-06", "bob", ALL), "activity:"),
    # A return ticket instead of the outbound one.
    ("transport.0.transport_id", "T-ETH-R1", ("outbound_ticket", "noa", None, 0, 1), "transport:"),
    ("transport.1.traveler_ids", ALL[1:], ("return_ticket", "noa", None, 0, 1), "transport:"),
    ("lodging.0.rooms.0.traveler_ids", [], ("bed", "noa", None, 0, 1), "lodging:"),
    ("lodging.0.check_out", "2027-03-14", ("bed", "noa", None, 0, 1), "lodging:"),
    ("lodging.0.rooms.0.room_type", "suite",
     ("room_type", None, "H-ETH-1", "suite", ["single", "double"]), "lodging:"),
    ("lodging.0.rooms.1.room_type", "single", ("room_capacity", None, "H-ETH-1", 2, 1), "lodging:"),
    ("lodging.0.check_in", "soon", ("bad_date", None, "H-ETH-1", "soon", "YYYY-MM-DD"), "lodging:"),
    ("days.0.items.0.start", "noon", ("bad_time", None, "A-ETH-06", "noon", "HH:MM"), "activity:"),
    ("days.0.date", "2027-03-10",
     ("outside_trip", None, None, "2027-03-10 - 2027-03-10", "2027-03-11 - 2027-03-15"), "days:"),
]


@pytest.mark.parametrize("path, value, expected, official", PLAN_BREAKS)
def test_a_broken_plan_is_caught(path, value, expected, official):
    scenario = load_scenario("s2")
    plan = edit(good_plan(), path, value)
    assert expected in facts(check_structure(plan, scenario))
    assert any(error.startswith(official) for error in official_errors(plan, scenario))


@pytest.mark.parametrize("plan", [None, [], {}, {"destination": ["ETH"], "transport": "none", "days": [None, 3]},
                                  {"destination": "ETH", "lodging": [{"hotel_id": {}, "rooms": [{"room_type": []}]}],
                                   "days": [{"date": 5, "items": [{"traveler_ids": "noa"}]}]}])
def test_structure_check_survives_broken_plans(plan):
    assert check_structure(plan, load_scenario("s2"))
