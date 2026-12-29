"""Tests of the experiment's code. No model is called."""
import sys

import pytest

from conftest import ALL
from evaluation import baselines, blind, checkers, run, tables
from evaluation.metrics import measure, measure_trip
from trip_team.flow import broken_rules
from trip_team.llm import LLMError, Usage
from trip_team.world import load_scenario, read_json

S3 = load_scenario("s3")
ROOMS = [("noa", "dana"), ("itai", "ran"), ("yael",)]


def answer(*visits: tuple, city: str = "ETH") -> dict:
    """Return an answer of the single agent with facts, for one trip to Eilat."""
    rooms = [{"hotel_id": "H-ETH-1", "room_type": "double" if len(row) > 1 else "single", "traveler_ids": list(row)} for row in ROOMS]
    return {"question_for_human": None, "trips": [{
        "destination": city, "outbound_id": "T-ETH-F1", "return_id": "T-ETH-R2", "rooms": rooms, "reason": "שקט", "tradeoffs": [],
        "activities": [{"date": day, "activity_id": item, "start": start, "traveler_ids": ALL} for day, item, start in visits]}]}


MEALS = [(f"2027-03-{day}", "A-ETH-06", "13:00") for day in range(21, 26)]


def test_code_checks_send_the_answer_back_and_keep_the_best(model):
    prompts = model(answer(), answer(*MEALS), answer(*MEALS))
    plan, usage = baselines.run_facts(S3, rounds=3)
    assert len(plan["days"][1]["items"]) == 1 and usage.output_tokens in (2, 3)
    assert "אין תוכנית ב-2027-03-22" in prompts[1]


def test_one_round_has_no_feedback(model):
    model(answer())
    plan, _ = baselines.run_facts(S3)
    assert all(not day["items"] for day in plan["days"])
    model(answer(city="LONDON"))
    with pytest.raises(LLMError, match="no valid answer"):
        baselines.run_facts(S3)


def test_an_infeasible_scenario_asks_for_the_teams_alternatives():
    trips, problems = baselines.trips_to_plan(load_scenario("s4"))
    assert [(one.scenario["destinations_allowed"], one.relaxes) for one in trips] == [
        (["LON"], ["budget"]), (["ETH"], ["abroad_only"]), (["ATH"], ["everyone_travels"])]
    assert len(problems) >= 3


def test_metrics_count_what_is_missing():
    plan = read_json(checkers.FOLDER / "base" / "s3.json")
    row = {"plan": plan, "scenario": "s3", "calls": 1, "input_tokens": 1, "output_tokens": 1, "seconds": 9, "slept": True}
    good = measure(row)
    assert (good["errors"], good["empty_days"], good["missed_meals"], good["wishes_unmet"]) == (0, 0, 0, 0)
    assert good["seconds"] is None  # The computer slept, so the time means nothing.
    bad = measure({**row, "plan": checkers.without(plan, "yael", "2027-03-23", False)})
    assert bad["empty_days"] == 1 and bad["missed_meals"] == 1
    assert measure({**row, "plan": None}) is None
    assert measure({**row, "plan": {"status": "infeasible"}})["status_wrong"] == 1


@pytest.mark.parametrize("name", checkers.BASES)
def test_each_injected_fault_is_the_only_one(name):
    trip = baselines.Trip(load_scenario(name))
    for case, (plan, reason, guilty, source) in checkers.rep_cases(name).items():
        broken, missing = baselines.code_findings(plan, trip)
        assert not broken and {line.split(":")[0] for line in missing} == ({guilty} if guilty else set())
        assert ("clean" in case) == (guilty is None and source is None)
    for case, (plan, scenario) in checkers.rule_cases(name).items():
        assert len(broken_rules(plan, scenario, [])) == (0 if case == "clean" else 1)


def test_a_finished_run_is_saved_and_a_technical_failure_stays_open(tmp_path, monkeypatch):
    monkeypatch.setattr(run, "RUNS", tmp_path)
    monkeypatch.setitem(run.CONDITIONS, "single", lambda scenario: ({"status": "feasible"}, Usage(5, 1)))
    run.run_cell("single", "s2", 1)
    assert read_json(tmp_path / "single/s2/1.json")["outcome"] == "plan"

    def down(scenario):
        raise LLMError("503 overloaded")
    monkeypatch.setitem(run.CONDITIONS, "single", down)
    run.run_cell("single", "s2", 2)
    assert not (tmp_path / "single/s2/2.json").exists() and len(list((tmp_path / "single/s2").glob("2-interrupted*"))) == 1


def test_the_tables_in_the_documents_match_the_saved_runs(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["tables", "--check"])
    tables.main()


def test_a_plan_without_the_last_day_leaves_everyone_without_a_plan_on_it():
    plan = baselines.assemble(*baselines.trips_to_plan(S3), S3, baselines.Answer(**answer(("2027-03-22", "A-ETH-06", "13:00"))))
    plan["days"] = [day for day in plan["days"] if day["date"] != S3["trip"]["end_date"]]
    assert measure_trip(plan, S3, [])["last_day_unused"] == 5


def test_labels_are_shuffled_only_inside_a_scenario():
    apart = {"s2": [0, 0, 0], "s3": [0, 0, 0]}, {"s2": [9, 9, 9], "s3": [9, 9, 9]}
    assert tables.p_value(*apart) < 0.02 and tables.compare(*apart)[0] == "2 / 0 / 0"
    # The scenarios differ, the methods do not.
    assert tables.p_value({"s2": [0, 0], "s3": [9, 9]}, {"s2": [0, 0], "s3": [9, 9]}) == 1


def test_the_judge_does_not_see_the_sentences_of_the_code():
    trip = {"tradeoffs": [{"traveler_id": "noa", "issue": "א", "decision": "נשאר כך בתוכנית", "reason": "אחרי 3 סבבים אין הסכמה בצוות"}]}
    found = blind.explanations({"question_for_human": "מה עושים?"}, [trip])
    assert list(found) == ["trip1-1", "question"] and "בצוות" not in found["trip1-1"]
