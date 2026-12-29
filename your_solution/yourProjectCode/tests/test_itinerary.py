"""Tests of the itinerary agent. The model is fake."""
import pytest

from conftest import ALL, all_facts, edit, made_up, official_errors, person
from trip_team.agents.base import CORRECTIONS
from trip_team.agents.itinerary import Itinerary, build_input, build_plan, choose_activities, free_days
from trip_team.agents.logistics import build_plan as build_bookings
from trip_team.llm import LLMError, is_closed
from trip_team.world import PACK, load_scenario, read_json

ROOMS = [{"hotel_id": "H-ETH-1", "room_type": "single", "traveler_ids": ["noa"]},
         {"hotel_id": "H-ETH-1", "room_type": "double", "traveler_ids": ["dana", "yael"]},
         {"hotel_id": "H-ETH-1", "room_type": "double", "traveler_ids": ["itai", "ran"]}]
GOOD = {"activities": [
            {"date": "2027-03-14", "activity_id": "A-ETH-06", "start": "12:30", "traveler_ids": ALL},
            {"date": "2027-03-14", "activity_id": "A-ETH-01", "start": "9:00", "traveler_ids": ["noa"]}],
        "tradeoffs": [{"traveler_id": "itai", "issue": "חיי לילה", "decision": "ויתור", "reason": "תקציב"}]}


def bookings(scenario_id: str = "s2") -> dict:
    choice = {"destination": "ETH", "outbound_id": "T-ETH-F1", "return_id": "T-ETH-R2", "rooms": ROOMS}
    return build_bookings(choice, load_scenario(scenario_id))


def schema_problems(value, schema: dict, path: str = "plan") -> list:
    """Check the parts of JSON Schema that the official schema uses: type, enum, required, properties, items."""
    types = {"object": dict, "array": list, "string": str, "number": (int, float)}
    if "type" in schema and not isinstance(value, types[schema["type"]]):
        return [f"{path}: not {schema['type']}"]
    found = [f"{path}: {value} not allowed"] if "enum" in schema and value not in schema["enum"] else []
    if isinstance(value, dict):
        found += [f"{path}: missing {key}" for key in schema.get("required", []) if key not in value]
        for key, part in schema.get("properties", {}).items():
            found += schema_problems(value[key], part, f"{path}.{key}") if key in value else []
    if isinstance(value, list):
        found += [problem for item in value for problem in schema_problems(item, schema.get("items", {}), path)]
    return found


# The days and the money that is left

@pytest.mark.parametrize("scenario_id, weekdays", [
    ("s1", ["ראשון", "שני", "שלישי", "רביעי", "חמישי"]),
    ("s2", ["חמישי", "שישי", "שבת", "ראשון", "שני"]),
    ("s3", ["ראשון", "שני", "שלישי", "רביעי", "חמישי"]),
    ("s4", ["ראשון", "שני", "שלישי", "רביעי", "חמישי"]),
])
def test_days_of_the_four_scenarios(scenario_id, weekdays):
    days = free_days(bookings(scenario_id), load_scenario(scenario_id))
    assert [day["weekday"] for day in days] == weekdays
    assert [day["full_day"] for day in days] == [False, True, True, True, False]
    assert (days[0]["from"], days[-1]["until"]) == ("08:55", "16:00")
    assert days[1]["from"] is days[1]["until"] is None


def test_open_activities_follow_shabbat_and_friday_hours():
    _, friday, saturday, *_ = free_days(bookings(), load_scenario("s2"))
    assert friday["open_activities"]["A-ETH-06"] == "12:00-15:00"
    assert set(saturday["open_activities"]) == {"A-ETH-01", "A-ETH-07", "A-ETH-10"}


@pytest.mark.parametrize("start, end, first, last", [
    ("2027-04-10", "2027-04-14", "שבת", "רביעי"),
    ("2027-04-07", "2027-04-10", "רביעי", "שבת"),
])
def test_an_invented_trip_that_touches_shabbat(start, end, first, last):
    scenario, plan = made_up([person("p1")], trip={"start_date": start, "end_date": end})
    days = free_days(plan, scenario)
    assert (days[0]["weekday"], days[-1]["weekday"]) == (first, last)
    # Athens: a 60 minute transfer, and 180 minutes at the airport.
    assert (days[0]["from"], days[-1]["until"]) == ("10:15", "15:30")


