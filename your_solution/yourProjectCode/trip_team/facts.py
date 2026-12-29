"""The facts sheet: which destinations are possible for the group, and what each costs at least."""
from collections import defaultdict
from itertools import combinations
from typing import Iterable, Iterator, Optional

from .checks import check_access, check_budget, check_documents, check_schedule
from .checks.plan_reader import to_clock, violation
from .checks.rules import hotel_time
from .official import compute_cost
from .world import World


def build_bookings(scenario: dict, destination: str, outbound_id: str, return_id: str, rooms: list[dict]) -> dict:
    """Return a plan without activities: everyone's tickets, rooms and documents, for the whole trip."""
    trip = scenario["trip"]
    everyone = [person["id"] for person in scenario["travelers"]]
    hotels = defaultdict(list)
    for room in rooms:
        hotels[room["hotel_id"]].append({"room_type": room["room_type"], "traveler_ids": room["traveler_ids"]})
    return {
        "destination": destination,
        "traveler_ids": everyone,
        "transport": [{"transport_id": outbound_id, "date": trip["start_date"], "traveler_ids": everyone},
                      {"transport_id": return_id, "date": trip["end_date"], "traveler_ids": everyone}],
        "lodging": [{"hotel_id": hotel, "check_in": trip["start_date"], "check_out": trip["end_date"], "rooms": rows}
                    for hotel, rows in hotels.items()],
        "days": [],
        "documents": [{"doc_id": document, "traveler_ids": everyone}
                      for document in World().rules["destinations"][destination]["documents"]],
    }


def running_transport(scenario: dict, destination: str) -> dict[str, list[dict]]:
    """Return the outbound and return options that run on the trip's first and last day.

    Each one says when the group reaches the hotel, or must leave it on the way back. An option is
    left out if another one is at least as cheap and as long at the destination, and better in one of them.
    """
    world = World()
    names = {"outbound": "reach_hotel_at", "return": "leave_hotel_at"}
    days = {"outbound": scenario["trip"]["start_date"], "return": scenario["trip"]["end_date"]}
    options = {direction: [] for direction in days}
    for item in world.transport.values():
        ticket = {"transport_id": item["id"], "date": days[item["direction"]], "traveler_ids": []}
        plan = {"destination": destination, "transport": [ticket]}
        if item["city"] == destination and not check_schedule(plan, scenario):
            options[item["direction"]].append(item)

    def worth(item: dict) -> tuple[int, int]:
        """Return (price, minutes lost at the destination). Lower is better in both."""
        minutes = hotel_time(item, world.rules)
        return item["price_pp"], minutes if item["direction"] == "outbound" else -minutes

    def beaten(item: dict) -> bool:
        """Return whether another option is better in one way and not worse in the other."""
        price, lost = worth(item)
        return any(other != (price, lost) and other[0] <= price and other[1] <= lost
                   for other in map(worth, options[item["direction"]]))

    return {direction: [{**item, names[direction]: to_clock(hotel_time(item, world.rules))}
                        for item in items if not beaten(item)] for direction, items in options.items()}


def shown(person: dict, fields: list[str]) -> dict:
    """Return the traveler's fields for an agent. The steps limit is per place, and its name says so."""
    return {"max_steps_per_place" if key == "max_steps" else key: person[key] for key in fields}


def hotel_of(plan: dict, one: str) -> dict:
    """Return what matters for a wish about the traveler's hotel: its name, if it is quiet, and its notes."""
    hotel = next(World().hotels[stay["hotel_id"]] for stay in plan["lodging"]
                 for room in stay["rooms"] if one in room["traveler_ids"])
    return {key: hotel[key] for key in ("name", "quiet", "notes")}


def quiet_hotels(destination: str, person: dict) -> list[str]:
    """Return the quiet hotels whose steps this traveler can climb. The others in the group do not matter."""
    limit = person["max_steps"]
    return [hotel["id"] for hotel in World().hotels.values()
            if hotel["city"] == destination and hotel["quiet"] and (limit is None or hotel["steps"] <= limit)]


