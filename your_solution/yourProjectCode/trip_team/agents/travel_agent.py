"""The travel agent's two decisions: who fixes a rejected plan, and what to ask the human.

The code runs the team, counts the rounds and builds the alternatives. See flow.py.
"""
import json
import re
from typing import Literal

from pydantic import Field

from ..relaxations import ENOUGH
from ..world import World
from .base import AGENTS, Form, Result, WrongStep, run_agent

PROMPT = AGENTS / "travel-agent" / "agent.md"
SMALLEST_AMOUNT = 100  # smaller numbers in the question are often counts, and are not checked
CAN_FIX = {"logistics": "יעד, נסיעות, מלונות, חדרים והנימוק לבחירה שלהם",
           "itinerary": "פעילויות, ארוחות, שעות, משתתפים וההסברים ב-tradeoffs"}
WRITTEN_BY = {"logistics_reason": "logistics", "tradeoffs": "itinerary"}


class Order(Form):
    """Who fixes the plan, and how."""
    send_to: Literal["logistics", "itinerary"]
    instruction: str = Field(description="מה לתקן, קצר וברור, כולל כל הבעיות")


class Question(Form):
    """What the human has to decide."""
    alternatives: list[int] = Field(description="מספרי החלופות שנבחרו, לפחות שתיים")
    question_for_human: str = Field(description="שאלה אחת, שמסבירה על מה מוותרים בכל חלופה")


def route_veto(vetoed_by: str, problems: list[dict], context: dict) -> Result:
    """Choose who fixes the problems. context is added to the input as it is."""
    writers = {WRITTEN_BY.get(problem.get("wrong_explanation")) for problem in problems}
    only_writer = writers.pop() if len(writers) == 1 else None
    given = {"task": "התוכנית נפסלה", "vetoed_by": vetoed_by, "problems": problems, "who_can_fix": CAN_FIX, **context}

    def handle(order: Order) -> tuple[dict, None]:
        if not order.instruction.strip():
            raise WrongStep("חסרה הוראה")
        if only_writer and order.send_to != only_writer:
            raise WrongStep(f"רק {only_writer} יכול לתקן את ההסבר שכתב")
        check_ids(order.instruction)
        return order.model_dump(), None

    return run_agent(PROMPT, given, Order, handle)


def ask_human(problems: list[str], alternatives: list[dict], trip: dict) -> Result:
    """Choose alternatives and write one question. Each alternative has a number, and was already checked."""
    given = {"task": "אין תוכנית מותרת", "problems": problems, "trip": trip, "alternatives": alternatives}

    def handle(question: Question) -> tuple[dict, None]:
        chosen, text = question.alternatives, question.question_for_human
        if len(set(chosen)) != len(chosen) or len(chosen) < ENOUGH or not set(chosen) <= {
                row["number"] for row in alternatives}:
            raise WrongStep(f"צריך לפחות {ENOUGH} מספרים שונים מתוך alternatives")
        if text.count("?") != 1:
            raise WrongStep("צריך שאלה אחת בדיוק, עם סימן שאלה אחד")
        # The published document numbers the chosen alternatives again, from 1.
        if chosen != list(range(1, len(chosen) + 1)) and re.search(r"(?<![\d,])\d(?![\d,]*\d)", text):
            raise WrongStep("המספרים של החלופות ישתנו אחרי הבחירה. כתוב את השאלה בלי מספרים של חלופות, לפי היעד")
        check_ids(text)
        unknown = numbers(text) - numbers(json.dumps(given, ensure_ascii=False))
        if unknown:
            raise WrongStep(f"המספרים האלה לא מופיעים בקלט: {', '.join(map(str, sorted(unknown)))}")
        return question.model_dump(), None

    return run_agent(PROMPT, given, Question, handle)


def check_ids(text: str) -> None:
    """Raise WrongStep if the text names an id that is not in the data."""
    world = World()
    known = {*world.transport, *world.hotels, *world.activities}
    unknown = set(re.findall(r"\b[TAH]-[A-Z]{3}-\w+", text)) - known
    if unknown:
        raise WrongStep(f"המזהים האלה לא קיימים: {', '.join(sorted(unknown))}")


def numbers(text: str) -> set[int]:
    """Return the numbers in the text that may be amounts of money."""
    found = {int(number.replace(",", "")) for number in re.findall(r"\d{1,3}(?:,\d{3})+|\d+", text)}
    return {number for number in found if number >= SMALLEST_AMOUNT}
