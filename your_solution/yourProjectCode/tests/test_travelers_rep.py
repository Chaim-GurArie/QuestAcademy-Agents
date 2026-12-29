"""Tests of the travelers' representative. The model is fake."""
import json

import pytest

from conftest import ALL, edit, good_plan, made_up, person
from trip_team.agents.base import CORRECTIONS, ROUNDS
from trip_team.facts import quiet_hotels
from trip_team.agents.travelers_rep import Review, build_input, review_plan, traveler_facts
from trip_team.llm import LLMError, is_closed
from trip_team.official import compute_cost
from trip_team.world import load_scenario

SCENARIO = load_scenario("s2")
MEAL = "A-ATH-06"  # A tavern with 5 steps and vegetarian food


def row(one: str, wish: str = "not_relevant", correct: bool = True, problem=None, fix=None) -> dict:
    return {"traveler_id": one, "wish_met": wish, "explanations_correct": correct,
            "wrong_explanation": None if correct else "tradeoffs",
            "problem": problem, "fixable": bool(fix), "suggested_fix": fix}


def trip(visits: list, *travelers: dict) -> tuple:
    """Return a made-up scenario, Sunday 4 April to Thursday, and its plan. A visit is (day, activity, travelers)."""
    scenario, plan = made_up(list(travelers))
    days = {}
    for day, activity, ids in visits:
        days.setdefault(f"2027-04-{day:02d}", []).append(
            {"activity_id": activity, "start": "12:00", "end": "13:30", "traveler_ids": ids})
    plan["days"] = [{"date": day, "items": items} for day, items in days.items()]
    return scenario, {**plan, "tradeoffs": [], "budget": {"total": 0}}


def fair_trip(wishes: list) -> tuple:
    """Return a trip in which both travelers have a meal every full day."""
    return trip([(day, MEAL, ["p1", "p2"]) for day in (5, 6, 7)], person("p1", wishes=wishes), person("p2"))


# The computed facts

def test_facts_of_each_traveler():
    visits = [(5, "A-ATH-04", ["p1", "p2"]), (6, "A-ATH-04", ["p1"]), (6, MEAL, ["p1", "p2"]), (7, MEAL, ["p1", "p2"])]
    scenario, plan = trip(visits, person("p1", personal_budget_ils=9000), person("p2"))
    first, second = traveler_facts(plan, scenario)
    assert (first["activity_count"], second["activity_count"]) == (4, 3)
    assert first["done_three_times_or_more_except_meals"] == {}
    assert first["full_days_without_meal"] == [{"date": "2027-04-05", "meal_possible": True}]
    assert first["personal_money_left"] == 9000 - first["spent"] and second["personal_money_left"] is None
    assert "A-ATH-03" in first["activities_not_done_yet"] and "A-ATH-04" not in first["activities_not_done_yet"]
    assert not first["forgotten"] and not second["forgotten"]


def test_an_empty_full_day_means_forgotten():
    visits = [(day, MEAL, ["p1", "p2"]) for day in (5, 6)] + [(7, MEAL, ["p1"])]
    first, second = traveler_facts(*reversed(trip(visits, person("p1"), person("p2"))))
    assert not first["forgotten"]
    assert second["empty_full_days"] == [{"date": "2027-04-07", "something_possible": True}] and second["forgotten"]


def test_under_half_of_the_busiest_means_forgotten():
    visits = [(day, item, ["p1"]) for day in (5, 6, 7) for item in (MEAL, "A-ATH-04", "A-ATH-08")]
    visits += [(day, MEAL, ["p2"]) for day in (5, 6, 7)]
    first, second = traveler_facts(*reversed(trip(visits, person("p1"), person("p2"))))
    assert not first["forgotten"]
    assert second["under_half_of_busiest"] and second["empty_full_days"] == [] and second["forgotten"]


def test_only_the_third_time_counts_as_a_repetition():
    visits = [(day, "A-ATH-04", ["p1"] if day == 7 else ["p1", "p2"]) for day in (5, 6, 7)]
    first, second = traveler_facts(*reversed(trip(visits, person("p1"), person("p2"))))
    assert first["done_three_times_or_more_except_meals"] == {"A-ATH-04": 3}
    assert second["done_three_times_or_more_except_meals"] == {}


