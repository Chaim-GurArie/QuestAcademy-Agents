"""Compute the same numbers for every saved run, from the plan alone, and write the tables to results.md.

    python -m evaluation.metrics
"""
import json
from collections import Counter
from typing import Optional

from evaluation.run import HERE, RUNS, SCENARIOS, TESTED
from trip_team.agents.travelers_rep import traveler_facts
from trip_team.facts import destination_facts, hotel_of
from trip_team.official import compute_cost, validate
from trip_team.relaxations import smaller_scenario
from trip_team.world import World, read_json

NAMES = {"single": "1. סוכן יחיד, כמו שהוגש", "facts": "2. סוכן יחיד עם דף העובדות",
         "facts_checks": "3. סוכן יחיד, דף עובדות ובדיקות קוד", "team": "4. הצוות",
         "team_no_rep": "5. הצוות בלי נציג המטיילים"}
WISHES = {"טבע": "nature", "חיי לילה": "nightlife", "תרבות": "culture", "מנוחה": "relax"}  # quiet is about the hotel
QUALITY = {"errors": "שגיאות בבודק הרשמי", "status_wrong": "סטטוס לא נכון", "empty_days": "ימים מלאים בלי כלום",
           "missed_meals": "ימים מלאים בלי ארוחה אפשרית", "no_meal_days": "ימים מלאים בלי ארוחה, מכל סיבה",
           "missed_edge_meals": "יום ראשון או אחרון בלי ארוחה אפשרית",
           "last_day_unused": "מטיילים בלי תוכנית ביום האחרון", "repeats": "פעילויות שחזרו אצל אותו מטייל",
           "wishes_unmet": "רצונות שלא התקיימו"}
PRICE = {"cost": "עלות הטיול (ש\"ח)", "calls": "קריאות למודל", "input_tokens": "טוקנים בקלט",
         "output_tokens": "טוקנים בפלט", "seconds": "שניות"}


def measure_trip(plan: dict, scenario: dict, relaxes: list) -> Counter:
    """Count what is wrong or missing for the travelers in one trip. A day of one traveler counts as one."""
    items, facts = World().activities, traveler_facts(plan, scenario, relaxes)
    done = Counter((one, visit["activity_id"]) for day in plan["days"] for visit in day["items"]
                   for one in visit["traveler_ids"] if items[visit["activity_id"]]["category"] != "food")
    last = max(day["date"] for day in plan["days"])
    active = {one for day in plan["days"] if day["date"] == last for visit in day["items"] for one in visit["traveler_ids"]}
    unmet = 0
    for person in scenario["travelers"]:
        kinds = {items[activity]["category"] for one, activity in done if one == person["id"]}
        unmet += sum(not hotel_of(plan, person["id"])["quiet"] if wish == "שקט" else WISHES[wish] not in kinds
                     for wish in person["wishes"])
    return Counter(
        empty_days=sum(len(row["empty_full_days"]) for row in facts),
        missed_meals=sum(day["meal_possible"] for row in facts for day in row["full_days_without_meal"]),
        no_meal_days=sum(len(row["full_days_without_meal"]) for row in facts),
        missed_edge_meals=sum(len(row["first_or_last_day_without_meal"]) for row in facts),
        last_day_unused=len(scenario["travelers"]) - len(active),
        repeats=sum(count > 1 for count in done.values()), wishes_unmet=unmet,
        cost=compute_cost(plan, scenario)["total"])


def tidy(value: float) -> float:
    """Return the number with one digit after the point, or as a whole number."""
    return int(value) if value == int(value) else round(value, 1)