def test_the_money_that_is_left():
    given = build_input(bookings(), load_scenario("s2"))
    # Flights 2,800 and lodging 9,600 of 17,500. Ran: 560 + 1,800 of 3,200.
    assert given["group_budget_left"] == 5100
    assert {row["id"]: row["personal_money_left_after_bookings"] for row in given["travelers"]} == {
        "noa": None, "dana": None, "itai": None, "ran": 840, "yael": None}


# The agent

def test_the_choice_becomes_a_full_trip_plan(model):
    model(GOOD)
    scenario = load_scenario("s2")
    result = choose_activities(bookings(), scenario)
    assert result.output == GOOD
    plan = build_plan(bookings(), result.output, scenario)
    assert plan["days"][3]["items"] == [
        {"activity_id": "A-ETH-01", "start": "09:00", "end": "12:00", "traveler_ids": ["noa"]},
        {"activity_id": "A-ETH-06", "start": "12:30", "end": "14:00", "traveler_ids": ALL}]
    assert len(plan["days"]) == 5
    assert plan["budget"]["total"] == 12400 + 45 + 5 * 140
    assert plan["tradeoffs"] == GOOD["tradeoffs"]
    assert schema_problems(plan, read_json(PACK / "output-format" / "trip_plan.schema.json")) == []
    assert all_facts(plan, scenario) == [] == official_errors(plan, scenario)


@pytest.mark.parametrize("path, value, reason", [
    ("activities.0.activity_id", "A-XXX", "A-XXX"),
    ("activities.0.activity_id", "H-ETH-1", "Only an activity"),
    ("activities.0.activity_id", "A-ATH-01", "לא נמצא ביעד"),
    ("activities.0.date", "2027-03-20", "חורג מתאריכי הטיול"),
    ("activities.0.date", "מחר", "Not a date"),
    ("activities.0.start", "בצהריים", "Not a time"),
    ("activities.0.traveler_ids", ["bob"], "bob"),
    ("activities.0.traveler_ids", [], "traveler_ids"),
    ("tradeoffs.0.traveler_id", "bob", "bob"),
])
def test_an_activity_that_cannot_be_added_goes_back(model, path, value, reason):
    prompts = model(edit(GOOD, path, value), GOOD)
    result = choose_activities(bookings(), load_scenario("s2"))
    assert result.output == GOOD
    assert reason in result.corrections[0]
    assert reason in prompts[1]


def test_a_broken_rule_is_left_to_the_rules_checker(model):
    # The restaurant has no vegetarian food, and Itai is vegetarian.
    choice = edit(GOOD, "activities.0.activity_id", "A-ETH-05")
    model(choice)
    result = choose_activities(bookings(), load_scenario("s2"))
    assert result.output == choice and result.corrections == []


def test_it_gives_up_after_too_many_corrections(model):
    model(*[edit(GOOD, "activities.0.activity_id", "A-XXX")] * (CORRECTIONS + 1))
    with pytest.raises(LLMError, match="itinerary gave no valid answer"):
        choose_activities(bookings(), load_scenario("s2"))


def test_a_veto_round_carries_the_previous_answer(model):
    prompts = model(GOOD)
    choose_activities(bookings(), load_scenario("s2"), previous=GOOD, instruction="להחליף מסעדה")
    assert "להחליף מסעדה" in prompts[0] and "previous_answer" in prompts[0]


def test_the_agent_sees_only_its_part(model):
    prompts = model(GOOD)
    choose_activities(bookings(), load_scenario("s2"))
    assert "passport" not in prompts[0] and "A-ATH-01" not in prompts[0]
    assert "יציאה אחת ביום, 08:00" in prompts[0]
    assert is_closed(Itinerary.model_json_schema())
