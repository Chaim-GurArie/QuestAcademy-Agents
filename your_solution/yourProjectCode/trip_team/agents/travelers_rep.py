"""The travelers' representative: checks that a legal plan is fair to each traveler and explained truthfully.

The code computes the facts for each traveler and the verdict. The model judges the wishes and the
explanations, and suggests the fixes.
"""
from collections import Counter
from datetime import date
from math import inf
from typing import Iterable, Literal, Optional

from pydantic import Field

from ..checks import check_access
from ..checks.plan_reader import PlanReader, to_clock, to_minutes
from ..checks.rules import FIXED_DEPARTURE, check_hours, open_hours
from ..facts import destination_facts, hotel_of, quiet_hotels, running_transport, shown
from ..official import compute_cost
from ..world import World
from .base import AGENTS, ROUNDS, Form, Result, WrongStep, run_agent
from .itinerary import free_days

PROMPT = AGENTS / "travelers-rep" / "agent.md"
TRAVELER_FIELDS = ["id", "name", "max_steps", "dietary", "wishes"]
MANY_TIMES = 3  # doing an activity this many times is a repetition


class Row(Form):
    """What the model says about one traveler."""
    traveler_id: str
    wish_met: Literal["yes", "no", "not_relevant"] = Field(description="yes רק אם כל הרצונות שלו התקיימו. not_relevant רק למי שאין לו רצונות")
    explanations_correct: bool = Field(
        description="האם כל ההסברים שנוגעים למטייל נכונים. טעות בהסבר כללי נרשמת אצל המטייל הראשון ברשימה")
    wrong_explanation: Optional[Literal["logistics_reason", "tradeoffs"]] = Field(
        description="איפה כתוב ההסבר הלא נכון. null אם כל ההסברים נכונים")
    problem: Optional[str] = Field(description="הבעיה במשפט אחד, או null אם אין. בהסבר לא נכון: מה כתוב ומה נכון")
    fixable: bool = Field(
        description="האם אפשר לתקן את הבעיה. לא: ארוחה כש-meal_possible הוא false, "
                    "או חזרה כש-activities_not_done_yet ריק. כן: לילה במלון שקט כשיש מלון ב-quiet_hotels_that_fit_this_traveler "
                    "ויש לו כסף, כי מותר לפצל את הקבוצה בין מלונות")
    suggested_fix: Optional[str] = Field(description="תיקון קצר אחד, רק אם fixable. אחרת null")


class Review(Form):
    """The agent's answer."""
    travelers: list[Row] = Field(description="שורה אחת לכל מטייל")