def measure(row: dict) -> Optional[dict]:
    """Return the numbers of one run, or None without a plan. Alternatives are averaged."""
    plan, scenario = row["plan"], read_json(SCENARIOS[row["scenario"]])
    if not isinstance(plan, dict):
        return None
    possible = any(fact["legal"] for fact in destination_facts(scenario))
    found = {"errors": len(validate(plan, scenario)), "status_wrong": int((plan.get("status") == "feasible") != possible)}
    trips = [(plan, scenario, [])] if plan.get("status") == "feasible" else []
    for one in [] if trips else plan.get("alternatives") or []:
        home = [person["id"] for person in scenario["travelers"] if person["id"] not in (one.get("traveler_ids") or [
            other["id"] for other in scenario["travelers"]])]
        trips.append((one, smaller_scenario(scenario, one.get("destination"), home), one.get("relaxes") or []))
    try:
        total = sum((measure_trip(*trip) for trip in trips), Counter())
        found.update({key: tidy(total[key] / len(trips)) for key in (*list(QUALITY)[2:], "cost")})
    except Exception as error:  # A malformed plan cannot be measured. Its official errors are still counted.
        found["not_measured"] = type(error).__name__
    found["alternatives"] = 0 if possible else len(trips)
    return {**found, **{key: row[key] for key in ("calls", "input_tokens", "output_tokens")},
            "seconds": None if row["slept"] else row["seconds"]}


def cell(rows: list, key: str) -> str:
    """Return the values of all the runs of one cell, in run order."""
    return ", ".join("-" if row is None or row.get(key) is None else f"{row[key]:,}" for row in rows) or "לא רץ"


def summary(found: dict, names: list[str]) -> list[str]:
    """Return a table with the average of each number over the runs of some scenarios, and its lowest and highest run."""
    lines = ["", "| | " + " | ".join(NAMES.values()) + " |", "|---" * (len(NAMES) + 1) + "|"]
    every = {one: [row for name in names for row in found[one, name]] for one in NAMES}
    runs = {one: [row for row in rows if row] for one, rows in every.items()}
    lines.append("| ריצות שלא עברו את הבודק הרשמי, או בלי תוכנית | " + " | ".join(
        f"{sum(row is None or row['errors'] > 0 for row in rows)} מתוך {len(rows)}" for rows in every.values()) + " |")
    for key, label in {**dict(list(QUALITY.items())[1:]), **PRICE}.items():
        cells = []
        for one in NAMES:
            values = [row[key] for row in runs[one] if row.get(key) is not None]
            cells.append(f"{tidy(sum(values) / len(values)):,} ({min(values):,} עד {max(values):,})" if values else "-")
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    return lines


def main() -> None:
    """Measure every saved run and write the tables."""
    found, failed = {}, []
    for condition in NAMES:
        for name in TESTED:
            files = sorted(path for path in (RUNS / condition / name).glob("*.json") if path.stem.isdigit())
            rows = [read_json(path) for path in files]
            found[condition, name] = [measure(row) for row in rows]
            failed += [f"- {condition}, {name}, ריצה {row['run']}: {row['outcome']}" for row in rows if row["plan"] is None]
    lines = ["# התוצאות של כל הריצות", "", "הקובץ נוצר בקוד: `python -m evaluation.metrics`. בכל תא מופיעות כל הריצות לפי הסדר. "
             "`-` אומר שאין תוכנית שאפשר למדוד. ב-h4 המספר הוא ממוצע לחלופה."]
    for title, names in (("s2 ו-s3", ["s2", "s3"]), ("h1, h2 ו-h3", ["h1", "h2", "h3"]), ("h4", ["h4"])):
        lines += ["", f"## ממוצע לריצה: {title}", "", "בסוגריים: הריצה הנמוכה והגבוהה.", *summary(found, names)]
    for title, keys in (("איכות התוכנית (פחות זה טוב יותר)", QUALITY), ("מחיר", PRICE)):
        lines += ["", f"## {title}"]
        for key, label in keys.items():
            lines += ["", f"**{label}**", "", "| שיטה | " + " | ".join(TESTED) + " |", "|---" * (len(TESTED) + 1) + "|"]
            lines += [f"| {NAMES[one]} | " + " | ".join(cell(found[one, name], key) for name in TESTED) + " |" for one in NAMES]
    broken = [f"- {condition}, {name}: {path.name}" for condition in NAMES for name in TESTED
              for path in sorted((RUNS / condition / name).glob("*interrupted*"))]
    lines += ["", "## ריצות בלי תוכנית", "", *(failed or ["אין."]), "", "## ריצות שנקטעו בגלל תקלה טכנית ורצו שוב", "",
              *(broken or ["אין."])]
    (HERE / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (HERE / "results.json").write_text(json.dumps(
        {f"{condition}/{name}": rows for (condition, name), rows in found.items()}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
