"""The itinerary agent: chooses each traveler's activities and meals after the bookings are made.

The model chooses and explains what was given up. The code computes the free hours and the money
that is left, adds the end times and the cost, and builds the full trip_plan.
"""
from datetime import timedelta
from typing import Optional

from pydantic import Field

from ..checks import apply_change, check_structure
from ..checks.plan_reader import PlanReader, to_clock
from ..checks.rules import hotel_time, open_hours
from ..facts import hotel_of, shown
from ..official import compute_cost
from ..world import World
from .base import AGENTS, Form, Result, WrongStep, run_agent

PROMPT = AGENTS / "itinerary" / "agent.md"
TRAVELER_FIELDS = ["id", "name", "max_steps", "dietary", "wishes"]


class Activity(Form):
    """One activity or meal, and who takes part."""
    date: str = Field(description="YYYY-MM-DD")
    activity_id: str
    start: str = Field(description="HH:MM. שעת הסיום מחושבת לפי duration_min")
    traveler_ids: list[str]


class Tradeoff(Form):
    """Something a traveler wanted and did not get."""
    traveler_id: str
    issue: str = Field(description="מה לא התאפשר")
    decision: str = Field(description="מה הוחלט במקום")
    reason: str = Field(description="הסיבה האמיתית, לפי הנתונים")


class Itinerary(Form):
    """The agent's answer."""
    activities: list[Activity] = Field(description="כל הפעילויות והארוחות בטיול")
    tradeoffs: list[Tradeoff] = Field(description="ריק אם אין")


def free_days(bookings: dict, scenario: dict) -> list[dict]:
    """Return each day of the trip: the free hours, and which activities are open.

    from is the arrival at the hotel, until is the time to leave it, and null means no limit.
    """
    reader = PlanReader(bookings, scenario)
    times = {item["direction"]: to_clock(hotel_time(item, reader.world.rules)) for item, _, _ in reader.tickets()}
    local = [item for item in reader.world.activities.values() if item["city"] == reader.city]
    days = []
    for number in range((reader.end - reader.start).days + 1):
        day = reader.start + timedelta(days=number)
        hours = {item["id"]: open_hours(item, reader.weekday(day)) for item in local}
        days.append({
            "date": str(day),
            "weekday": reader.world.rules["days"][reader.weekday(day)],
            "full_day": reader.start < day < reader.end,
            "from": times["outbound"] if day == reader.start else None,
            "until": times["return"] if day == reader.end else None,
            "open_activities": {key: "-".join(value) for key, value in hours.items() if value},
        })
    return days


def build_input(bookings: dict, scenario: dict, previous: Optional[dict] = None,
                instruction: Optional[str] = None) -> dict:
    """Return only what this agent may see: the chosen destination, without passports."""
    cost = compute_cost(bookings, scenario)
    travelers = []
    for person in scenario["travelers"]:
        cap = person["personal_budget_ils"]
        left = None if cap is None else cap - cost["per_traveler"][person["id"]]
        travelers.append({**shown(person, TRAVELER_FIELDS), "personal_budget_ils": cap,
                          "personal_money_left_after_bookings": left,
                          "hotel": hotel_of(bookings, person["id"])})
    given = {
        "destination": bookings["destination"],
        "days": free_days(bookings, scenario),
        "group_budget_left": scenario["group_budget_ils"] - cost["total"],
        "travelers": travelers,
        "activities": [item for item in World().activities.values() if item["city"] == bookings["destination"]],
    }
    if previous:
        given.update(previous_answer=previous, veto_instruction=instruction)
    elif instruction:
        given["instruction"] = instruction
    return given


def choose_activities(bookings: dict, scenario: dict, previous: Optional[dict] = None,
                      instruction: Optional[str] = None) -> Result:
    """Run the agent on a plan that has bookings only. The output is its choice; build_plan merges it.

    previous and instruction are its last answer and what to fix in it.
    Without a previous answer, instruction is a request for a new one.
    Raises LLMError if there is no valid answer.
    """
    def handle(answer: Itinerary) -> tuple[dict, None]:
        choice = answer.model_dump()
        check_choice(bookings, choice, scenario)
        return choice, None

    return run_agent(PROMPT, build_input(bookings, scenario, previous, instruction), Itinerary, handle)


def build_plan(bookings: dict, choice: dict, scenario: dict) -> dict:
    """Return the full trip_plan. Raises ValueError if an activity cannot be added."""
    dates = [row["date"] for row in free_days(bookings, scenario)]
    plan = {**bookings, "days": [{"date": day, "items": []} for day in dates]}
    for row in choice["activities"]:
        change = {key: row[key] for key in ("date", "start", "traveler_ids")}
        plan = apply_change(plan, {"add": row["activity_id"], **change})
    cost = compute_cost(plan, scenario)
    budget = {"total": cost["total"], "by_category": cost["by_category"]} if cost else None
    return {"scenario_id": scenario["scenario_id"], "status": "feasible", **plan,
            "budget": budget, "tradeoffs": choice["tradeoffs"]}


def check_choice(bookings: dict, choice: dict, scenario: dict) -> None:
    """Raise WrongStep if the plan cannot be built. The rules are left to the rules checker."""
    try:
        problems = [row["message"] for row in check_structure(build_plan(bookings, choice, scenario), scenario)]
    except ValueError as error:
        problems = [str(error)]
    known = {person["id"] for person in scenario["travelers"]}
    problems += [f"המטייל {row['traveler_id']} ב-tradeoffs לא מוכר"
                 for row in choice["tradeoffs"] if row["traveler_id"] not in known]
    if problems:
        raise WrongStep("; ".join(problems))
