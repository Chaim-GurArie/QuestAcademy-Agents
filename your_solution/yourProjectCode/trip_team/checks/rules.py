"""The rules checker's four tools. Each returns a list of violations, empty if the plan is fine."""
import re
from datetime import date, timedelta
from typing import Iterable, Optional

from ..official import compute_cost
from ..readable import as_dicts
from .plan_reader import DIRECTIONS, PlanReader, to_clock, to_minutes, violation

BUFFERS = {"flight": "flight_checkin_buffer_min", "bus": "bus_buffer_min"}
FIXED_DEPARTURE = re.compile(r"יציאה אחת ביום\D*(\d{1,2}:\d{2})")


def check_budget(plan: dict, scenario: dict, relaxes: Iterable[str] = ()) -> list[dict]:
    """Check the group budget and the personal caps, with the official cost.

    They are two rules: relaxing budget keeps the personal caps, and personal_budget is relaxed apart.
    """
    cost = compute_cost(plan, scenario)
    if cost is None:
        return [violation("cost_unknown", "אי אפשר לחשב את עלות התוכנית", None, scenario["group_budget_ils"])]
    found = []
    total, limit = cost["total"], scenario["group_budget_ils"]
    if total > limit and "budget" not in relaxes:
        found.append(violation("group_budget", f"העלות {total} חורגת מהתקציב הקבוצתי {limit}", total, limit))
    for person in scenario["travelers"]:
        own, cap = cost["per_traveler"].get(person["id"], 0), person["personal_budget_ils"]
        if cap is not None and own > cap and "personal_budget" not in relaxes:
            found.append(violation("personal_budget", f"העלות של {person['name']} היא {own}, והתקרה האישית היא {cap}",
                                   own, cap, person["id"]))
    return found


def check_documents(plan: dict, scenario: dict, relaxes: Iterable[str] = ()) -> list[dict]:
    """Check who travels, the destination, the passports and the entry documents."""
    reader = PlanReader(plan, scenario)
    found = []
    if "everyone_travels" not in relaxes:
        found += [violation("everyone_travels", f"התוכנית לא כוללת את {person['name']}", False, True, one)
                  for one, person in reader.everyone.items() if one not in reader.going]
    allowed, destination = scenario["destinations_allowed"], reader.destination
    if not destination or reader.city not in allowed:
        return found + [violation("destination", f"היעד {reader.city} לא מותר בתרחיש", reader.city, allowed)]
    if scenario.get("abroad_only") and not destination["abroad"] and "abroad_only" not in relaxes:
        found.append(violation("abroad_only", f"{destination['name']}: היעד בארץ, וצריך יעד בחו\"ל",
                               reader.city, "abroad"))

    if destination["passport"] and "passport" not in relaxes:
        needed = passport_needed_until(destination["passport"], reader.end)
        for one, person in reader.going.items():
            if date.fromisoformat(person["passport_expires"]) < needed:
                found.append(violation(
                    "passport", f"הדרכון של {person['name']} בתוקף עד {person['passport_expires']}, "
                    f"והיעד דורש תוקף עד {needed} לפחות", person["passport_expires"], str(needed), one))

    held = {(row.get("doc_id"), person["id"])
            for row in as_dicts(plan.get("documents")) if isinstance(row.get("doc_id"), str)
            for person in reader.people(row)}
    for document in destination["documents"]:
        name = reader.world.rules["documents"][document]["name"]
        found += [violation("document", f"ל{person['name']} חסר {name}", None, document, one, document)
                  for one, person in reader.going.items() if (document, one) not in held]
    return found


def add_months(day: date, months: int) -> date:
    """Return the same day some months later, or the last day of that month if it is shorter."""
    years, month = divmod(day.month - 1 + months, 12)
    first = date(day.year + years, month + 1, 1)
    last = (first + timedelta(days=31)).replace(day=1) - timedelta(days=1)
    return first.replace(day=min(day.day, last.day))


def passport_needed_until(rule: dict, end: date) -> date:
    """Return the first expiry date that the destination's passport rule accepts."""
    if rule["type"] == "schengen":
        return add_months(end, rule["min_validity_months_after_departure"])
    if rule["type"] == "valid_through_stay":
        return end
    raise ValueError(f"Unknown passport rule in rules.json: {rule['type']}")


def hotel_time(transport: dict, rules: dict) -> int:
    """Return the minute at which the group reaches the hotel, or must leave it on the way back."""
    if transport["direction"] not in DIRECTIONS or transport["mode"] not in BUFFERS:
        raise ValueError(f"Unknown direction or mode in transport.json: {transport['id']}")
    transfer = rules["destinations"][transport["city"]]["transfer_min"]
    if transport["direction"] == "outbound":
        return to_minutes(transport["arrive"]) + transfer
    return to_minutes(transport["depart"]) - rules["timing"][BUFFERS[transport["mode"]]] - transfer


