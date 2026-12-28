"""The rules checker: decides if a plan is allowed, and suggests fixes that were already tested.

The model chooses which tools to run, which fixes to try and what to suggest. The code runs the
tools, holds every number and refuses a decision that does not match the tools' results.
"""
import json
from collections import Counter
from dataclasses import dataclass
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from ..checks import apply_change, check_access, check_budget, check_documents, check_schedule, check_structure
from ..llm import LLMError, Usage
from ..prompts import load_prompt
from ..structured import ask_json
from ..world import REPO, World

PROMPT = REPO / "your_solution" / "stage3-agents" / "rules-checker" / "agent.md"
LIMIT = 8  # tool calls in one round
CORRECTIONS = 3  # wrong steps that are sent back before giving up
NO_FIX = "לא נמצא תיקון"

TOOLS = {"check_budget": check_budget, "check_documents": check_documents,
         "check_schedule": check_schedule, "check_access": check_access}
SCENARIO_FIELDS = ["trip", "group_budget_ils", "abroad_only", "destinations_allowed"]
TRAVELER_FIELDS = ["id", "name", "passport_expires", "max_steps", "dietary", "personal_budget_ils"]
PLAN_FIELDS = ["destination", "traveler_ids", "transport", "lodging", "days", "documents"]


# The form the model fills in at each step

class Form(BaseModel):
    """A closed object: every field is required and no other is allowed, as strict JSON modes need."""
    model_config = ConfigDict(extra="forbid")


class Change(Form):
    """One change to the plan. Fields that are not needed are null."""
    remove: Optional[str] = Field(description="מזהה הפריט שיוצא מהתוכנית")
    add: Optional[str] = Field(description="מזהה הפריט שנכנס. יחד עם remove זו החלפה. מלון אפשר רק להחליף")
    date: Optional[str] = Field(description="YYYY-MM-DD. בהחלפה, null משאיר את התאריך הקיים")
    start: Optional[str] = Field(description="HH:MM, רק לפעילות שנכנסת. בהחלפה, null משאיר את השעה הקיימת")
    traveler_ids: Optional[list[str]] = Field(description="רק המטיילים שהשינוי נוגע אליהם. null: כל מי שרשום לפריט")


class Decision(Form):
    """What the model says about one violation."""
    violation_id: str = Field(description="מזהה ההפרה מתוצאת הכלי, למשל v1")
    suggested_fix: Optional[str] = Field(description=f"התיקון במשפט אחד, או \"{NO_FIX}\"")
    fix_id: Optional[str] = Field(description="מזהה הניסיון שעבר ופותר את ההפרה, למשל fix1. null אם לא נמצא תיקון")


class Step(Form):
    """One step: run tools, or decide."""
    action: Literal["call_tools", "decide"] = Field(description="call_tools להפעלת כלים, decide להחלטה סופית")
    tools: list[Literal["check_budget", "check_documents", "check_schedule", "check_access"]] = Field(
        description="הבדיקות להפעלה. ריק אם אין")
    try_change: Optional[Change] = Field(description="ניסיון תיקון אחד על עותק של התוכנית, או null")
    verdict: Optional[Literal["approve", "veto"]] = Field(description="רק עם decide, אחרת null")
    violations: list[Decision] = Field(description="רק עם decide: שורה לכל הפרה שהכלים מצאו. ריק אם אין")


@dataclass
class Result:
    """The agent's answer, and what the trace needs."""
    output: dict
    tool_calls: list[dict]
    corrections: list[str]
    model: str
    provider: str
    usage: Usage


class WrongStep(ValueError):
    """The model's step breaks the agent's limits. The message goes back to the model."""


def build_input(plan: dict, scenario: dict, relaxes: list[str]) -> dict:
    """Return only what this agent may see. Wishes and explanations are not its concern."""
    world = World()
    local = {name: [item for item in getattr(world, name).values() if item["city"] == plan["destination"]]
             for name in ("hotels", "transport", "activities")}
    limits = {key: scenario[key] for key in SCENARIO_FIELDS}
    limits["travelers"] = [{key: person[key] for key in TRAVELER_FIELDS} for person in scenario["travelers"]]
    return {"scenario": limits, "relaxes": relaxes, "plan": {key: plan[key] for key in PLAN_FIELDS if key in plan},
            "destination_data": local}


def check_rules(plan: dict, scenario: dict, relaxes: Optional[list[str]] = None) -> Result:
    """Run the agent on one plan that passed check_structure.

    relaxes lists the rules that an alternative gives up. Raises LLMError if there is no valid decision.
    """
    relaxes = relaxes or []
    if check_structure(plan, scenario):
        raise ValueError("The plan must pass check_structure before the rules checker")
    round_ = Round(plan, scenario, relaxes)
    system = load_prompt(PROMPT)
    text = json.dumps(build_input(plan, scenario, relaxes), ensure_ascii=False)
    corrections, usage = [], []
    while True:
        try:
            step, reply = ask_json(system, text, Step)
        except LLMError as error:
            error.usage = Usage.total([*usage, error.usage])
            raise
        usage.append(reply.usage)
        try:
            if step.action == "decide":
                output = round_.decide(step)
                return Result(output, round_.calls, corrections, reply.model, reply.provider, Usage.total(usage))
            answer = round_.run(step)
        except WrongStep as problem:
            corrections.append(str(problem))
            if len(corrections) > CORRECTIONS:
                raise LLMError("The rules checker gave no valid decision:\n" + "\n".join(corrections),
                               Usage.total(usage)) from None
            answer = {"error": str(problem)}
        answer["calls_left"] = LIMIT - len(round_.calls)
        # The model keeps no memory between calls, so each request carries the steps so far.
        text += (f"\n\n=== הצעד שלך ===\n{step.model_dump_json()}"
                 f"\n\n=== התוצאה ===\n{json.dumps(answer, ensure_ascii=False)}")


