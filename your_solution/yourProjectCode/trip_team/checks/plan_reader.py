"""Reads a plan next to its scenario and the data. Shared by all the checks."""
import re
from datetime import date
from typing import Any, Iterator, Optional

from ..readable import as_dicts, as_list
from ..world import World

DIRECTIONS = {"outbound": "הלוך", "return": "חזור"}


def violation(code: str, message: str, actual: Any, limit: Any,
              traveler: Optional[str] = None, item: Optional[str] = None) -> dict:
    """Return one broken rule. traveler and item are ids, or None if the rule is not about one."""
    return {"code": code, "traveler_id": traveler, "item_id": item,
            "actual": actual, "limit": limit, "message": message}


def find(table: dict, key: Any) -> Any:
    """Return table[key], or None if the key is unknown or is not text."""
    return table.get(key) if isinstance(key, str) else None


def to_date(value: Any) -> Optional[date]:
    """Parse YYYY-MM-DD. Return None if it is not a date."""
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def to_minutes(value: Any) -> Optional[int]:
    """Parse HH:MM into minutes. Return None if it is not a time."""
    match = re.fullmatch(r"(\d{1,2}):([0-5]\d)", value) if isinstance(value, str) else None
    return int(match[1]) * 60 + int(match[2]) if match else None


def to_clock(minutes: int) -> str:
    """Format minutes as HH:MM."""
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


class PlanReader:
    """A plan next to its scenario and the data. Yields only the well-formed items of the destination."""

    def __init__(self, plan: dict, scenario: dict) -> None:
        self.plan = plan
        self.scenario = scenario
        self.world = World()
        self.start = date.fromisoformat(scenario["trip"]["start_date"])
        self.end = date.fromisoformat(scenario["trip"]["end_date"])
        self.city = plan.get("destination")
        self.destination = find(self.world.rules["destinations"], self.city)
        self.everyone = {person["id"]: person for person in scenario["travelers"]}
        ids = as_list(plan.get("traveler_ids")) or list(self.everyone)
        self.going = {one: self.everyone[one] for one in ids if find(self.everyone, one)}

    def people(self, row: dict) -> list[dict]:
        """Return the plan's travelers listed in a row."""
        return [self.going[one] for one in as_list(row.get("traveler_ids")) if find(self.going, one)]

    def weekday(self, day: date) -> str:
        """Return the weekday as it is written in the data, for example "sun"."""
        return list(self.world.rules["days"])[day.isoweekday() % 7]

    def day_name(self, day: date) -> str:
        """Return the weekday in Hebrew, with the date."""
        return f"{self.world.rules['days'][self.weekday(day)]} ({day})"

    def local(self, table: dict, key: Any) -> Optional[dict]:
        """Return the item if it exists and is in the plan's destination."""
        item = find(table, key)
        return item if item and item["city"] == self.city else None

    def tickets(self) -> Iterator[tuple[dict, date, list[dict]]]:
        """Yield each ticket's transport, date and travelers."""
        for row in as_dicts(self.plan.get("transport")):
            item, day = self.local(self.world.transport, row.get("transport_id")), to_date(row.get("date"))
            if item and day:
                yield item, day, self.people(row)

    def rooms(self) -> Iterator[tuple[dict, list[dict]]]:
        """Yield the hotel and the travelers of each room."""
        for stay in as_dicts(self.plan.get("lodging")):
            hotel = self.local(self.world.hotels, stay.get("hotel_id"))
            if hotel:
                for room in as_dicts(stay.get("rooms")):
                    yield hotel, self.people(room)

    def visits(self) -> Iterator[tuple[dict, date, int, int, list[dict]]]:
        """Yield each activity with its date, start and end in minutes, and travelers."""
        for row in as_dicts(self.plan.get("days")):
            day = to_date(row.get("date"))
            for entry in as_dicts(row.get("items")):
                item = self.local(self.world.activities, entry.get("activity_id"))
                start, end = to_minutes(entry.get("start")), to_minutes(entry.get("end"))
                if item and day and start is not None and end is not None:
                    yield item, day, start, end, self.people(entry)