def traveler_facts(plan: dict, scenario: dict, relaxes: Iterable[str] = ()) -> list[dict]:
    """Count what each traveler gets.

    Something is possible on a day if it is open, suits the traveler and fits the money that is left.
    relaxes lists the rules that an alternative gives up. Without the group budget, only the cap limits.
    first_or_last_day_without_meal has only days on which a meal was possible.
    forgotten means a full day with no plan although something was possible, or fewer than half of
    the activities of the busiest traveler.
    """
    reader = PlanReader(plan, scenario)
    visits = [(item, day, people) for item, day, _, _, people in reader.visits()]
    days = free_days(plan, scenario)
    full_days = [date.fromisoformat(row["date"]) for row in days if row["full_day"]]
    local = [item for item in reader.world.activities.values() if item["city"] == reader.city]
    cost = compute_cost(plan, scenario)
    spent = cost["per_traveler"]

    def possible(person: dict, day: date) -> list[dict]:
        """Return the open activities that the traveler can join on that day."""
        return [item for item in local if open_hours(item, reader.weekday(day)) and not check_access(
            {"destination": reader.city, "days": [{"date": str(day), "items": [
                {"activity_id": item["id"], "start": "00:00", "end": "00:00", "traveler_ids": [person["id"]]}]}]},
            scenario)]

    def affordable(person: dict, day: date) -> list[dict]:
        """Return the possible activities that also fit the money that is left."""
        cap = person["personal_budget_ils"]
        left = inf if "budget" in relaxes else scenario["group_budget_ils"] - cost["total"]
        if cap is not None and "personal_budget" not in relaxes:
            left = min(left, cap - spent[person["id"]])
        return [item for item in possible(person, day) if item["price_pp"] <= left]

    rows = []
    for one, person in reader.going.items():
        mine = [(item, day) for item, day, people in visits if person in people]
        meals = {day for item, day in mine if item["category"] == "food"}
        fun = Counter(item["id"] for item, _ in mine if item["category"] != "food")
        busy = {day for _, day in mine}
        empty = [day for day in full_days if day not in busy]
        short = [row for row in days if not row["full_day"] and date.fromisoformat(row["date"]) not in busy
                 and any(fits(item, row, reader) for item in affordable(person, date.fromisoformat(row["date"])))]
        hungry = [row for row in days if not row["full_day"] and date.fromisoformat(row["date"]) not in meals
                  and any(item["category"] == "food" and fits(item, row, reader)
                          for item in affordable(person, date.fromisoformat(row["date"])))]
        options = {item["id"] for day in full_days for item in possible(person, day) if item["category"] != "food"}
        cap = person["personal_budget_ils"]
        rows.append({
            **shown(person, TRAVELER_FIELDS),
            "hotel": hotel_of(plan, one),
            "quiet_hotels_that_fit_this_traveler": quiet_hotels(reader.city, person),
            "activity_count": len(mine),
            "empty_full_days": [{"date": str(day), "something_possible": bool(affordable(person, day))}
                                for day in empty],
            "empty_first_or_last_day": [{key: row[key] for key in ("date", "from", "until")} for row in short],
            "full_days_without_meal": [
                {"date": str(day), "meal_possible": any(item["category"] == "food" for item in affordable(person, day))}
                for day in full_days if day not in meals],
            "first_or_last_day_without_meal": [
                {**{key: row[key] for key in ("date", "from", "until")}, "meal_possible": True} for row in hungry],
            "done_three_times_or_more_except_meals": {
                key: count for key, count in fun.items() if count >= MANY_TIMES},
            "activities_not_done_yet": sorted(options - set(fun)),
            "spent": spent[one],
            "personal_budget_ils": cap,
            "personal_money_left": None if cap is None else cap - spent[one],
        })
    busiest = max(row["activity_count"] for row in rows)
    for row in rows:
        row["under_half_of_busiest"] = row["activity_count"] * 2 < busiest
        row["forgotten"] = row["under_half_of_busiest"] or any(
            day["something_possible"] for day in row["empty_full_days"])
    return rows


def fits(item: dict, day: dict, reader: PlanReader) -> bool:
    """Return whether an open activity fits the free hours of a row of free_days."""
    opens, closes = open_hours(item, reader.weekday(date.fromisoformat(day["date"])))
    opens = max(opens, day["from"] or opens)
    closes = min(closes, day["until"] or closes)
    departure = FIXED_DEPARTURE.search(item["notes"])
    start = to_minutes(departure[1] if departure else opens)
    return not check_hours(item, opens, closes, start, start + item["duration_min"])


def money_before(plan: dict, scenario: dict) -> dict:
    """Return the cost and what was left when only the transport and the rooms were chosen."""
    cost = compute_cost({**plan, "days": []}, scenario)
    spent = {person["id"]: cost["per_traveler"][person["id"]] for person in scenario["travelers"]}
    return {"total": cost["total"], "group_budget_left": scenario["group_budget_ils"] - cost["total"],
            "spent": spent,
            "personal_money_left": {person["id"]: person["personal_budget_ils"] - spent[person["id"]]
                                     for person in scenario["travelers"] if person["personal_budget_ils"] is not None}}


