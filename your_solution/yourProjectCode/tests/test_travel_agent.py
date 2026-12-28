"""Tests of the travel agent's decisions. The model is fake."""
import pytest

from trip_team.agents.travel_agent import PROMPT, DisputeQuestion, Orders, Question, ask_about_dispute, ask_human, route_veto
from trip_team.llm import is_closed
from trip_team.prompts import load_prompt
from trip_team.world import REPO

ORDER = {"send_to": "itinerary", "instruction": "להחליף את A-ETH-05 במסעדה צמחונית"}
TO_LOGISTICS = {"send_to": "logistics", "instruction": "לתקן את הנימוק"}
FALSE_REASON = {"wrong_explanation": "logistics_reason"}
ALTERNATIVES = [{"number": 1, "total": 21305}, {"number": 2, "total": 9000}, {"number": 3, "total": 8000}]
QUESTION = {"alternatives": [1, 2], "question_for_human": "לונדון ב-21,305 או אילת ב-9,000?"}


def ask():
    return ask_human(["אין יעד מותר"], ALTERNATIVES, {"start_date": "2027-03-07"})


def test_a_veto_is_routed(model):
    prompts = model({"orders": [ORDER]})
    result = route_veto("rules_checker", [{"message": "לא צמחוני"}], {"round": 2})
    assert result.output == {"orders": [ORDER]} and result.corrections == []
    assert "לא צמחוני" in prompts[0] and "who_can_fix" in prompts[0]


@pytest.mark.parametrize("instruction, reason", [(" ", "חסרה הוראה"), ("לעבור ל-H-ETH-9", "H-ETH-9")])
def test_a_wrong_order_goes_back(model, instruction, reason):
    model({"orders": [{**ORDER, "instruction": instruction}]}, {"orders": [ORDER]})
    assert reason in route_veto("rules_checker", [], {}).corrections[0]


def test_only_the_writer_of_an_explanation_can_fix_it(model):
    model({"orders": [ORDER]}, {"orders": [TO_LOGISTICS, ORDER]}, {"orders": [TO_LOGISTICS]})
    result = route_veto("travelers_rep", [FALSE_REASON], {})
    assert result.output == {"orders": [TO_LOGISTICS]}
    assert "רק logistics" in result.corrections[0] and "אין מה לשלוח" in result.corrections[1]


@pytest.mark.parametrize("wrong", [[], [ORDER, ORDER], [ORDER]])
def test_a_mixed_veto_goes_to_both_agents(model, wrong):
    model({"orders": wrong}, {"orders": [TO_LOGISTICS, ORDER]})
    result = route_veto("travelers_rep", [FALSE_REASON, {"wrong_explanation": None}], {})
    assert result.output == {"orders": [TO_LOGISTICS, ORDER]} and len(result.corrections) == 1


def test_the_writer_is_checked_in_every_answer(model):
    model({"orders": [ORDER]}, {"orders": [ORDER]}, {"orders": [TO_LOGISTICS]})
    result = route_veto("travelers_rep", [FALSE_REASON], {})
    assert result.output == {"orders": [TO_LOGISTICS]} and len(result.corrections) == 2


@pytest.mark.parametrize("wrong", ["לאשר כך", "לאשר? לתקן?", "לאשר עלות של 9,999?", "לאשר את A-ETH-99?"])
def test_the_question_about_a_dispute(model, wrong):
    good = {"question_for_human": "לאשר ב-18,595 או לתקן קודם?"}
    prompts = model({"question_for_human": wrong}, good)
    plan = {"destination": "ETH", "days": [], "budget": {"total": 18595}, "tradeoffs": []}
    result = ask_about_dispute("אין הסכמה", [{"problem": "חזרה שלישית"}], plan)
    assert result.output == good and len(result.corrections) == 1
    assert "חזרה שלישית" in prompts[0] and "choices" in prompts[0]


def test_the_question_for_the_human(model):
    model(QUESTION)
    assert ask().output == QUESTION


@pytest.mark.parametrize("change, reason", [
    ({"alternatives": [1]}, "לפחות 2"),
    ({"alternatives": [1, 1]}, "לפחות 2"),
    ({"alternatives": [1, 4]}, "לפחות 2"),
    ({"question_for_human": "לונדון או אילת"}, "שאלה אחת"),
    ({"question_for_human": "לונדון? אילת?"}, "שאלה אחת"),
    ({"question_for_human": "לונדון ב-20,000?"}, "20000"),
    ({"alternatives": [1, 3], "question_for_human": "חלופה 1 או חלופה 3?"}, "בלי מספרים"),
    ({"alternatives": [2, 1], "question_for_human": "חלופה 1 או חלופה 2?"}, "בלי מספרים"),
])
def test_a_wrong_question_goes_back(model, change, reason):
    model({**QUESTION, **change}, QUESTION)
    result = ask()
    assert reason in result.corrections[0] and result.output == QUESTION


def test_the_prompt_in_stage_4_is_the_one_that_runs():
    assert load_prompt(REPO / "your_solution/stage4-travel-agent/travel-agent.md") == load_prompt(PROMPT)


def test_the_forms_are_closed():
    assert all(is_closed(form.model_json_schema()) for form in (Orders, Question, DisputeQuestion))
