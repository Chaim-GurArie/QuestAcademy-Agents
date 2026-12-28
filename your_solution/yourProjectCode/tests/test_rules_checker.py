"""Tests of the rules checker agent. The model is fake: each test gives its answers in order."""
import json

import pytest

from conftest import ALL, edit, good_plan
from trip_team import structured
from trip_team.agents.rules_checker import CORRECTIONS, LIMIT, NO_FIX, TOOLS, Step, build_input, check_rules
from trip_team.llm import LLMError, Reply, Usage, is_closed
from trip_team.world import PACK, load_scenario, read_json

SCENARIO = load_scenario("s2")
# Itai is vegetarian, and this restaurant has no vegetarian food.
BAD_PLAN = edit(good_plan(), "days.0.items.0.activity_id", "A-ETH-05")
SWAP = {"remove": "A-ETH-05", "add": "A-ETH-06"}


def step(action: str = "call_tools", tools: list = (), change: dict = None, verdict: str = None, violations: list = ()):
    """Return one answer of the model."""
    if change is not None:
        change = {"remove": None, "add": None, "date": None, "start": None, "traveler_ids": None, **change}
    return {"action": action, "tools": list(tools), "try_change": change, "verdict": verdict,
            "violations": [dict(zip(("violation_id", "suggested_fix", "fix_id"), row)) for row in violations]}


CHECK_ALL = step(tools=TOOLS)
APPROVE = step("decide", verdict="approve")
FAILED_TRY = step(change={"remove": "A-XXX"})
NO_FIX_FOUND = step("decide", verdict="veto", violations=[("v1", NO_FIX, None)])


@pytest.fixture
def model(monkeypatch):
    """Return a function that sets the model's answers. It returns the list of prompts the model got."""
    def answers(*steps):
        steps, prompts = list(steps), []

        def ask(system, user, schema):
            prompts.append(user)
            return Reply(json.dumps(steps.pop(0)), "fake-model", "fake", usage=Usage(10, 1))

        monkeypatch.setattr(structured, "ask", ask)
        return prompts
    return answers


def test_a_good_plan_is_approved(model):
    model(CHECK_ALL, APPROVE)
    result = check_rules(good_plan(), SCENARIO)
    assert result.output == {"verdict": "approve", "violations": []}
    assert [call["tool"] for call in result.tool_calls] == list(TOOLS)
    assert result.corrections == []
    assert result.usage == Usage(20, 2)


def test_a_veto_carries_the_tools_facts_and_a_tested_fix(model):
    model(CHECK_ALL, step(change=SWAP), step("decide", verdict="veto", violations=[("v1", "להחליף מסעדה", "fix1")]))
    result = check_rules(BAD_PLAN, SCENARIO)
    [row] = result.output["violations"]
    assert result.output["verdict"] == "veto"
    assert (row["code"], row["traveler_id"], row["item_id"]) == ("vegetarian", "itai", "A-ETH-05")
    assert row["suggested_fix"] == "להחליף מסעדה"
    assert row["change"]["add"] == "A-ETH-06"


def test_approving_despite_a_violation_is_corrected(model):
    prompts = model(CHECK_ALL, FAILED_TRY, APPROVE, NO_FIX_FOUND)
    result = check_rules(BAD_PLAN, SCENARIO)
    assert result.output["verdict"] == "veto"
    assert len(result.corrections) == 1
    assert result.corrections[0] in prompts[3]


@pytest.mark.parametrize("wrong", [
    step("decide", verdict="veto", violations=[("v1", "להחליף מסעדה", None)]),
    step("decide", verdict="veto", violations=[("v1", "להחליף מסעדה", "fix7")]),
    step("decide", verdict="veto"),
    step("decide", verdict="veto", violations=[("v1", NO_FIX, None), ("v2", NO_FIX, None)]),
])
def test_an_untested_fix_or_a_wrong_list_is_refused(model, wrong):
    model(CHECK_ALL, FAILED_TRY, wrong, NO_FIX_FOUND)
    result = check_rules(BAD_PLAN, SCENARIO)
    assert len(result.corrections) == 1
    assert (result.output["violations"][0]["suggested_fix"], result.output["violations"][0]["change"]) == (NO_FIX, None)


def test_giving_up_without_trying_a_fix_is_refused(model):
    model(CHECK_ALL, NO_FIX_FOUND, FAILED_TRY, NO_FIX_FOUND)
    result = check_rules(BAD_PLAN, SCENARIO)
    assert len(result.corrections) == 1
    assert result.output["violations"][0]["suggested_fix"] == NO_FIX


def test_no_fix_is_accepted_when_the_calls_ran_out(model):
    model(CHECK_ALL, *[FAILED_TRY] * (LIMIT - len(TOOLS)), NO_FIX_FOUND)
    result = check_rules(BAD_PLAN, SCENARIO)
    assert result.corrections == []
    assert len(result.tool_calls) == LIMIT


def test_deciding_or_trying_before_the_checks_is_refused(model):
    model(APPROVE, step(change=SWAP), CHECK_ALL, APPROVE)
    assert len(check_rules(good_plan(), SCENARIO).corrections) == 2


def test_a_fix_that_breaks_another_rule_does_not_pass(model):
    # At 08:00 the restaurant is closed, and the group has not arrived yet.
    model(CHECK_ALL, step(change={"remove": "A-ETH-05", "add": "A-ETH-06", "start": "08:00"}), NO_FIX_FOUND)
    attempt = check_rules(BAD_PLAN, SCENARIO).tool_calls[-1]["result"]
    assert attempt["clears"] == ["v1"]
    assert not attempt["passed"]
    assert "opening_hours" in {violation["code"] for violation in attempt["creates"]}


def test_an_impossible_change_returns_its_reason(model):
    prompts = model(CHECK_ALL, FAILED_TRY, NO_FIX_FOUND)
    check_rules(BAD_PLAN, SCENARIO)
    assert "Unknown id: A-XXX" in prompts[2]


def test_after_the_last_call_the_model_must_decide(model):
    tries = [step(change=SWAP)] * (LIMIT - len(TOOLS) + 1)
    model(CHECK_ALL, *tries, step("decide", verdict="veto", violations=[("v1", "להחליף מסעדה", "fix1")]))
    result = check_rules(BAD_PLAN, SCENARIO)
    assert len(result.tool_calls) == LIMIT
    assert len(result.corrections) == 1


def test_a_model_that_never_decides_correctly_fails(model):
    model(CHECK_ALL, *[APPROVE] * (CORRECTIONS + 1))
    with pytest.raises(LLMError) as error:
        check_rules(BAD_PLAN, SCENARIO)
    assert error.value.usage == Usage(10 * (CORRECTIONS + 2), CORRECTIONS + 2)


def test_the_agent_sees_only_what_it_needs():
    given = build_input(good_plan(), SCENARIO, [])
    text = json.dumps(given, ensure_ascii=False)
    assert "wishes" not in text and "tradeoffs" not in text
    assert {item["city"] for items in given["destination_data"].values() for item in items} == {"ETH"}
    assert [person["id"] for person in given["scenario"]["travelers"]] == ALL


def test_strict_mode_is_only_for_closed_schemas():
    assert is_closed(Step.model_json_schema())
    assert not is_closed(read_json(PACK / "output-format" / "trip_plan.schema.json"))
    assert not is_closed({"type": "object", "properties": {"a": {}}, "required": [], "additionalProperties": False})