def test_an_empty_last_day_is_a_fact_only_if_something_fits():
    late, early = good_plan(), edit(good_plan(), "transport.1.transport_id", "T-ETH-R1")
    for plan in (late, early):
        plan["transport"][0]["transport_id"], plan["days"] = "T-ETH-F1", []
    late["transport"][1]["transport_id"] = "T-ETH-R2"
    [first, last] = traveler_facts(late, SCENARIO)[0]["empty_first_or_last_day"]
    assert (first["from"], last["until"]) == ("08:55", "16:00")
    [only] = traveler_facts(early, SCENARIO)[0]["empty_first_or_last_day"]  # Leaves at 09:00, before anything ends.
    assert only["until"] is None


def test_a_first_or_last_day_without_a_meal_is_a_fact_only_if_a_meal_fits():
    plan = {**good_plan(), "days": []}
    plan["transport"][0]["transport_id"], plan["transport"][1]["transport_id"] = "T-ETH-F1", "T-ETH-R2"
    noa, *_ = traveler_facts(plan, SCENARIO)
    assert [day["date"] for day in noa["first_or_last_day_without_meal"]] == ["2027-03-11", "2027-03-15"]
    plan["days"] = [{"date": "2027-03-11", "items": [
        {"activity_id": "A-ETH-06", "start": "13:00", "end": "14:30", "traveler_ids": ["noa"]}]}]
    noa, dana, *_ = traveler_facts(plan, SCENARIO)
    assert [len(one["first_or_last_day_without_meal"]) for one in (noa, dana)] == [1, 2]


def test_something_without_the_money_for_it_is_not_possible():
    visits = [(day, MEAL, ["p1", "p2"]) for day in (5, 6)] + [(7, MEAL, ["p1"])]
    scenario, plan = trip(visits, person("p1"), person("p2", max_steps=9))  # The free activity has 14 steps.
    spent = traveler_facts(plan, scenario)[1]["spent"]
    scenario["travelers"][1]["personal_budget_ils"] = spent + 1
    second = traveler_facts(plan, scenario)[1]
    assert second["empty_full_days"] == [{"date": "2027-04-07", "something_possible": False}]
    assert not second["forgotten"]


def test_no_restaurant_is_open_on_shabbat_in_eilat():
    for fact in traveler_facts({**good_plan(), "days": []}, SCENARIO):
        possible = {day["date"]: day["meal_possible"] for day in fact["full_days_without_meal"]}
        assert possible == {"2027-03-12": True, "2027-03-13": False, "2027-03-14": True}


def test_what_is_possible_depends_on_the_traveler():
    noa, dana, *_ = traveler_facts({**good_plan(), "days": []}, SCENARIO)
    assert set(noa["activities_not_done_yet"]) - set(dana["activities_not_done_yet"]) == {"A-ETH-03"}  # 40 steps


# The verdict

def test_a_fair_plan_is_approved(model):
    model({"travelers": [row("p1", "yes"), row("p2")]})
    scenario, plan = fair_trip(["אוכל טוב"])
    result = review_plan(plan, scenario, "סיבה", 1)
    assert result.output["verdict"] == "approve" and result.output["vetoed_for"] == []
    assert result.corrections == []


@pytest.mark.parametrize("changes, first, last", [
    ({"wish": "no", "problem": "אין טבע", "fix": "להוסיף גבעה"}, "veto", "approve"),
    ({"wish": "yes", "correct": False, "problem": "הסכום שגוי", "fix": "לתקן את הסכום"}, "veto", "veto"),
    ({"wish": "no", "problem": "אין אפשרות כזאת ביעד"}, "approve", "approve"),
])
def test_the_verdict_follows_the_rows_and_the_round(model, changes, first, last):
    answer = {"travelers": [row("p1", **changes), row("p2")]}
    model(answer, answer)
    scenario, plan = fair_trip(["טבע"])
    assert review_plan(plan, scenario, "סיבה", 1).output["verdict"] == first
    result = review_plan(plan, scenario, "סיבה", ROUNDS)
    assert result.output["verdict"] == last
    assert result.output["vetoed_for"] == (["p1"] if last == "veto" else [])


def test_a_forgotten_traveler_is_a_veto_in_the_last_round_too(model):
    scenario, plan = trip([(day, MEAL, ["p1"]) for day in (5, 6, 7)], person("p1"), person("p2"))
    model({"travelers": [row("p1"), row("p2", problem="נשכח", fix="לצרף לארוחות")]})
    assert review_plan(plan, scenario, "סיבה", ROUNDS).output["vetoed_for"] == ["p2"]


