"""Tests of the facts sheet and the logistics agent. The model is fake."""
import pytest

from conftest import ALL, all_facts, edit, made_up, person
from trip_team.agents.base import CORRECTIONS
from trip_team.agents.logistics import Choice, NoLegalDestination, build_plan, choose_bookings
from trip_team.facts import cheapest_bookings, destination_facts, running_transport
from trip_team.llm import LLMError, is_closed
from trip_team.world import load_scenario

GOOD = {"destination": "ETH", "outbound_id": "T-ETH-F1", "return_id": "T-ETH-R2",
        "rooms": [{"hotel_id": "H-ETH-1", "room_type": "single", "traveler_ids": ["noa"]},
                  {"hotel_id": "H-ETH-2", "room_type": "double", "traveler_ids": ["dana", "yael"]},
                  {"hotel_id": "H-ETH-2", "room_type": "double", "traveler_ids": ["itai", "ran"]}],
        "reason": "נימוק"}


def summary(scenario: dict, relaxes: list = ()) -> dict:
    """Return destination -> (minimum cost, codes of the rules that block it)."""
    return {row["destination"]: (row["minimum_cost"], sorted({rule["code"] for rule in row["blocked_by"]}))
            for row in destination_facts(scenario, relaxes)}


# The facts sheet

@pytest.mark.parametrize("scenario_id, eilat, london", [
    ("s1", [], []),
    ("s2", [], ["group_budget", "personal_budget"]),
    ("s3", [], []),
    ("s4", ["abroad_only"], ["group_budget"]),
])
def test_facts_of_the_four_scenarios(scenario_id, eilat, london):
    assert summary(load_scenario(scenario_id)) == {
        "ETH": (6240, eilat), "ATH": (11205, ["passport"]), "LON": (21305, london)}


def test_relaxing_a_rule_unblocks_the_destination():
    assert summary(load_scenario("s4"), ["passport"])["ATH"] == (11205, [])


def test_facts_of_another_group():
    scenario, _ = made_up([person("p1"), person("p2"), person("p3")])
    # 3 x 1,300 tickets, 4 nights of a double (300) and a single (200), 3 x 5 days of local transport at 25.
    assert summary(scenario) == {"ATH": (6275, [])}
    assert all_facts(cheapest_bookings(scenario, "ATH"), scenario) == []


def test_a_cap_for_someone_else_blocks_the_destination():
    scenario, _ = made_up([person("p1"), person("p2", personal_budget_ils=1000)])
    assert summary(scenario)["ATH"][1] == ["personal_budget"]


def test_no_transport_on_the_first_day():
    scenario, _ = made_up([person("p1")], trip={"start_date": "2027-04-10", "end_date": "2027-04-14"})
    assert summary(scenario) == {"ATH": (None, ["no_bookings"])}


def test_transport_says_when_the_group_is_at_the_hotel():
    options = running_transport(load_scenario("s2"), "ETH")
    # Arrival plus a 30 minute transfer. The way back also needs 180 minutes for a flight, or 30 for a bus.
    assert {item["id"]: item["reach_hotel_at"] for item in options["outbound"]} == {
        "T-ETH-F1": "08:55", "T-ETH-B1": "13:30"}
    assert {item["id"]: item["leave_hotel_at"] for item in options["return"]} == {
        "T-ETH-R2": "16:00", "T-ETH-B2": "08:00"}


def test_an_option_that_another_one_beats_is_not_offered():
    offered = {city: {item["id"] for items in running_transport(load_scenario("s2"), city).values() for item in items}
               for city in ("ETH", "ATH", "LON")}
    # A later arrival at the same price, or an earlier way back that is not cheaper, is dropped.
    assert offered == {"ETH": {"T-ETH-F1", "T-ETH-B1", "T-ETH-R2", "T-ETH-B2"},
                       "ATH": {"T-ATH-F1", "T-ATH-R1", "T-ATH-R2"}, "LON": {"T-LON-F1", "T-LON-F2", "T-LON-R2"}}


def test_the_steps_limit_says_that_it_is_per_place(model):
    prompts = model(GOOD)
    choose_bookings(load_scenario("s2"))
    assert '"max_steps_per_place": 10' in prompts[0] and '"max_steps"' not in prompts[0]


# The agent

def test_the_choice_becomes_a_plan_that_can_be_booked(model):
    model(GOOD)
    scenario = load_scenario("s2")
    result = choose_bookings(scenario)
    assert result.output == GOOD
    plan = build_plan(result.output, scenario)
    assert all_facts(plan, scenario) == []
    assert [ticket["date"] for ticket in plan["transport"]] == ["2027-03-11", "2027-03-15"]
    # Tickets 2,800. Four nights of 600 + 700 + 700.
    assert plan["budget"]["total"] == 10800


@pytest.mark.parametrize("path, value, reason", [
    ("destination", "ATH", "לא מותר לפי דף העובדות"),
    ("outbound_id", "T-XXX", "לא קיים בנתונים"),
    ("outbound_id", "T-LON-F1", "לא נמצא ביעד"),
    ("outbound_id", "T-ETH-R1", "כרטיסי הלוך"),
    ("rooms.0.traveler_ids", [], "מיטות"),
    ("rooms.0.traveler_ids", ["noa", "ran"], "ומותר 1"),
    ("rooms.0.room_type", "suite", "אין חדר מסוג suite"),
])
def test_a_choice_that_cannot_be_booked_goes_back(model, path, value, reason):
    prompts = model(edit(GOOD, path, value), GOOD)
    result = choose_bookings(load_scenario("s2"))
    assert result.output == GOOD
    assert reason in result.corrections[0]
    assert reason in prompts[1]


def test_it_gives_up_after_too_many_corrections(model):
    model(*[edit(GOOD, "destination", "ATH")] * (CORRECTIONS + 1))
    with pytest.raises(LLMError, match="logistics gave no valid answer"):
        choose_bookings(load_scenario("s2"))


def test_no_legal_destination_does_not_ask_the_model(model):
    prompts = model()
    with pytest.raises(NoLegalDestination) as error:
        choose_bookings(load_scenario("s4"))
    assert prompts == []
    assert [row["legal"] for row in error.value.facts] == [False, False, False]


def test_a_veto_round_carries_the_previous_answer(model):
    prompts = model(GOOD, GOOD)
    choose_bookings(load_scenario("s2"))
    choose_bookings(load_scenario("s2"), previous=GOOD, instruction="להחליף מלון")
    assert "veto_instruction" not in prompts[0]
    assert "להחליף מלון" in prompts[1] and "previous_answer" in prompts[1]


def test_the_agent_sees_only_its_part(model):
    prompts = model(GOOD)
    choose_bookings(load_scenario("s2"))
    assert "passport_expires" not in prompts[0] and "A-ETH-01" not in prompts[0]
    assert "H-ETH-1" in prompts[0] and "H-LON-1" not in prompts[0]
    assert is_closed(Choice.model_json_schema())
    assert all(one in prompts[0] for one in ALL)
