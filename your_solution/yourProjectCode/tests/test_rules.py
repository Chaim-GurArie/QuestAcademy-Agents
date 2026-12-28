"""Tests of the rules checker's four tools. No model is called."""
import pytest

from conftest import (ALL, OPEN_WITHOUT_SATURDAY, TOOLS, all_facts, edit, facts, good_plan, made_up, official_errors,
                      person, saved_plans)
from trip_team.checks import check_access, check_budget, check_documents, check_schedule, check_structure
from trip_team.official import compute_cost
from trip_team.world import load_scenario


def test_saved_plans_that_passed_have_no_violations():
    plans = saved_plans()
    assert plans
    for run_id, scenario_id, plan in plans:
        scenario = load_scenario(scenario_id)
        for check in [check_structure, *TOOLS]:
            assert check(plan, scenario) == [], run_id


PLAN_BREAKS = [
    # check, path, new value, expected violation, start of the official error
    (check_schedule, "transport.0.date", "2027-03-13",
     ("transport_day", None, "T-ETH-F1", "sat", OPEN_WITHOUT_SATURDAY), "transport:"),
    (check_schedule, "transport.0.date", "2027-03-12",
     ("transport_date", None, "T-ETH-F1", "2027-03-12", "2027-03-11"), "transport:"),
    (check_schedule, "days.2.items.0.activity_id", "A-ETH-08",
     ("closed_day", None, "A-ETH-08", "sat", OPEN_WITHOUT_SATURDAY), "activity:"),
    (check_schedule, "days.3.items.1.end", "19:30",
     ("opening_hours", None, "A-ETH-04", "17:00-19:30", "17:00-19:00"), "activity:"),
    # On Friday this restaurant closes at 15:00 instead of 22:00.
    (check_schedule, "days.1.items", [{"activity_id": "A-ETH-06", "start": "14:00", "end": "15:30", "traveler_ids": ALL}],
     ("opening_hours", None, "A-ETH-06", "14:00-15:30", "12:00-15:00"), "activity:"),
    (check_schedule, "days.0.items.0.end", "13:00",
     ("duration", None, "A-ETH-06", 30, 90), "activity:"),
    (check_schedule, "transport.0.transport_id", "T-ETH-B1",
     ("before_arrival", "noa", "A-ETH-06", "12:30", "13:30"), "timing:"),
    (check_schedule, "transport.1.transport_id", "T-ETH-R1",
     ("after_departure", "noa", "A-ETH-06", "14:00", "09:00"), "timing:"),
    (check_schedule, "days.3.items.2.start", "18:30",
     ("overlap", "itai", "A-ETH-10", "18:30-23:30", "A-ETH-04 17:00-19:00"), "activity:"),
    # The official validator does not read the notes, so only our check finds this.
    (check_schedule, "days.1.items.0", {"activity_id": "A-ETH-02", "start": "08:30", "end": "13:30", "traveler_ids": ALL},
     ("fixed_departure", None, "A-ETH-02", "08:30", "08:00"), None),
    (check_access, "lodging.0.hotel_id", "H-ETH-3", ("steps", "dana", "H-ETH-3", 24, 10), "steps:"),
    (check_access, "days.1.items", [{"activity_id": "A-ETH-03", "start": "09:00", "end": "11:00", "traveler_ids": ALL}],
     ("steps", "dana", "A-ETH-03", 40, 10), "steps:"),
    (check_access, "days.0.items.0.activity_id", "A-ETH-05",
     ("vegetarian", "itai", "A-ETH-05", False, True), "dietary:"),
    (check_documents, "traveler_ids", ALL[:4], ("everyone_travels", "yael", None, False, True), "everyone_travels:"),
    (check_documents, "destination", "ATH", ("passport", "yael", None, "2027-05-20", "2027-06-15"), "passport:"),
    (check_documents, "destination", "LON", ("document", "noa", "DOC-UK-ETA", None, "DOC-UK-ETA"), "documents:"),
]