@pytest.mark.parametrize("rows, reason", [
    ([row("p1", "yes")], "שורה אחת"),
    ([row("p1", "yes"), row("p1", "yes")], "שורה אחת"),
    ([row("p1", "yes"), row("p2"), row("bob")], "שורה אחת"),
    ([row("p1"), row("p2")], "not_relevant"),
    ([row("p1", "yes"), row("p2", "yes")], "not_relevant"),
    ([row("p1", "no"), row("p2")], "חסר problem"),
    ([row("p1", "yes", correct=False), row("p2")], "חסר problem"),
    ([row("p1", "yes", correct=False, problem="שגוי"), row("p2")], "תמיד אפשר לתקן"),
    ([row("p1", "yes", fix="לתקן"), row("p2")], "חסר problem"),
    ([{**row("p1", "no", problem="אין טבע"), "fixable": True}, row("p2")], "suggested_fix"),
    ([{**row("p1", "no", problem="אין טבע"), "suggested_fix": "להוסיף"}, row("p2")], "suggested_fix"),
])
def test_rows_that_contradict_themselves_go_back(model, rows, reason):
    prompts = model({"travelers": rows}, {"travelers": [row("p1", "yes"), row("p2")]})
    scenario, plan = fair_trip(["טבע"])
    result = review_plan(plan, scenario, "סיבה", 1)
    assert reason in result.corrections[0] and result.corrections[0] in prompts[1]


def test_a_forgotten_traveler_cannot_be_ignored(model):
    scenario, plan = trip([(day, MEAL, ["p1"]) for day in (5, 6, 7)], person("p1"), person("p2"))
    model(*[{"travelers": [row("p1"), row("p2")]}] * (CORRECTIONS + 1))
    with pytest.raises(LLMError, match="forgotten"):
        review_plan(plan, scenario, "סיבה", 1)


def test_an_empty_day_with_something_possible_can_be_fixed(model):
    scenario, plan = trip([(day, MEAL, ["p1"]) for day in (5, 6, 7)], person("p1"), person("p2"))
    model({"travelers": [row("p1"), row("p2", problem="יום ריק")]},
          {"travelers": [row("p1"), row("p2", problem="יום ריק", fix="לצרף לארוחות")]})
    result = review_plan(plan, scenario, "סיבה", 1)
    assert "fixable" in result.corrections[0] and result.output["vetoed_for"] == ["p2"]


# What the agent sees

def test_passports_appear_only_if_an_explanation_mentions_them():
    plan = {**good_plan(), "tradeoffs": []}
    without = json.dumps(build_input(plan, SCENARIO, "זול ושקט", 1), ensure_ascii=False)
    assert "דרכון" not in without and "passport" not in without
    given = build_input(plan, SCENARIO, "לאתונה חסר תוקף בדרכון של יעל", 1)
    athens = next(fact for fact in given["destination_facts"] if fact["destination"] == "ATH")
    assert any("הדרכון של יעל" in message for message in athens["blocked_by"])
    assert "passport_expires" not in json.dumps(given)


def test_the_agent_gets_the_explanations_and_the_round():
    plan = edit(good_plan(), "tradeoffs", [
        {"traveler_id": "itai", "issue": "חיי לילה", "decision": "ויתור", "reason": "תקציב"}])
    given = build_input(plan, SCENARIO, "זול ושקט", 2)
    assert given["round"] == 2
    assert given["explanations"]["logistics_reason"]["text"] == "זול ושקט"
    assert given["explanations"]["tradeoffs"] == plan["tradeoffs"]
    assert [fact["id"] for fact in given["travelers"]] == ALL
    assert is_closed(Review.model_json_schema())


def test_the_sums_of_the_logistics_reason_are_from_before_the_activities():
    plan = good_plan()
    money = build_input(plan, SCENARIO, "זול", 1)["explanations"]["logistics_reason"][
        "money_before_activities_were_chosen"]
    assert money["total"] == compute_cost({**plan, "days": []}, SCENARIO)["total"]
    assert money["group_budget_left"] == 17500 - money["total"]
    assert money["personal_money_left"] == {"ran": 3200 - money["spent"]["ran"]}


def test_a_quiet_hotel_is_judged_for_each_traveler_alone():
    noa, dana = SCENARIO["travelers"][:2]
    assert quiet_hotels("LON", noa) == ["H-LON-2"] and quiet_hotels("LON", dana) == []  # Dana cannot climb 18 steps.
