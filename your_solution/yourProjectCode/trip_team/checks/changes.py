"""Tries a fix on a copy of the plan."""
import copy
from typing import Any, Callable

from ..world import World
from .plan_reader import find, to_clock, to_date, to_minutes


def apply_change(plan: dict, change: dict) -> dict:
    """Return a changed copy of a plan that passed check_structure.

    change has these fields, and an empty one counts as missing:
      remove, add: ids of activities, transport or hotels. Both together are a swap.
      date, start, traveler_ids: of the added item. In a swap, a missing one is taken from the removed item.
    With remove alone, date picks the day. traveler_ids limits a removal or a swap to those travelers.
    A hotel can only be swapped, with its dates and rooms. The plan's budget.total is not updated.
    Raises ValueError with the reason if the change cannot be applied.
    """
    change = {key: value for key, value in change.items() if value not in (None, "", [])}
    unknown = set(change) - {"remove", "add", "date", "start", "traveler_ids"}
    if unknown:
        raise ValueError(f"Unknown fields in the change: {sorted(unknown)}")
    kinds = {find_kind(change[key]) for key in ("remove", "add") if key in change}
    if len(kinds) != 1:
        raise ValueError("A change needs remove, add, or both of the same kind")
    if "date" in change and not to_date(change["date"]):
        raise ValueError(f"Not a date: {change['date']}")
    if not isinstance(change.get("traveler_ids", []), list):
        raise ValueError("traveler_ids must be a list")
    plan = copy.deepcopy(plan)
    kind = kinds.pop()
    if "start" in change and kind != "activities":
        raise ValueError("Only an activity has a start time")
    {"activities": change_activity, "transport": change_ticket, "hotels": change_hotel}[kind](plan, change)
    return plan


def find_kind(key: Any) -> str:
    """Return which data file an id belongs to."""
    world = World()
    for kind in ("activities", "transport", "hotels"):
        if find(getattr(world, kind), key):
            return kind
    raise ValueError(f"Unknown id: {key}")


def pick(rows: list[tuple[str, dict]], change: dict, travelers_of: Callable[[dict], list]) -> tuple[str, dict]:
    """Return the date and the row to remove, out of all the rows with the removed id."""
    wanted = change.get("traveler_ids", [])
    rows = [(day, row) for day, row in rows if set(wanted) <= set(travelers_of(row))]
    same_day = [(day, row) for day, row in rows if day == change.get("date")]
    if same_day or ("date" in change and "add" not in change):
        rows = same_day
    if len(rows) != 1:
        raise ValueError(f"{change['remove']} matches {len(rows)} places in the plan for this date and these "
                         "travelers. It must match exactly one")
    return rows[0]


def take_out(rows: list[dict], row: dict, travelers: list) -> None:
    """Take the travelers off a row, and drop the row if nobody is left."""
    row["traveler_ids"] = [one for one in row["traveler_ids"] if one not in travelers]
    if not row["traveler_ids"]:
        rows[:] = [other for other in rows if other is not row]


def required(change: dict, *keys: str) -> None:
    """Raise if an added item lacks a field."""
    missing = [key for key in keys if key not in change]
    if missing:
        raise ValueError(f"To add {change['add']}, give {', '.join(missing)}")


def change_activity(plan: dict, change: dict) -> None:
    """Remove, add or swap an activity in place."""
    days = plan.setdefault("days", [])
    if "remove" in change:
        found = [(day["date"], item) for day in days for item in day["items"]
                 if item["activity_id"] == change["remove"]]
        date_, old = pick(found, change, lambda item: item["traveler_ids"])
        change = {"date": date_, "start": old["start"], "traveler_ids": old["traveler_ids"], **change}
        for day in days:
            if any(item is old for item in day["items"]):
                take_out(day["items"], old, change["traveler_ids"])
    if "add" in change:
        required(change, "date", "start", "traveler_ids")
        start = to_minutes(change["start"])
        if start is None:
            raise ValueError(f"Not a time: {change['start']}")
        day = next((day for day in days if day["date"] == change["date"]), None)
        if day is None:
            day = {"date": change["date"], "items": []}
            days.append(day)
            days.sort(key=lambda one: one["date"])
        end = start + World().activities[change["add"]]["duration_min"]
        day["items"].append({"activity_id": change["add"], "start": to_clock(start), "end": to_clock(end),
                             "traveler_ids": list(change["traveler_ids"])})
        day["items"].sort(key=lambda item: to_minutes(item["start"]))


def change_ticket(plan: dict, change: dict) -> None:
    """Remove, add or swap a ticket in place."""
    tickets = plan.setdefault("transport", [])
    if "remove" in change:
        found = [(row["date"], row) for row in tickets if row["transport_id"] == change["remove"]]
        date_, old = pick(found, change, lambda row: row["traveler_ids"])
        change = {"date": date_, "traveler_ids": old["traveler_ids"], **change}
        take_out(tickets, old, change["traveler_ids"])
    if "add" in change:
        required(change, "date", "traveler_ids")
        tickets.append({"transport_id": change["add"], "date": change["date"],
                        "traveler_ids": list(change["traveler_ids"])})


def change_hotel(plan: dict, change: dict) -> None:
    """Swap a hotel in place, for everyone in it or for whole rooms."""
    if "remove" not in change or "add" not in change:
        raise ValueError("A hotel can only be swapped: give both remove and add")
    stays = plan["lodging"]
    found = [(stay["check_in"], stay) for stay in stays if stay["hotel_id"] == change["remove"]]
    _, old = pick(found, change, lambda stay: [one for room in stay["rooms"] for one in room["traveler_ids"]])
    movers = change.get("traveler_ids")
    rooms = [room for room in old["rooms"] if not movers or set(room["traveler_ids"]) & set(movers)]
    if movers and any(set(room["traveler_ids"]) - set(movers) for room in rooms):
        raise ValueError("This would split a room. Move everyone in the room")
    prices = World().hotels[change["add"]]["room_price_per_night"]
    missing = {room["room_type"] for room in rooms} - set(prices)
    if missing:
        raise ValueError(f"{change['add']} has no rooms of type {sorted(missing)}")
    stays.append({**old, "hotel_id": change["add"], "rooms": rooms})
    old["rooms"] = [room for room in old["rooms"] if not any(room is moved for moved in rooms)]
    if not old["rooms"]:
        stays[:] = [stay for stay in stays if stay is not old]
