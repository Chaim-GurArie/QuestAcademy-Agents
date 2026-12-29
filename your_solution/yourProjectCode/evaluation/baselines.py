"""The single-agent conditions of the experiment. The conditions are described in your_solution/evaluation/README.md.

single        stage 1 as submitted: the raw files, and the model writes the whole trip_plan
facts         one agent with the team's facts sheet, filtered data and planning instructions
facts_checks  the same agent, and code checks that send it back to fix its answer, up to ROUNDS rounds
"""
import json
from dataclasses import dataclass, field
from typing import Optional

from pydantic import Field

import run_single
from trip_team.agents import itinerary, logistics
from trip_team.agents.base import ROUNDS, Form, Result, WrongStep, run_agent
from trip_team.agents.travelers_rep import traveler_facts
from trip_team.facts import destination_facts
from trip_team.flow import GIVEN_UP, MOST_ALTERNATIVES, broken_rules
from trip_team.llm import LLMError, Usage, ask
from trip_team.prompts import load_prompt
from trip_team.relaxations import find_options, official, smaller_scenario
from trip_team.world import PACK, REPO, World, read_json

PROMPT = REPO / "your_solution" / "evaluation" / "single-agent-with-facts.md"


@dataclass
class Trip:
    """A trip to plan: the scenario itself, or an alternative that gives up some rules."""
    scenario: dict
    relaxes: list = field(default_factory=list)
    left_out: list = field(default_factory=list)


class FullTrip(logistics.Choice, itinerary.Itinerary):
    """One trip: the choices of the logistics agent and of the itinerary agent together."""


class Answer(Form):
    """The answer of the single agent with facts."""
    question_for_human: Optional[str] = Field(description="שאלה אחת לנועה על החלופות. null אם אין חלופות. שדה אחד לכל התשובה, לא בתוך טיול")
    trips: list[FullTrip] = Field(description="טיול אחד לכל פריט ב-trips_to_plan, באותו סדר")


def run_plain(scenario: dict) -> tuple[Optional[dict], Usage]:
    """Run stage 1's agent once. The answer is returned as is."""
    data = {f"scenarios/{scenario['scenario_id']}.json": json.dumps(scenario, ensure_ascii=False, indent=2)}
    data.update({name: (PACK / name).read_text(encoding="utf-8") for name in run_single.DATA})
    reply = ask(load_prompt(run_single.STAGE / "prompt.md"),
                "\n\n".join(f"=== {name} ===\n{text}" for name, text in data.items()),
                read_json(PACK / "output-format" / "trip_plan.schema.json"))
    return run_single.read_plan(reply.text)[0], reply.usage


def trips_to_plan(scenario: dict) -> tuple[list[Trip], list[str]]:
    """Return what to plan, by the same code as the team, and the violated constraints if nothing is legal."""
    facts = destination_facts(scenario)
    if any(row["legal"] for row in facts):
        return [Trip(scenario)], []
    trips = []
    for step in find_options(scenario):
        trips += [Trip(smaller_scenario(scenario, one["destination"], one["left_out"]), one["relaxes"], one["left_out"])
                  for one in step]
        if len(trips) >= MOST_ALTERNATIVES:
            break
    return trips[:MOST_ALTERNATIVES], [f"{row['name']}: {rule['message']}" for row in facts for rule in row["blocked_by"]]


def sheet(trip: Trip) -> dict:
    """Return what the logistics agent and the itinerary agent get, for one trip."""
    facts = destination_facts(trip.scenario, trip.relaxes)
    legal = {row["destination"] for row in facts if row["legal"]}
    return {**logistics.build_input(trip.scenario, facts),
            "gives_up": [GIVEN_UP[rule] for rule in trip.relaxes], "stays_home": trip.left_out,
            "activities": [item for item in World().activities.values() if item["city"] in legal]}