def splits(people: list[str], most: int) -> Iterator[list[tuple]]:
    """Yield every way to split the people into rooms of up to most people."""
    if not people:
        yield []
        return
    first, others = people[0], people[1:]
    for size in range(most):
        for partners in combinations(others, size):
            for rest in splits([one for one in others if one not in partners], most):
                yield [(first, *partners), *rest]


def cheapest_room(scenario: dict, destination: str, guests: tuple) -> Optional[tuple[int, dict]]:
    """Return the nightly price and the cheapest room that all the guests can use, or None."""
    world = World()
    options = []
    for hotel in world.hotels.values():
        stay = {"hotel_id": hotel["id"], "rooms": [{"traveler_ids": list(guests)}]}
        if hotel["city"] == destination and not check_access({"destination": destination, "lodging": [stay]}, scenario):
            options += [(price, {"hotel_id": hotel["id"], "room_type": kind, "traveler_ids": list(guests)})
                        for kind, price in hotel["room_price_per_night"].items()
                        if world.rules["room_types"][kind] >= len(guests)]
    return min(options, key=lambda option: option[0], default=None)


def cheapest_bookings(scenario: dict, destination: str, relaxes: Iterable[str] = ()) -> Optional[dict]:
    """Return the cheapest bookings that keep everyone inside the personal caps.

    If no option does, return the cheapest one anyway. Return None if there is no option at all.
    """
    transport = running_transport(scenario, destination)
    people = [person["id"] for person in scenario["travelers"]]
    rooms, options = {}, []
    for split in splits(people, max(World().rules["room_types"].values())):
        for guests in split:
            if guests not in rooms:
                rooms[guests] = cheapest_room(scenario, destination, guests)
        if all(rooms[guests] for guests in split):
            for out in transport["outbound"]:
                for back in transport["return"]:
                    options.append(build_bookings(scenario, destination, out["id"], back["id"],
                                                  [rooms[guests][1] for guests in split]))
    options.sort(key=lambda plan: compute_cost(plan, scenario)["total"])
    within = (plan for plan in options
              if "personal_budget" not in {row["code"] for row in check_budget(plan, scenario, relaxes)})
    return next(within, options[0] if options else None)


def activity_summary(scenario: dict, destination: str) -> dict:
    """Return the number and the prices of the activities in each category.

    steps_ok_for_all counts those whose steps everyone can climb.
    """
    limits = [person["max_steps"] for person in scenario["travelers"] if person["max_steps"] is not None]
    summary = {}
    for item in World().activities.values():
        if item["city"] == destination:
            row = summary.setdefault(item["category"], {"count": 0, "steps_ok_for_all": 0, "prices_pp": []})
            row["count"] += 1
            row["steps_ok_for_all"] += all(item["steps"] <= limit for limit in limits)
            row["prices_pp"] = sorted([*row["prices_pp"], item["price_pp"]])
    return summary


def destination_facts(scenario: dict, relaxes: Iterable[str] = ()) -> list[dict]:
    """Return one row per allowed destination.

    blocked_by lists the broken rules, and the destination is legal if there are none.
    minimum_cost covers everything except activities and meals.
    """
    facts = []
    for destination in scenario["destinations_allowed"]:
        plan = cheapest_bookings(scenario, destination, relaxes)
        if plan:
            blocked = check_documents(plan, scenario, relaxes) + check_budget(plan, scenario, relaxes)
            cost = compute_cost(plan, scenario)["total"]
        else:
            blocked = [violation("no_bookings", "אין תחבורה או לינה שמתאימות לכולם בתאריכים האלה", None, None)]
            cost = None
        facts.append({
            "destination": destination,
            "name": World().rules["destinations"][destination]["name"],
            "legal": not blocked,
            "blocked_by": blocked,
            "minimum_cost": cost,
            "left_for_the_rest": None if cost is None else scenario["group_budget_ils"] - cost,
            "activities": activity_summary(scenario, destination),
        })
    return facts
