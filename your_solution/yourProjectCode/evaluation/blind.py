"""Prepare the explanations of every run for a judge who does not know the condition, and count its verdicts.

    python -m evaluation.blind pack     add the runs that are not packed yet, in a random order, without the condition
    python -m evaluation.blind count    join the verdicts with the conditions and write the table
"""
import json
import random
import sys

from evaluation.metrics import NAMES
from evaluation.run import HERE, RUNS, SCENARIOS, TESTED
from trip_team.world import read_json

FOLDER = HERE / "explanations"
TRIP = ["destination", "transport", "lodging", "days", "documents", "budget", "tradeoffs", "relaxes", "traveler_ids"]
TOP = ["status", "violated_constraints", "question_for_human"]
BATCHES = 4


def pack() -> None:
    """Write new items in batches, and the key that says where each one came from. Packed items never change."""
    FOLDER.mkdir(exist_ok=True)
    key = read_json(FOLDER / "key.json") if (FOLDER / "key.json").exists() else {}
    packed = {tuple(row.values()) for row in key.values()}
    cells = [(condition, name, number) for condition in NAMES for name in TESTED for number in (1, 2, 3)
             if (RUNS / condition / name / f"{number}.json").exists() and (condition, name, number) not in packed]
    random.Random(2027).shuffle(cells)
    items, first = [], len(list(FOLDER.glob("batch-*.json"))) + 1
    for condition, name, number in cells:
        plan = read_json(RUNS / condition / name / f"{number}.json")["plan"]
        if not isinstance(plan, dict):
            continue
        item = f"item-{len(key) + 1:02d}"
        key[item] = {"condition": condition, "scenario": name, "run": number}
        trips = [plan] if plan.get("status") == "feasible" else plan.get("alternatives") or []
        items.append({"item": item, "scenario": read_json(SCENARIOS[name]), **{one: plan[one] for one in TOP if one in plan},
                      "trips": [{one: trip[one] for one in TRIP if one in trip} for trip in trips]})
    for number in range(BATCHES):
        (FOLDER / f"batch-{first + number}.json").write_text(
            json.dumps(items[number::BATCHES], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (FOLDER / "key.json").write_text(json.dumps(key, indent=1) + "\n", encoding="utf-8")


def count() -> None:
    """Write the number of explanations and of false ones for each condition."""
    key = read_json(FOLDER / "key.json")
    rows = [row for path in sorted(FOLDER.glob("verdicts-*.json")) for row in read_json(path)]
    missing = set(key) - {row["item"] for row in rows}
    lines = ["# בדיקת ההסברים", "", "הקובץ נוצר בקוד: `python -m evaluation.blind count`.", "",
             "| שיטה | תוכניות | הסברים שנבדקו | הסברים שגויים | תוכניות עם הסבר שגוי |", "|---|---|---|---|---|"]
    for condition, title in NAMES.items():
        mine = [row for row in rows if key[row["item"]]["condition"] == condition]
        lines.append(f"| {title} | {len(mine)} | {sum(row['checked'] for row in mine)} | "
                     f"{sum(len(row['false']) for row in mine)} | {sum(bool(row['false']) for row in mine)} |")
    if missing:
        lines += ["", f"לא נבדקו: {', '.join(sorted(missing))}"]
    (FOLDER / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    {"pack": pack, "count": count}[sys.argv[1]]()
