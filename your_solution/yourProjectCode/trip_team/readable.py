"""Turn a trip_plan into Hebrew Markdown for people. Built in code only, from the task data."""
import re
from datetime import date
from typing import Any

from .official import compute_cost
from .world import World

MISSING = "חסר בתוכנית"
NOT_IN_DATA = "(לא בנתונים)"

ROOMS = {"single": "חדר יחיד", "double": "חדר זוגי"}
CATEGORIES = {"transport": "תחבורה", "lodging": "לינה", "activities": "פעילויות",
              "documents": "מסמכים", "local_transport": "תחבורה מקומית"}
CONSTRAINTS = {"budget": "התקציב", "passport": "כלל הדרכון",
               "abroad_only": "יעד בחו\"ל בלבד", "everyone_travels": "כולם נוסעים"}
FIELDS = {"logistics_reason": "נימוק הלוגיסטיקה", "tradeoffs": "ויתורים", "meal_possible": "ארוחה אפשרית",
          "wish_met": "רצון שהתקיים", "group_budget_left": "יתרת הקבוצה"}


def as_list(value: Any) -> list:
    """Return value if it is a list, otherwise an empty list."""
    return value if isinstance(value, list) else []


def as_dicts(value: Any) -> list[dict]:
    """Return the list with every broken item as an empty dict, so its fields show as missing."""
    return [item if isinstance(item, dict) else {} for item in as_list(value)]


def text(value: Any) -> str:
    """Return the value on one line, or MISSING if it is empty."""
    return " ".join(str(value).split()) if value not in (None, "", [], {}) else MISSING


def label(names: dict, key: Any) -> str:
    """Return the name of an id. An unknown id is shown as is and marked."""
    if text(key) == MISSING:
        return MISSING
    return names.get(str(key)) or f"{text(key)} {NOT_IN_DATA}"


def money(value: Any) -> str:
    """Format an amount in shekels."""
    return f'{value:,.0f} ש"ח' if isinstance(value, (int, float)) else text(value)


