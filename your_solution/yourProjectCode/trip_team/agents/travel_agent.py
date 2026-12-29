"""The travel agent's decisions: who fixes a rejected plan, and what to ask the human.

The code runs the team, counts the rounds and builds the alternatives. See flow.py.
"""
import json
import re
from typing import Literal

from pydantic import Field

from ..world import World
from .base import AGENTS, Form, Result, WrongStep, run_agent

PROMPT = AGENTS / "travel-agent" / "agent.md"
SMALLEST_AMOUNT = 100  # smaller numbers in the question are often counts, and are not checked
CAN_FIX = {"logistics": "יעד, נסיעות, מלונות, חדרים והנימוק לבחירה שלהם",
           "itinerary": "פעילויות, ארוחות, שעות, משתתפים וההסברים ב-tradeoffs"}
WRITTEN_BY = {"logistics_reason": "logistics", "tradeoffs": "itinerary"}


class Order(Form):
    """What one agent has to fix."""
    send_to: Literal["logistics", "itinerary"]
    instruction: str = Field(description="מה הסוכן הזה צריך לתקן, קצר וברור")


class Orders(Form):
    """Who fixes the plan, and how."""
    orders: list[Order] = Field(description="הוראה אחת או שתיים, לכל היותר אחת לכל סוכן. כל הבעיות חייבות להופיע")


class Question(Form):
    """What the human has to decide between the alternatives."""
    question_for_human: str = Field(description="שאלה אחת, שמסבירה על מה מוותרים בכל חלופה, מי נשאר בבית "
                                                "ומה מפסיד כל מטייל לפי travelers_lose")


class DisputeQuestion(Form):
    """What the human has to decide about a legal plan that the team did not agree on."""
    question_for_human: str = Field(description="שאלה אחת: מה נשאר במחלוקת, ומה אפשר לבחור")


def route_veto(vetoed_by: str, problems: list[dict], context: dict) -> Result:
    """Choose who fixes the problems. context is added to the input as it is."""
    writers = {WRITTEN_BY.get(problem.get("wrong_explanation")) for problem in problems}
    needed = writers - {None}
    given = {"task": "התוכנית נפסלה", "vetoed_by": vetoed_by, "problems": problems, "who_can_fix": CAN_FIX, **context}

    def handle(answer: Orders) -> tuple[dict, None]:
        sent = [order.send_to for order in answer.orders]
        if not sent or len(set(sent)) != len(sent):
            raise WrongStep("צריך הוראה אחת או שתיים, לכל היותר אחת לכל סוכן")
        if not all(order.instruction.strip() for order in answer.orders):
            raise WrongStep("חסרה הוראה")
        if needed - set(sent):
            raise WrongStep(f"רק {', '.join(sorted(needed - set(sent)))} יכול לתקן את ההסבר שכתב")
        if None not in writers and set(sent) - needed and needed:
            raise WrongStep(f"כל הבעיות הן הסברים של {', '.join(sorted(needed))}. אין מה לשלוח לסוכן אחר")
        for order in answer.orders:
            check_ids(order.instruction)
        return answer.model_dump(), None

    return run_agent(PROMPT, given, Orders, handle)


def ask_about_dispute(reason: str, problems: list[dict], plan: dict) -> Result:
    """Write one question about the problems that are left in a legal plan."""
    given = {"task": "אין הסכמה אחרי שלושה סבבים", "why_it_stopped": reason, "problems": problems,
             "plan": {key: plan[key] for key in ("destination", "days", "budget")},
             "choices": ["לאשר את התוכנית כמו שהיא", "לבקש לתקן את מה שנשאר פתוח לפני שמזמינים"]}

    def handle(question: DisputeQuestion) -> tuple[dict, None]:
        check_question(question.question_for_human, given)
        return question.model_dump(), None

    return run_agent(PROMPT, given, DisputeQuestion, handle)


def ask_human(problems: list[str], alternatives: list[dict], trip: dict) -> Result:
    """Write one question about all the alternatives. Each one has a number, and was already checked."""
    given = {"task": "אין תוכנית מותרת", "problems": problems, "trip": trip, "alternatives": alternatives}

    def handle(question: Question) -> tuple[dict, None]:
        text = question.question_for_human
        missing = {name for row in alternatives
                   for name in (row["destination"], *row["stays_home"], *row["over_personal_cap_by"],
                                *row["travelers_lose"]) if name not in text}
        if missing:
            raise WrongStep(f"השאלה צריכה להזכיר כל חלופה: היעד, מי נשאר בבית, מי חורג מהתקרה האישית "
                            f"ומה מפסיד כל מטייל שמופיע ב-travelers_lose. "
                            f"חסר: {', '.join(sorted(missing))}")
        check_question(text, given)
        return question.model_dump(), None

    return run_agent(PROMPT, given, Question, handle)


def check_question(text: str, given: dict) -> None:
    """Raise WrongStep if the text is not one question, or if it has an id or an amount that was not given."""
    if text.count("?") != 1:
        raise WrongStep("צריך שאלה אחת בדיוק, עם סימן שאלה אחד")
    check_ids(text)
    unknown = numbers(text) - numbers(json.dumps(given, ensure_ascii=False))
    if unknown:
        raise WrongStep(f"המספרים האלה לא מופיעים בקלט: {', '.join(map(str, sorted(unknown)))}")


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