def build_input(plan: dict, scenario: dict, reason: str, round_number: int, relaxes: Iterable[str] = (),
                note: Optional[str] = None) -> dict:
    """Return the plan, its explanations and the facts to compare them with.

    The logistics agent wrote its reason before the activities were chosen, so its sums are given too.
    Passport problems are included only if an explanation mentions a passport.
    note says what an alternative gives up.
    """
    world = World()
    allowed = scenario["destinations_allowed"]
    explanations = {
        "logistics_reason": {"text": reason, "money_before_activities_were_chosen": money_before(plan, scenario)},
        "tradeoffs": plan["tradeoffs"]}
    passports = "דרכון" in reason or any("דרכון" in row["reason"] + row["decision"] for row in plan["tradeoffs"])
    facts = destination_facts(scenario, relaxes)
    for row in facts:
        row["blocked_by"] = [rule["message"] for rule in row["blocked_by"] if passports or rule["code"] != "passport"]
    return {
        "round": round_number,
        **({"alternative": note} if note else {}),
        "group_budget_ils": scenario["group_budget_ils"],
        "budget": plan["budget"],
        "travelers": traveler_facts(plan, scenario, relaxes),
        "plan": {key: plan[key] for key in ("destination", "transport", "lodging", "days")},
        "explanations": explanations,
        "destination_facts": facts,
        "days": free_days(plan, scenario),
        "activities": [item for item in world.activities.values() if item["city"] == plan["destination"]],
        "hotels": [item for item in world.hotels.values() if item["city"] in allowed],
        "transport_options": running_transport(scenario, plan["destination"]),
    }


def review_plan(plan: dict, scenario: dict, reason: str, round_number: int, relaxes: Iterable[str] = (),
                note: Optional[str] = None) -> Result:
    """Run the agent on a full plan that the rules checker approved.

    reason is the logistics agent's explanation. Raises LLMError if there is no valid answer.
    """
    given = build_input(plan, scenario, reason, round_number, relaxes, note)

    def handle(review: Review) -> tuple[dict, None]:
        check_rows(review.travelers, given["travelers"])
        return decide(review.travelers, given["travelers"], round_number), None

    return run_agent(PROMPT, given, Review, handle)


def check_rows(rows: list[Row], facts: list[dict]) -> None:
    """Raise WrongStep if the rows contradict themselves or the computed facts."""
    if sorted(row.traveler_id for row in rows) != sorted(fact["id"] for fact in facts):
        raise WrongStep(f"צריך שורה אחת בדיוק לכל מטייל: {', '.join(fact['id'] for fact in facts)}")
    by_id = {fact["id"]: fact for fact in facts}
    problems = []
    for row in rows:
        fact = by_id[row.traveler_id]
        if (row.wish_met == "not_relevant") != (not fact["wishes"]):
            problems.append("wish_met הוא not_relevant רק כשאין למטייל רצונות")
        if not row.problem and (row.fixable or row.wish_met == "no" or not row.explanations_correct):
            problems.append("חסר problem")
        if not row.problem and fact["forgotten"]:
            problems.append("לפי העובדות המטייל נשכח (forgotten), ולכן צריך problem")
        if row.explanations_correct != (row.wrong_explanation is None):
            problems.append("wrong_explanation נדרש כש-explanations_correct הוא false, ורק אז")
        if not row.fixable and any(day["something_possible"] for day in fact["empty_full_days"]):
            problems.append("ביום המלא הריק יש פעילות אפשרית, ולכן fixable הוא true")
        if row.fixable != bool(row.suggested_fix):
            problems.append("suggested_fix נדרש כש-fixable הוא true, ורק אז")
        if not row.explanations_correct and not row.fixable:
            problems.append("הסבר לא נכון תמיד אפשר לתקן")
        if problems:
            raise WrongStep(f"{row.traveler_id}: {'; '.join(problems)}")


def decide(rows: list[Row], facts: list[dict], round_number: int) -> dict:
    """Return the verdict that follows from the rows. One traveler with a problem is enough for a veto."""
    forgotten = {fact["id"] for fact in facts if fact["forgotten"]}
    vetoed = [row.traveler_id for row in rows if row.fixable and (
        round_number < ROUNDS or row.traveler_id in forgotten or not row.explanations_correct)]
    return {"verdict": "veto" if vetoed else "approve", "vetoed_for": vetoed,
            "travelers": [row.model_dump() for row in rows]}