class PlanWriter:
    """Writes the plans of one scenario as lines of text."""

    def __init__(self, scenario: dict) -> None:
        self.scenario = scenario
        self.world = World()
        self.travelers = {person["id"]: person["name"] for person in scenario["travelers"]}

    def in_words(self, value: Any) -> str:
        """Return a model's text on one line, with names instead of the ids and field names it mentions."""
        names = {**FIELDS, **{key: '"' + item["name"].replace('"', "") + '"' for items in (
            self.world.activities, self.world.hotels, self.world.transport) for key, item in items.items()}}
        # A Hebrew prefix is joined to a name without its hyphen.
        return re.sub(r"(?:(?<=[א-ת])-)?([A-Za-z]+(?:[-_][A-Za-z0-9]+)+|tradeoffs)",
                      lambda found: names.get(found[1], found[0]), text(value))

    def day(self, value: Any) -> str:
        """Format an ISO date with its weekday. A broken date is shown as is."""
        try:
            parsed = date.fromisoformat(value)
        except (TypeError, ValueError):
            return text(value)
        weekday = list(self.world.rules["days"].values())[parsed.isoweekday() % 7]
        return f"יום {weekday}, {parsed.day}.{parsed.month}.{parsed.year}"

    def going(self, plan: dict) -> list:
        """Return the ids of the plan's travelers. The default is everyone in the scenario."""
        return as_list(plan.get("traveler_ids")) or list(self.travelers)

    def people(self, ids: Any, plan: dict) -> str:
        """Return the names, or "כולם" if they are all the plan's travelers."""
        ids = [str(one) for one in as_list(ids)]
        if ids and set(ids) == set(map(str, self.going(plan))):
            return "כולם"
        return ", ".join(label(self.travelers, one) for one in ids) or MISSING

    def transport(self, plan: dict) -> list[str]:
        """One line per ticket."""
        names = {key: item["name"] for key, item in self.world.transport.items()}
        lines = ["", "**תחבורה**"]
        for ticket in as_dicts(plan.get("transport")):
            key = ticket.get("transport_id")
            item = self.world.transport.get(str(key))
            hours = f", {item['depart']}-{item['arrive']}" if item else ""
            lines.append(f"- {self.day(ticket.get('date'))}{hours}: {label(names, key)}. "
                         f"נוסעים: {self.people(ticket.get('traveler_ids'), plan)}")
        return lines if len(lines) > 2 else lines + [f"- {MISSING}"]

    def lodging(self, plan: dict) -> list[str]:
        """One line per hotel, and under it one line per room."""
        hotels = {key: item["name"] for key, item in self.world.hotels.items()}
        lines = ["", "**לינה**"]
        for stay in as_dicts(plan.get("lodging")):
            lines.append(f"- {label(hotels, stay.get('hotel_id'))}. "
                         f"כניסה: {self.day(stay.get('check_in'))}. יציאה: {self.day(stay.get('check_out'))}")
            rooms = [f"  - {label(ROOMS, room.get('room_type'))}: {self.people(room.get('traveler_ids'), plan)}"
                     for room in as_dicts(stay.get("rooms"))]
            lines += rooms or [f"  - חדרים: {MISSING}"]
        return lines if len(lines) > 2 else lines + [f"- {MISSING}"]

    def days(self, plan: dict) -> list[str]:
        """Each day with its activities."""
        activities = {key: item["name"] for key, item in self.world.activities.items()}
        lines = []
        for day in as_dicts(plan.get("days")):
            lines += ["", f"**{self.day(day.get('date'))}**"]
            items = [f"- {text(item.get('start'))}-{text(item.get('end'))}: {label(activities, item.get('activity_id'))}. "
                     f"משתתפים: {self.people(item.get('traveler_ids'), plan)}"
                     for item in as_dicts(day.get("items"))]
            nothing = "אין פעילויות" if day.get("items") == [] else f"פעילויות: {MISSING}"
            lines += items or [f"- {nothing}"]
        return lines or ["", "**ימים**", f"- {MISSING}"]

    def documents(self, plan: dict) -> list[str]:
        """One line per document. No section if the plan lists none."""
        names = {key: item["name"] for key, item in self.world.rules["documents"].items()}
        lines = [f"- {label(names, item.get('doc_id'))}: {self.people(item.get('traveler_ids'), plan)}"
                 for item in as_dicts(plan.get("documents"))]
        return ["", "**מסמכים**", *lines] if lines else []

    def cost(self, plan: dict) -> list[str]:
        """The cost computed from the data against the budget, and the plan's own total if it differs."""
        lines = ["", "**עלות**"]
        budget = plan.get("budget")
        claimed = budget.get("total") if isinstance(budget, dict) else None
        computed = compute_cost(plan, self.scenario)
        if computed is None:
            return lines + ["- אי אפשר לחשב את העלות מהנתונים", f"- הסכום שכתוב בתוכנית: {money(claimed)}"]
        total = computed["total"]
        lines.append(f"- {money(total)} מתוך תקציב של {money(self.scenario['group_budget_ils'])}")
        lines.append("- פירוט: " + ", ".join(f"{CATEGORIES[key]} {money(value)}"
                                             for key, value in computed["by_category"].items()))
        for person in self.scenario["travelers"]:
            if person["personal_budget_ils"] is not None and person["id"] in computed["per_traveler"]:
                lines.append(f"- {person['name']}: {money(computed['per_traveler'][person['id']])} "
                             f"מתוך תקרה אישית של {money(person['personal_budget_ils'])}")
        # The official validator also accepts a difference of 1.
        if not isinstance(claimed, (int, float)) or not abs(claimed - total) <= 1:
            lines.append(f"- שימו לב: הסכום שכתוב בתוכנית שונה מהחישוב: {money(claimed)}")
        return lines

    def tradeoffs(self, plan: dict) -> list[str]:
        """The wishes that were not met, with the decision and the reason."""
        lines = ["", "**ויתורים**"]
        who = {}  # The same words about several travelers are written once.
        for item in as_dicts(plan.get("tradeoffs")):
            words = tuple(self.in_words(item.get(key)) for key in ("issue", "decision", "reason"))
            who.setdefault(words, []).extend([item["traveler_id"]] if item.get("traveler_id") else [])
        for (issue, decision, reason), travelers in who.items():
            lines += [f"- {issue}" + (f" ({', '.join(label(self.travelers, one) for one in travelers)})" if travelers else ""),
                      f"  - החלטה: {decision}", f"  - סיבה: {reason}"]
        return lines if len(lines) > 2 else lines + ["- לא נרשמו"]

    def itinerary(self, plan: dict) -> list[str]:
        """The whole plan, or its destination and a note if there is no plan."""
        destinations = {key: item["name"] for key, item in self.world.rules["destinations"].items()}
        lines = [f"- יעד: {label(destinations, plan.get('destination'))}"]
        if not any(plan.get(key) for key in ("transport", "lodging", "days")):
            return lines + ["- אין תוכנית מפורטת: חסרות תחבורה, לינה ופעילויות"]
        lines.append("- נוסעים: " + ", ".join(label(self.travelers, one) for one in self.going(plan)))
        lines += self.transport(plan) + self.lodging(plan) + self.days(plan) + self.documents(plan)
        unknown = any(NOT_IN_DATA in line for line in lines)
        lines += self.cost(plan)
        if unknown:
            lines.append("- פריטים שלא נמצאו בנתונים לא נכללים בחישוב")
        return lines + self.tradeoffs(plan)

    def infeasible(self, plan: dict) -> list[str]:
        """What cannot be met, the question for the human and the alternatives."""
        lines = ["", "## אילוצים שלא מתקיימים"]
        lines += [f"- {self.in_words(item)}" for item in as_list(plan.get("violated_constraints"))] or [f"- {MISSING}"]
        lines += ["", "## שאלה להחלטה", self.in_words(plan.get("question_for_human"))]
        alternatives = as_dicts(plan.get("alternatives"))
        for number, option in enumerate(alternatives, 1):
            relaxes = ", ".join(label(CONSTRAINTS, item) for item in as_list(option.get("relaxes")))
            lines += ["", f"## חלופה {number}", f"- האילוץ שמשתחרר: {relaxes or MISSING}", *self.itinerary(option)]
        return lines if alternatives else lines + ["", "## חלופות", f"- {MISSING}"]


def render_plan(plan: Any, scenario: dict) -> str:
    """Return the plan as Hebrew Markdown. A partial or broken plan is shown with its gaps marked."""
    trip = scenario["trip"]
    writer = PlanWriter(scenario)
    lines = [f"# {scenario['title']}",
             f"- תאריכים: {writer.day(trip['start_date'])} עד {writer.day(trip['end_date'])}"]
    if not isinstance(plan, dict):
        return "\n".join(lines + ["- התשובה אינה תוכנית"])
    if plan.get("status") == "infeasible":
        lines.append("- תשובת הסוכן: אי אפשר לעמוד בכל האילוצים")
        # An infeasible answer does not need a plan of its own, so only what it has is shown.
        if any(plan.get(key) for key in ("destination", "transport", "lodging", "days")):
            lines += writer.itinerary(plan)
        return "\n".join(lines + writer.infeasible(plan))
    status = "יש תוכנית" if plan.get("status") == "feasible" else text(plan.get("status"))
    lines.append(f"- תשובת הסוכן: {status}")
    if plan.get("question_for_human"):
        lines += ["", "## שאלה להחלטה", writer.in_words(plan["question_for_human"]), "", "## התוכנית"]
    return "\n".join(lines + writer.itinerary(plan))