def same_rule(violation: dict) -> str:
    """Return a key that finds the same violation again after a change."""
    parts = {key: value for key, value in violation.items() if key != "message"}
    if violation["code"] in ("group_budget", "personal_budget"):
        del parts["actual"]  # A change can lower the cost and still leave it over the limit.
    return json.dumps(parts, sort_keys=True)


class Round:
    """The tools' state in one round: the checks that ran, the violations and the tested fixes."""

    def __init__(self, plan: dict, scenario: dict, relaxes: list[str]) -> None:
        self.plan = plan
        self.scenario = scenario
        self.relaxes = relaxes
        self.calls = []
        self.waiting = list(TOOLS)  # checks that did not run yet
        self.violations = {}  # v1, v2... -> violation
        self.fixes = {}  # fix1, fix2... -> the change, what it clears and what it creates

    def run(self, step: Step) -> dict:
        """Run the tools of one step and return their results for the model."""
        checks = [name for name in self.waiting if name in step.tools]
        if step.try_change and len(self.waiting) > len(checks):
            raise WrongStep("לפני ניסיון תיקון צריך להפעיל את ארבע הבדיקות")
        if step.try_change and len(self.calls) + len(checks) >= LIMIT:
            raise WrongStep(f"נוצלו כל {LIMIT} ההפעלות. צריך להחליט עם מה שיש")
        if not checks and not step.try_change:
            raise WrongStep("אין מה להפעיל: בחר בדיקה שעוד לא רצה, ניסיון תיקון, או החלטה")
        results = {name: self.check(name) for name in checks}
        if step.try_change:
            results["try_change"] = self.attempt(step.try_change.model_dump())
        return results

    def check(self, name: str) -> list[dict]:
        """Run one check on the plan and number its violations."""
        found = []
        for violation in TOOLS[name](self.plan, self.scenario, self.relaxes):
            key = f"v{len(self.violations) + 1}"
            self.violations[key] = violation
            found.append({"violation_id": key, **violation})
        self.waiting.remove(name)
        self.calls.append({"tool": name, "result": found})
        return found

    def attempt(self, change: dict) -> dict:
        """Try a change on a copy of the original plan, and compare all the checks before and after."""
        key = f"fix{len(self.fixes) + 1}"
        try:
            changed = apply_change(self.plan, change)
        except ValueError as error:
            result = {"fix_id": key, "passed": False, "error": str(error)}
        else:
            after = check_structure(changed, self.scenario)
            for check in TOOLS.values():
                after += check(changed, self.scenario, self.relaxes)
            old = Counter(map(same_rule, self.violations.values()))
            new = Counter(map(same_rule, after))
            clears = [one for one, violation in self.violations.items()
                      if new[same_rule(violation)] < old[same_rule(violation)]]
            creates = [violation for violation in after if new[same_rule(violation)] > old[same_rule(violation)]]
            result = {"fix_id": key, "passed": bool(clears) and not creates, "clears": clears, "creates": creates}
        self.fixes[key] = {"change": change, **result}
        self.calls.append({"tool": "try_change", "change": change, "result": result})
        return result

    def decide(self, step: Step) -> dict:
        """Return the final output, or raise WrongStep if the decision does not match the tools' results."""
        if self.waiting:
            raise WrongStep(f"אי אפשר להחליט לפני שכל הבדיקות רצו. חסרות: {', '.join(self.waiting)}")
        verdict = "veto" if self.violations else "approve"
        if step.verdict != verdict:
            raise WrongStep(f"ההחלטה צריכה להיות {verdict}: הכלים מצאו {len(self.violations)} הפרות")
        if sorted(row.violation_id for row in step.violations) != sorted(self.violations):
            raise WrongStep(f"צריך שורה אחת לכל הפרה, ורק להן: {', '.join(self.violations) or 'אין הפרות'}")
        rows = {row.violation_id: row for row in step.violations}
        return {"verdict": verdict, "violations": [{**violation, **self.suggestion(rows[key])}
                                                   for key, violation in self.violations.items()]}

    def suggestion(self, row: Decision) -> dict:
        """Return the suggested fix and its change. Only a fix that passed for this violation is accepted."""
        if row.fix_id is None:
            if row.suggested_fix and NO_FIX not in row.suggested_fix:
                raise WrongStep(f"התיקון של {row.violation_id} לא נבדק. נסה אותו, או כתוב \"{NO_FIX}\"")
            if not self.fixes and len(self.calls) < LIMIT:
                raise WrongStep(f"לפני שכותבים \"{NO_FIX}\" צריך לנסות לפחות תיקון אחד בעזרת try_change")
            return {"suggested_fix": NO_FIX, "change": None}
        fix = self.fixes.get(row.fix_id)
        if not fix or not fix["passed"] or row.violation_id not in fix["clears"]:
            raise WrongStep(f"{row.fix_id} הוא לא ניסיון שעבר ופתר את {row.violation_id}")
        if not row.suggested_fix:
            raise WrongStep(f"חסר תיאור של התיקון ל-{row.violation_id}")
        return {"suggested_fix": row.suggested_fix, "change": fix["change"]}