@pytest.mark.parametrize("check, path, value, expected, official", PLAN_BREAKS)
def test_a_broken_plan_is_caught(check, path, value, expected, official):
    scenario = load_scenario("s2")
    plan = edit(good_plan(), path, value)
    assert expected in facts(check(plan, scenario))
    errors = official_errors(plan, scenario)
    if official is None:
        assert errors == []
    else:
        assert any(error.startswith(official) for error in errors)


SCENARIO_BREAKS = [
    # The good plan costs 16,655, and Ran's part is 3,115.
    (check_budget, "group_budget_ils", 16654, ("group_budget", None, None, 16655, 16654), "budget"),
    (check_budget, "travelers.3.personal_budget_ils", 3000, ("personal_budget", "ran", None, 3115, 3000),
     "personal_budget"),
    (check_documents, "abroad_only", True, ("abroad_only", None, None, "ETH", "abroad"), "abroad_only"),
    (check_documents, "destinations_allowed", ["ATH"], ("destination", None, None, "ETH", ["ATH"]), None),
]


@pytest.mark.parametrize("check, path, value, expected, relax", SCENARIO_BREAKS)
def test_a_stricter_scenario_is_caught(check, path, value, expected, relax):
    scenario, plan = edit(load_scenario("s2"), path, value), good_plan()
    assert facts(check(plan, scenario)) == [expected]
    assert len(official_errors(plan, scenario)) == 1
    if relax:
        assert check(plan, scenario, relaxes=[relax]) == []


def test_relaxes_skips_only_its_own_rule():
    scenario = edit(edit(load_scenario("s2"), "group_budget_ils", 100), "abroad_only", True)
    plan = edit(good_plan(), "traveler_ids", ALL[:4])
    codes = {"budget": {"group_budget"}, "abroad_only": {"abroad_only"}, "everyone_travels": {"everyone_travels"},
             "passport": set()}
    everything = {v["code"] for check in TOOLS for v in check(plan, scenario)}
    assert everything == {"group_budget", "abroad_only", "everyone_travels"}
    for key, skipped in codes.items():
        assert {v["code"] for check in TOOLS for v in check(plan, scenario, [key])} == everything - skipped

    athens = edit(good_plan(), "destination", "ATH")
    assert check_documents(athens, load_scenario("s2"), ["passport"]) == []


def test_giving_up_the_group_budget_keeps_the_personal_caps():
    scenario = edit(edit(load_scenario("s2"), "group_budget_ils", 100), "travelers.3.personal_budget_ils", 3000)
    assert [v["code"] for v in check_budget(good_plan(), scenario, ["budget"])] == ["personal_budget"]
    assert check_budget(good_plan(), scenario, ["budget", "personal_budget"]) == []


def test_unknown_cost_and_unknown_rules_do_not_pass():
    scenario = load_scenario("s2")
    assert [v["code"] for v in check_budget({}, scenario, ["budget"])] == ["cost_unknown"]
    with pytest.raises(ValueError, match="dietary"):
        check_access(good_plan(), edit(scenario, "travelers.0.dietary", "vegan"))


def test_other_travelers_and_group_size():
    scenario, plan = made_up([person("p1"), person("p2"), person("p3")])
    assert all_facts(plan, scenario) == [] == official_errors(plan, scenario)


def test_two_vegetarians_and_a_cap_for_someone_else():
    scenario, plan = made_up([person("p1", dietary="vegetarian"), person("p2", personal_budget_ils=2000),
                              person("p3", dietary="vegetarian")])
    own = compute_cost(plan, scenario)["per_traveler"]["p2"]
    assert all_facts(plan, scenario) == [("personal_budget", "p2", None, own, 2000),
                                         ("vegetarian", "p1", "A-ATH-07", False, True),
                                         ("vegetarian", "p3", "A-ATH-07", False, True)]
    assert len(official_errors(plan, scenario)) == 3


def test_departure_on_saturday():
    scenario, plan = made_up([person("p1")], trip={"start_date": "2027-04-10", "end_date": "2027-04-14"})
    assert all_facts(plan, scenario) == [("transport_day", None, "T-ATH-F1", "sat", OPEN_WITHOUT_SATURDAY)]
    assert len(official_errors(plan, scenario)) == 1
