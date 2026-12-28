"""Finds which rules to give up so that a trip becomes possible. The passport rule is never given up."""
from itertools import combinations
from typing import Iterator, Optional

from .facts import destination_facts
from .world import World

EVERYONE = "everyone_travels"
CAPS = "personal_budget"  # part of budget in the official format, and given up only if nothing else works
RULES = ["budget", CAPS, "abroad_only"]
ENOUGH = 2  # alternatives the human must get


def smaller_scenario(scenario: dict, destination: str, left_out: list[str]) -> dict:
    """Return the scenario for one destination, without the travelers who stay home."""
    return {**scenario, "destinations_allowed": [destination],
            "travelers": [person for person in scenario["travelers"] if person["id"] not in left_out]}


def official(relaxes: list[str]) -> list[str]:
    """Return the rules under their official names, in which the personal caps are part of budget."""
    return list(dict.fromkeys("budget" if rule == CAPS else rule for rule in relaxes))


def groups_to_leave(scenario: dict, relaxes: list[str]) -> Iterator[list[str]]:
    """Yield who stays home, the smallest groups first. Nobody does if everyone_travels is kept."""
    ids = [person["id"] for person in scenario["travelers"]]
    if EVERYONE not in relaxes:
        yield []
        return
    for size in range(1, len(ids)):
        yield from map(list, combinations(ids, size))


def find_options(scenario: dict, after_failure: bool = False) -> Iterator[list[dict]]:
    """Yield the options of each step as {destination, relaxes, left_out, minimum_cost}.

    Fewer relaxed rules come first, and options in which everyone travels come before the others.
    Within a step, destinations that had no option before come first. There is one option at most for
    a destination and its official rules, and an option that relaxes more than needed is skipped.
    The caller stops asking when it has enough alternatives. after_failure also keeps the destinations
    that are legal as they are, for when the team did not manage to plan a trip to them.
    """
    legal = {row["destination"] for row in destination_facts(scenario) if row["legal"]}
    abroad = {key for key, row in World().rules["destinations"].items() if row["abroad"]}
    options = []
    rules = [rule for rule in RULES if rule != "abroad_only" or scenario.get("abroad_only")]
    sets = [list(some) for size in range(1, len(rules) + 1) for some in combinations(rules, size)]
    steps = [step for size in range(1, len(rules) + 2) for step in (
        [some for some in sets if len(official(some)) == size],
        [[*some, EVERYONE] for some in [[], *sets] if len(official(some)) == size - 1])]
    for step in steps:
        found = []
        for relaxes in step:
            for destination in scenario["destinations_allowed"]:
                needless = ((destination in legal and not after_failure)
                            or ("abroad_only" in relaxes and destination in abroad)
                            or any(option["destination"] == destination
                                   and set(official(option["relaxes"])) <= set(official(relaxes))
                                   for option in options + found))
                option = None if needless else smallest_group(scenario, destination, relaxes)
                found += [option] if option else []
        offered = {option["destination"] for option in options}
        found.sort(key=lambda option: option["destination"] in offered)
        options += found
        yield found


def smallest_group(scenario: dict, destination: str, relaxes: list[str]) -> Optional[dict]:
    """Return the option that leaves the fewest travelers at home, and the cheapest of those. None if there is none."""
    found = []
    for left_out in groups_to_leave(scenario, relaxes):
        if found and len(left_out) > len(found[0]["left_out"]):
            break
        [row] = destination_facts(smaller_scenario(scenario, destination, left_out), relaxes)
        if row["legal"]:
            found.append({"destination": destination, "relaxes": relaxes, "left_out": left_out,
                          "minimum_cost": row["minimum_cost"]})
    return min(found, key=lambda option: option["minimum_cost"], default=None)
