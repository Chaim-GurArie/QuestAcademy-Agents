"""Tests of the travel agent's two decisions. The model is fake."""
import pytest

from trip_team.agents.travel_agent import Order, Question, ask_human, route_veto
from trip_team.llm import is_closed

ORDER = {"send_to": "itinerary", "instruction": "להחליף את A-ETH-05 במסעדה צמחונית"}
ALTERNATIVES = [{"number": 1, "total": 21305}, {"number": 2, "total": 9000}, {"number": 3, "total": 8000}]
QUESTION = {"alternatives": [1, 2], "question_for_human": "לונדון ב-21,305 או אילת ב-9,000?"}


def ask():
    return ask_human(["אין יעד מותר"], ALTERNATIVES, {"start_date": "2027-03-07"})


def test_a_veto_is_routed(model):
    prompts = model(ORDER)
    result = route_veto("rules_checker", [{"message": "לא צמחוני"}], {"round": 2})
    assert result.output == ORDER and result.corrections == []
    assert "לא צמחוני" in prompts[0] and "who_can_fix" in prompts[0]


@pytest.mark.parametrize("instruction, reason", [(" ", "חסרה הוראה"), ("לעבור ל-H-ETH-9", "H-ETH-9")])
def test_a_wrong_order_goes_back(model, instruction, reason):
    model({**ORDER, "instruction": instruction}, ORDER)
    assert reason in route_veto("rules_checker", [], {}).corrections[0]


def test_only_the_writer_of_an_explanation_can_fix_it(model):
    model(ORDER, {**ORDER, "send_to": "logistics"})
    result = route_veto("travelers_rep", [{"wrong_explanation": "logistics_reason"}], {})
    assert result.output["send_to"] == "logistics" and "logistics" in result.corrections[0]


def test_the_writer_is_checked_in_every_answer(model):
    model(ORDER, ORDER, {**ORDER, "send_to": "logistics"})
    result = route_veto("travelers_rep", [{"wrong_explanation": "logistics_reason"}], {})
    assert result.output["send_to"] == "logistics" and len(result.corrections) == 2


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


def test_the_forms_are_closed():
    assert is_closed(Order.model_json_schema()) and is_closed(Question.model_json_schema())