def assemble(trips: list[Trip], problems: list[str], scenario: dict, answer: Answer) -> dict:
    """Build the trip_plan with the team's code. Raises WrongStep if it cannot be built."""
    if len(answer.trips) != len(trips):
        raise WrongStep(f"צריך {len(trips)} טיולים בדיוק")
    plans = []
    for trip, full in zip(trips, answer.trips):
        legal = [row["destination"] for row in destination_facts(trip.scenario, trip.relaxes) if row["legal"]]
        choice = full.model_dump()
        logistics.check_choice(full, trip.scenario, legal)
        bookings = logistics.build_plan(choice, trip.scenario)
        itinerary.check_choice(bookings, choice, trip.scenario)
        plans.append(itinerary.build_plan(bookings, choice, trip.scenario))
    if not problems:
        return plans[0]
    return {"scenario_id": scenario["scenario_id"], "status": "infeasible", "violated_constraints": problems,
            "question_for_human": answer.question_for_human,
            "alternatives": [{**plan, "relaxes": official(trip.relaxes)} for trip, plan in zip(trips, plans)]}


def code_findings(plan: dict, trip: Trip) -> tuple[list[str], list[str]]:
    """Return the broken rules, and what the code can see that a traveler misses."""
    broken = broken_rules(plan, trip.scenario, trip.relaxes)
    if broken:
        return broken, []
    missing = []
    for row in traveler_facts(plan, trip.scenario, trip.relaxes):
        one = row["id"]
        missing += [f"{one}: אין תוכנית ב-{day['date']}, ויש מה לעשות"
                    for day in row["empty_full_days"] if day["something_possible"]]
        missing += [f"{one}: אין תוכנית ב-{day['date']}, ויש מה לעשות" for day in row["empty_first_or_last_day"]]
        missing += [f"{one}: אין ארוחה ב-{day['date']}, ויש מסעדה אפשרית"
                    for key in ("full_days_without_meal", "first_or_last_day_without_meal")
                    for day in row[key] if day["meal_possible"]]
        if row["activities_not_done_yet"]:
            missing += [f"{one}: {item} חוזרת {count} פעמים"
                        for item, count in row["done_three_times_or_more_except_meals"].items()]
        if row["under_half_of_busiest"]:
            missing.append(f"{one}: פחות מחצי מהפעילויות של המטייל העסוק ביותר")
    return [], missing


def run_facts(scenario: dict, rounds: int = 1) -> tuple[Optional[dict], Usage]:
    """Run the agent with facts. With more than one round, code checks send it back, and the best round is kept.

    With one round, an answer that cannot be built into a plan is a failed run.
    """
    trips, problems = trips_to_plan(scenario)
    given = {"trips_to_plan": [sheet(trip) for trip in trips]}
    best, usage = None, []

    def handle(answer: Answer) -> tuple[dict, None]:
        try:
            return {"plan": assemble(trips, problems, scenario, answer), "answer": answer.model_dump()}, None
        except WrongStep as problem:
            if rounds == 1:
                raise LLMError(f"gave no valid answer: {problem}") from None
            raise

    for _ in range(rounds):
        try:
            result = run_agent(PROMPT, given, Answer, handle)
        except LLMError as error:
            if best is None:
                error.usage = Usage.total([*usage, error.usage])
                raise
            usage.append(error.usage)
            break
        usage.append(result.usage)
        plan = result.output["plan"]
        plans = [plan] if plan["status"] == "feasible" else plan["alternatives"]
        found = [code_findings(one, trip) for one, trip in zip(plans, trips)]
        score = tuple(sum(len(row[kind]) for row in found) for kind in (0, 1))
        if best is None or score <= best[0]:
            best = score, plan
        if score == (0, 0):
            break
        given = {**given, "previous_answer": result.output["answer"],
                 "fix": [{"trip": number, "problems": [*broken, *missing]}
                         for number, (broken, missing) in enumerate(found, 1) if broken or missing]}
    return best[1], Usage.total(usage)


CONDITIONS = {"single": run_plain, "facts": run_facts, "facts_checks": lambda scenario: run_facts(scenario, ROUNDS)}