def open_hours(activity: dict, weekday: str) -> Optional[tuple[str, str]]:
    """Return when the activity opens and closes on a weekday, or None if it is closed."""
    if weekday not in activity["days"]:
        return None
    return tuple(activity["hours_override"].get(weekday) or (activity["open"], activity["close"]))


def check_schedule(plan: dict, scenario: dict, relaxes: Iterable[str] = ()) -> list[dict]:
    """Check days, opening hours, arrival and departure times, and overlaps. No rule here can be relaxed."""
    reader = PlanReader(plan, scenario)
    found = []
    ready, leave = {}, {}  # traveler id -> minute of the first or last day
    for item, day, people in reader.tickets():
        outbound = item["direction"] == "outbound"
        trip_day = reader.start if outbound else reader.end
        if reader.weekday(day) not in item["days"]:
            found.append(violation("transport_day", f"{item['name']} לא פועל ביום {reader.day_name(day)}",
                                   reader.weekday(day), item["days"], item=item["id"]))
        if day != trip_day:
            found.append(violation("transport_date", f"{item['name']} צריך להיות ב-{trip_day} ולא ב-{day}",
                                   str(day), str(trip_day), item=item["id"]))
        for person in people:
            (ready if outbound else leave)[person["id"]] = hotel_time(item, reader.world.rules)

    busy = {}  # (traveler id, date) -> earlier activities
    for item, day, start, end, people in reader.visits():
        hours = f"{to_clock(start)}-{to_clock(end)}"
        opening = open_hours(item, reader.weekday(day))
        if not opening:
            found.append(violation("closed_day", f"{item['name']} סגור ביום {reader.day_name(day)}",
                                   reader.weekday(day), item["days"], item=item["id"]))
        else:
            found += check_hours(item, *opening, start, end)
        for person in people:
            one, name = person["id"], person["name"]
            if day == reader.start and start < ready.get(one, 0):
                found.append(violation("before_arrival", f"{item['name']} מתחיל לפני ש{name} במלון",
                                       to_clock(start), to_clock(ready[one]), one, item["id"]))
            if day == reader.end and one in leave and end > leave[one]:
                found.append(violation("after_departure", f"{item['name']} נגמר אחרי הזמן שבו {name} בדרך חזרה",
                                       to_clock(end), to_clock(leave[one]), one, item["id"]))
            for other, other_start, other_end in busy.get((one, day), []):
                if start < other_end and other_start < end:
                    found.append(violation(
                        "overlap", f"ל{name} שתי פעילויות באותו זמן ב-{day}: {other['name']}, {item['name']}",
                        hours, f"{other['id']} {to_clock(other_start)}-{to_clock(other_end)}", one, item["id"]))
            busy.setdefault((one, day), []).append((item, start, end))
    return found


def check_hours(item: dict, opens: str, closes: str, start: int, end: int) -> list[dict]:
    """Check one activity against its opening hours, its duration and its fixed departure time."""
    found = []
    if start < to_minutes(opens) or end > to_minutes(closes):
        found.append(violation("opening_hours", f"{item['name']} פתוח באותו יום בשעות {opens}-{closes}",
                               f"{to_clock(start)}-{to_clock(end)}", f"{opens}-{closes}", item=item["id"]))
    if end - start < item["duration_min"]:
        found.append(violation("duration", f"{item['name']} נמשך לפחות {item['duration_min']} דקות",
                               end - start, item["duration_min"], item=item["id"]))
    # Written only in the notes, so the official validator does not check it.
    departure = FIXED_DEPARTURE.search(item["notes"])
    if departure and start != to_minutes(departure[1]):
        found.append(violation("fixed_departure", f"{item['name']}: יציאה אחת ביום, בשעה {departure[1]}",
                               to_clock(start), departure[1], item=item["id"]))
    return found


def check_access(plan: dict, scenario: dict, relaxes: Iterable[str] = ()) -> list[dict]:
    """Check steps in hotels and activities, and vegetarian food. No rule here can be relaxed."""
    reader = PlanReader(plan, scenario)
    found = []
    visits = [(item, people) for item, _, _, _, people in reader.visits()]
    for item, people in [*reader.rooms(), *visits]:
        for person in people:
            most = person["max_steps"]
            if most is not None and item["steps"] > most:
                found.append(violation(
                    "steps", f"{item['name']}: {item['steps']} מדרגות, והמקסימום של {person['name']} הוא {most}",
                    item["steps"], most, person["id"], item["id"]))
    for item, people in visits:
        for person in people:
            if person["dietary"] not in (None, "vegetarian"):
                raise ValueError(f"Unknown dietary rule in the scenario: {person['dietary']}")
            if person["dietary"] and item["category"] == "food" and not item["vegetarian_ok"]:
                found.append(violation("vegetarian", f"{item['name']} לא מתאים לצמחונים, ו{person['name']} ברשימה",
                                       False, True, person["id"], item["id"]))
    return found
