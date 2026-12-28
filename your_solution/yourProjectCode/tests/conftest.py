"""Plans, scenarios and helpers that several tests share."""
import copy
import json

import pytest

import run_single
from trip_team import structured
from trip_team.agents.rules_checker import TOOLS as RULE_CHECKS
from trip_team.checks import check_access, check_budget, check_documents, check_schedule, check_structure
from trip_team.llm import Reply, Usage
from trip_team.official import check_plan, compute_cost, load_validator
from trip_team.world import PACK

TOOLS = [check_budget, check_documents, check_schedule, check_access]
ALL = ["noa", "dana", "itai", "ran", "yael"]
OPEN_WITHOUT_SATURDAY = ["sun", "mon", "tue", "wed", "thu", "fri"]


def official_errors(plan: dict, scenario: dict) -> list:
    """Return the validator's errors for any scenario dict. The stated total is set right first."""
    validator = load_validator()
    cost = compute_cost(plan, scenario)
    plan = {**copy.deepcopy(plan), "budget": {"total": cost["total"] if cost else 0}}
    return validator.check_trip_plan(validator.World(str(PACK / "data")), scenario, plan)[0]


def saved_plans() -> list:
    """Return (run id, scenario id, plan) for each saved plan that passes the official validator."""
    found = []
    for scenario_id in ("s2", "s3"):
        lines = (run_single.RUNS / scenario_id / "answers.jsonl").read_text(encoding="utf-8").splitlines()
        rows = [json.loads(line) for line in lines]
        found += [(row["run_id"], scenario_id, row["plan"]) for row in rows if not check_plan(row["plan"], scenario_id)]
    return found


def good_plan() -> dict:
    """Return a real s2 plan, Thursday to Monday in Eilat."""
    return copy.deepcopy(next(plan for run_id, _, plan in saved_plans() if run_id == "s2-7280f55d"))


def edit(target: dict, path: str, value) -> dict:
    """Return a copy with one field changed. The path looks like "days.0.items"."""
    target = copy.deepcopy(target)
    *parents, last = [int(key) if key.isdigit() else key for key in path.split(".")]
    inner = target
    for key in parents:
        inner = inner[key]
    inner[last] = value
    return target


def facts(violations: list) -> list:
    """Return the violations without their text."""
    return [(v["code"], v["traveler_id"], v["item_id"], v["actual"], v["limit"]) for v in violations]


@pytest.fixture
def model(monkeypatch):
    """Return a function that sets the model's answers. It returns the list of prompts the model got.

    An answer that is an exception is raised, as when no model answers.
    """
    def answers(*steps):
        steps, prompts = list(steps), []

        def ask(system, user, schema):
            prompts.append(user)
            answer = steps.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return Reply(json.dumps(answer), "fake-model", "fake", usage=Usage(10, 1))

        monkeypatch.setattr(structured, "ask", ask)
        return prompts
    return answers


# Answers of a fake rules checker

def step(action: str = "call_tools", tools: list = (), change: dict = None, verdict: str = None, violations: list = ()):
    """Return one answer of the model."""
    if change is not None:
        change = {"remove": None, "add": None, "date": None, "start": None, "traveler_ids": None, **change}
    return {"action": action, "tools": list(tools), "try_change": change, "verdict": verdict,
            "violations": [dict(zip(("violation_id", "suggested_fix", "fix_id"), row)) for row in violations]}


CHECK_ALL = step(tools=RULE_CHECKS)
APPROVE = step("decide", verdict="approve")


# Made-up scenarios: nothing may depend on the four scenarios of the task

def person(one: str, **fields) -> dict:
    return {"id": one, "name": f"מטייל {one}", "passport_expires": "2035-01-01", "max_steps": None, "dietary": None,
            "personal_budget_ils": None, "wishes": [], **fields}


def made_up(travelers: list, **fields) -> tuple:
    """Return a scenario from Sunday to Thursday, and a small Athens plan that fits it."""
    ids = [one["id"] for one in travelers]
    scenario = {"scenario_id": "x9", "title": "x9", "group_budget_ils": 50000, "abroad_only": True,
                "destinations_allowed": ["ATH"], "trip": {"start_date": "2027-04-04", "end_date": "2027-04-08"},
                "travelers": travelers, **fields}
    days = scenario["trip"]
    plan = {"scenario_id": "x9", "status": "feasible", "destination": "ATH",
            "transport": [{"transport_id": "T-ATH-F1", "date": days["start_date"], "traveler_ids": ids},
                          {"transport_id": "T-ATH-R2", "date": days["end_date"], "traveler_ids": ids}],
            "lodging": [{"hotel_id": "H-ATH-2", "check_in": days["start_date"], "check_out": days["end_date"],
                         "rooms": [{"room_type": "single", "traveler_ids": [one]} for one in ids]}],
            "days": [{"date": days["start_date"], "items": [
                {"activity_id": "A-ATH-07", "start": "13:00", "end": "14:00", "traveler_ids": ids}]}],
            "documents": []}
    return scenario, plan


def all_facts(plan: dict, scenario: dict) -> list:
    return [fact for check in [check_structure, *TOOLS] for fact in facts(check(plan, scenario))]
