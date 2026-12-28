"""Checks that a plan is built correctly. Run by code after each planner's answer."""
from collections import Counter
from datetime import date, timedelta
from typing import Any, Optional

from ..readable import as_dicts, as_list
from .plan_reader import DIRECTIONS, PlanReader, find, to_date, to_minutes, violation


def check_structure(plan: Any, scenario: dict) -> list[dict]:
    """Return what is broken in the plan. Works on a partial or broken plan too."""
    if not isinstance(plan, dict):
        return [violation("not_a_plan", "התשובה אינה תוכנית", type(plan).__name__, "object")]
    return StructureCheck(plan, scenario).run()


class StructureCheck:
    """One run over a plan. Collects the violations in the order of the plan's fields."""

    def __init__(self, plan: dict, scenario: dict) -> None:
        self.plan = plan
        self.reader = PlanReader(plan, scenario)
        self.world = self.reader.world
        self.found = []

    def run(self) -> list[dict]:
        """Check every part of the plan."""
        self.check_destination()
        self.check_travelers()
        self.check_transport()
        self.check_lodging()
        self.check_days()
        self.check_document_ids()
        return self.found

    # The parts of the plan

    def check_destination(self) -> None:
        """The destination exists."""
        city = self.reader.city
        if not self.reader.destination:
            self.report("unknown_id", f"היעד {city} לא קיים בנתונים", city, list(self.world.rules["destinations"]))

    def check_travelers(self) -> None:
        """The plan's own list has only travelers of the scenario."""
        self.rows(self.plan, "traveler_ids")
        everyone = self.reader.everyone
        for one in as_list(self.plan.get("traveler_ids")):
            if not find(everyone, one):
                self.report("unknown_traveler", f"המטייל {one} לא נמצא בתרחיש", one, list(everyone))

    def check_transport(self) -> None:
        """Each traveler has exactly one ticket each way."""
        tickets = Counter()
        for row in self.rows(self.plan, "transport"):
            item = self.local(self.world.transport, row.get("transport_id"))
            self.day_of(row, "date", item and item["id"])
            for one in self.people(row, item and item["id"]):
                if item:
                    tickets[one, item["direction"]] += 1
        for one, person in self.reader.going.items():
            for direction, name in DIRECTIONS.items():
                count = tickets[one, direction]
                if count != 1:
                    self.report(f"{direction}_ticket", f"ל{person['name']} יש {count} כרטיסי {name}, וצריך בדיוק אחד",
                                count, 1, traveler=one)

    def check_lodging(self) -> None:
        """Each traveler has exactly one bed every night of the trip."""
        beds = Counter()  # (traveler id, night) -> beds
        for stay in self.rows(self.plan, "lodging"):
            beds.update(self.beds_in(stay))
        start = self.reader.start
        for one, person in self.reader.going.items():
            for night in range((self.reader.end - start).days):
                day = start + timedelta(days=night)
                count = beds[one, day]
                if count != 1:
                    self.report("bed", f"ל{person['name']} יש {count} מיטות בלילה של {day}, וצריך בדיוק אחת",
                                count, 1, traveler=one)

    def beds_in(self, stay: dict) -> list[tuple[str, date]]:
        """Check one hotel stay and return its beds: a traveler id and a night for each."""
        hotel = self.local(self.world.hotels, stay.get("hotel_id"))
        hotel_id = hotel and hotel["id"]
        first, last = self.day_of(stay, "check_in", hotel_id), self.day_of(stay, "check_out", hotel_id)
        nights = []
        if first and last:
            self.inside(first, last, hotel_id)
            if last <= first:
                self.report("stay_dates", "היציאה מהמלון חייבת להיות אחרי הכניסה", str(last), str(first), item=hotel_id)
            nights = [first + timedelta(days=night) for night in range((last - first).days)]
        beds = []
        for room in self.rows(stay, "rooms"):
            guests = self.people(room, hotel_id)
            if self.check_room(room, hotel) and hotel:
                beds += [(one, night) for one in guests for night in nights]
        return beds

    def check_room(self, room: dict, hotel: Optional[dict]) -> bool:
        """Check the room's capacity. Return False if the hotel has no such room type."""
        kind = room.get("room_type")
        hotel_id = hotel and hotel["id"]
        if hotel and not find(hotel["room_price_per_night"], kind):
            self.report("room_type", f"{hotel['name']}: אין חדר מסוג {kind}", kind,
                        list(hotel["room_price_per_night"]), item=hotel_id)
            return False
        most, count = find(self.world.rules["room_types"], kind), len(as_list(room.get("traveler_ids")))
        if most and count > most:
            self.report("room_capacity", f"בחדר {kind} יש {count} אנשים, ומותר {most}", count, most, item=hotel_id)
        return True

    def check_days(self) -> None:
        """Each activity exists and has valid times, on a day of the trip."""
        for row in self.rows(self.plan, "days"):
            day = self.day_of(row, "date")
            if day:
                self.inside(day, day)
            for entry in self.rows(row, "items"):
                item = self.local(self.world.activities, entry.get("activity_id"))
                self.people(entry, item and item["id"])
                for key in ("start", "end"):
                    if to_minutes(entry.get(key)) is None:
                        self.report("bad_time", f"השעה {entry.get(key)} בשדה {key} לא תקינה", entry.get(key), "HH:MM",
                                    item=item and item["id"])

    def check_document_ids(self) -> None:
        """Each document exists."""
        for row in self.rows(self.plan, "documents"):
            key = row.get("doc_id")
            if not find(self.world.rules["documents"], key):
                self.report("unknown_id", f"המסמך {key} לא קיים בנתונים", key)
            self.people(row)

    # Reading one field, and reporting it if it is broken

    def report(self, code: str, message: str, actual: Any, limit: Any = None, **ids: Optional[str]) -> None:
        """Add a violation."""
        self.found.append(violation(code, message, actual, limit, **ids))

    def rows(self, parent: dict, key: str) -> list[dict]:
        """Return the list in a field. Report a field that is not a list; a missing one is empty."""
        value = parent.get(key)
        if value is not None and not isinstance(value, list):
            self.report("not_a_list", f"השדה {key} צריך להיות רשימה", type(value).__name__, "list")
        return as_dicts(value)

    def people(self, row: dict, item: Optional[str] = None) -> list[str]:
        """Return the known travelers of a row and report the others."""
        self.rows(row, "traveler_ids")
        going = self.reader.going
        for one in as_list(row.get("traveler_ids")):
            if not find(going, one):
                self.report("unknown_traveler", f"המטייל {one} לא נמצא בתוכנית", one, list(going), item=item)
        return [person["id"] for person in self.reader.people(row)]

    def local(self, table: dict, key: Any) -> Optional[dict]:
        """Return the item, or report that it is unknown or in another destination."""
        item, city = find(table, key), self.reader.city
        if not item:
            self.report("unknown_id", f"המזהה {key} לא קיים בנתונים", key)
        elif item["city"] != city:
            self.report("other_destination", f"{item['name']} לא נמצא ביעד שנבחר", item["city"], city, item=key)
            return None
        return item

    def day_of(self, row: dict, key: str, item: Optional[str] = None) -> Optional[date]:
        """Return the date in a field, or report that it is broken."""
        day = to_date(row.get(key))
        if not day:
            self.report("bad_date", f"התאריך {row.get(key)} בשדה {key} לא תקין", row.get(key), "YYYY-MM-DD", item=item)
        return day

    def inside(self, first: date, last: date, item: Optional[str] = None) -> None:
        """Report dates outside the trip."""
        start, end = self.reader.start, self.reader.end
        if first < start or last > end:
            self.report("outside_trip", f"{first} עד {last} חורג מתאריכי הטיול", f"{first} - {last}",
                        f"{start} - {end}", item=item)
