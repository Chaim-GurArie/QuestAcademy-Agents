"""The logistics agent: chooses the destination, the transport and the rooms.

The model chooses and explains. The code decides which destinations are possible, adds the dates and
the cost, and refuses a choice that cannot be booked.
"""
from typing import Iterable, Optional

from pydantic import Field

from ..checks import check_schedule, check_structure
from ..facts import build_bookings, destination_facts, running_transport, shown
from ..official import compute_cost
from ..world import World
from .base import AGENTS, Form, Result, WrongStep, run_agent

PROMPT = AGENTS / "logistics" / "agent.md"
TRAVELER_FIELDS = ["id", "name", "max_steps", "dietary", "personal_budget_ils", "wishes"]


class Room(Form):
    """One room and who sleeps in it, for the whole trip."""
    hotel_id: str
    room_type: str = Field(description="single או double")
    traveler_ids: list[str]


class Choice(Form):
    """The agent's answer."""
    destination: str = Field(description="מזהה היעד")
    outbound_id: str = Field(description="מזהה הנסיעה הלוך, לכולם")
    return_id: str = Field(description="מזהה הנסיעה חזור, לכולם")
    rooms: list[Room] = Field(description="כל החדרים. לכל מטייל מיטה אחת בדיוק")
    reason: str = Field(description="למה זו הבחירה, בכמה משפטים")


class NoLegalDestination(Exception):
    """No destination is possible. facts says which rule blocks each one."""

    def __init__(self, facts: list[dict]) -> None:
        super().__init__("No legal destination")
        self.facts = facts


def build_input(scenario: dict, facts: list[dict], previous: Optional[dict] = None,
                instruction: Optional[str] = None) -> dict:
    """Return only what this agent may see. Hotels and transport are given for the legal destinations only."""
    legal = [row["destination"] for row in facts if row["legal"]]
    given = {
        "trip": {key: scenario["trip"][key] for key in ("start_date", "end_date")},
        "group_budget_ils": scenario["group_budget_ils"],
        "travelers": [shown(person, TRAVELER_FIELDS) for person in scenario["travelers"]],
        "destination_facts": facts,
        "transport": {city: running_transport(scenario, city) for city in legal},
        "not_shown_to_you": left_out(scenario),
        "hotels": [hotel for hotel in World().hotels.values() if hotel["city"] in legal],
    }
    if previous:
        given.update(previous_answer=previous, veto_instruction=instruction)
    elif instruction:
        given["instruction"] = instruction
    return given


def left_out(scenario: dict) -> str:
    """Say which options the code did not give the agent, so that it does not call one the only option."""
    text = ("יש עוד נסיעות. הקוד הסיר כל נסיעה שיש לידה נסיעה אחרת שלא יקרה ממנה, "
            "לא מקצרת את הזמן ביעד, וטובה ממנה באחד מהשניים")
    if len(scenario["destinations_allowed"]) == 1:
        text += ". יש עוד יעדים, והם נבדקים בחלופות אחרות"
    return text


def choose_bookings(scenario: dict, relaxes: Iterable[str] = (), previous: Optional[dict] = None,
                    instruction: Optional[str] = None) -> Result:
    """Run the agent. The output is its choice; build_plan turns it into plan parts.

    relaxes lists the rules that an alternative gives up.
    previous and instruction are its last answer and what to fix in it.
    Without a previous answer, instruction is a request for a new one.
    Raises NoLegalDestination without asking the model if there is nothing to choose from, and
    LLMError if there is no valid answer.
    """
    facts = destination_facts(scenario, relaxes)
    legal = [row["destination"] for row in facts if row["legal"]]
    if not legal:
        raise NoLegalDestination(facts)

    def handle(choice: Choice) -> tuple[dict, None]:
        check_choice(choice, scenario, legal)
        return choice.model_dump(), None

    return run_agent(PROMPT, build_input(scenario, facts, previous, instruction), Choice, handle)


def build_plan(choice: dict, scenario: dict) -> dict:
    """Return the choice as plan parts, with the dates, the documents and the official cost."""
    plan = build_bookings(scenario, choice["destination"], choice["outbound_id"], choice["return_id"], choice["rooms"])
    cost = compute_cost(plan, scenario)
    return {**plan, "budget": {"total": cost["total"], "by_category": cost["by_category"]}}


def check_choice(choice: Choice, scenario: dict, legal: list[str]) -> None:
    """Raise WrongStep if the choice cannot be booked. Budgets and steps are left to the rules checker."""
    if choice.destination not in legal:
        raise WrongStep(f"היעד {choice.destination} לא מותר לפי דף העובדות. היעדים המותרים: {', '.join(legal)}")
    plan = build_bookings(scenario, choice.destination, choice.outbound_id, choice.return_id,
                          [room.model_dump() for room in choice.rooms])
    problems = check_structure(plan, scenario) + check_schedule(plan, scenario)
    if problems:
        raise WrongStep("; ".join(problem["message"] for problem in problems))
