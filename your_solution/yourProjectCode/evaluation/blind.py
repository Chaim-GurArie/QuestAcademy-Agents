"""Check the explanations of runs 1 to 3 of every condition, with judges who do not know the condition.

    python -m evaluation.blind pack       write the plans in a random order, with every explanation numbered
    python -m evaluation.blind disputes   write the explanations that only one of the two judges called false
    python -m evaluation.blind count      join the verdicts with the conditions and write the table

Two judges read every batch: verdicts/a-<batch>.json and verdicts/b-<batch>.json. A third one settles
the disputes in verdicts/settled.json. The first check, of runs 1 and 2 with one judge, is in first-check/.
"""
import json
import random
import sys

from evaluation.metrics import NAMES
from evaluation.run import HERE, RUNS, SCENARIOS, TESTED
from trip_team.world import read_json

FOLDER = HERE / "explanations"
VERDICTS = FOLDER / "verdicts"
TRIP = ["destination", "transport", "lodging", "days", "documents", "budget", "relaxes", "traveler_ids"]
BATCHES = 6
NEUTRAL = "לא נפתר"  # Instead of the fixed sentences of the code, which show that a team wrote the plan.
FROM_CODE = ["אחרי 3 סבבים אין הסכמה בצוות", "נציג המטיילים אישר את התוכנית למרות זה",
             "הטעות היא בנימוק של הלוגיסטיקה ביומן הריצה, והתוכנית עצמה לא השתנתה", "נשאר כך בתוכנית"]


def neutral(value) -> str:
    """Return the text without the sentences that show which method wrote it."""
    text = str(value)
    for sentence in FROM_CODE:
        text = text.replace(sentence, NEUTRAL)
    return text


def explanations(plan: dict, trips: list) -> dict[str, str]:
    """Return every explanation in the plan by its number."""
    found = {}
    for number, trip in enumerate(trips, 1):
        for place, row in enumerate(trip.get("tradeoffs") or [], 1):
            found[f"trip{number}-{place}"] = " | ".join(
                f"{key}: {neutral(row.get(key))}" for key in ("traveler_id", "issue", "decision", "reason"))
    found.update({f"constraint-{place}": neutral(line) for place, line in enumerate(plan.get("violated_constraints") or [], 1)})
    if plan.get("question_for_human"):
        found["question"] = neutral(plan["question_for_human"])
    return found


def pack() -> None:
    """Write the plans in batches, and the key that says where each one came from."""
    cells = [(condition, name, number) for condition in NAMES for name in TESTED for number in (1, 2, 3)]
    random.Random(29).shuffle(cells)
    items, key = [], {}
    for condition, name, number in cells:
        plan = read_json(RUNS / condition / name / f"{number}.json")["plan"]
        if not isinstance(plan, dict):
            continue
        trips = [plan] if plan.get("status") == "feasible" else [
            one for one in plan.get("alternatives") or [] if isinstance(one, dict)]
        texts = explanations(plan, trips)
        item = f"plan-{len(items) + 1:02d}"
        key[item] = {"condition": condition, "scenario": name, "run": number, "explanations": list(texts)}
        items.append({"item": item, "scenario": read_json(SCENARIOS[name]), "status": plan.get("status"),
                      "trips": [{one: trip[one] for one in TRIP if one in trip} for trip in trips], "explanations": texts})
    VERDICTS.mkdir(parents=True, exist_ok=True)
    for number in range(BATCHES):
        write(FOLDER / f"batch-{number + 1}.json", items[number::BATCHES])
    write(FOLDER / "key.json", key)


def write(path, content) -> None:
    path.write_text(json.dumps(content, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def flagged(judge: str) -> dict[tuple, str]:
    """Return why a judge called an explanation false, by (plan, explanation)."""
    return {(row["item"], one["id"]): one["why"] for path in sorted(VERDICTS.glob(f"{judge}-*.json"))
            for row in read_json(path) for one in row["false"]}


def disputes() -> None:
    """Write the explanations that only one judge called false, without saying which judge."""
    a, b = flagged("a"), flagged("b")
    items = {row["item"]: row for path in FOLDER.glob("batch-*.json") for row in read_json(path)}
    rows = [{**items[item], "explanations": {one: items[item]["explanations"][one] for name, one in sorted(set(a) ^ set(b)) if name == item},
             "claimed_errors": {one: {**a, **b}[name, one] for name, one in sorted(set(a) ^ set(b)) if name == item}}
            for item in sorted({name for name, _ in set(a) ^ set(b)})]
    write(FOLDER / "disputes.json", rows)


def verdicts() -> tuple[dict, dict]:
    """Return the key, and for each plan the explanations that are false in the end."""
    key, a, b = read_json(FOLDER / "key.json"), flagged("a"), flagged("b")
    settled = {(row["item"], row["id"]) for row in read_json(VERDICTS / "settled.json") if row["false"]}
    false = (set(a) & set(b)) | (settled & (set(a) ^ set(b)))
    return key, {item: [one for name, one in false if name == item] for item in key}


def agreement() -> dict:
    """Return how often the two judges agreed, and Cohen's kappa."""
    key, a, b = read_json(FOLDER / "key.json"), set(flagged("a")), set(flagged("b"))
    total = sum(len(row["explanations"]) for row in key.values())
    same = 1 - len(a ^ b) / total
    by_chance = len(a) / total * len(b) / total + (1 - len(a) / total) * (1 - len(b) / total)
    return {"total": total, "a": len(a), "b": len(b), "both": len(a & b), "disputes": len(a ^ b), "same": same,
            "kappa": (same - by_chance) / (1 - by_chance)}


def count() -> None:
    """Write the table of false explanations for each condition, and the list of them."""
    key, false = verdicts()
    found = agreement()
    lines = ["# בדיקת ההסברים", "", "הקובץ נוצר בקוד: `python -m evaluation.blind count`.", "",
             f"שני בודקים בדקו {found['total']} הסברים. הראשון סימן {found['a']} כשגויים, השני {found['b']}, ושניהם יחד {found['both']}. "
             f"הם הסכימו על {found['same']:.0%} מההסברים (kappa של Cohen: {found['kappa']:.2f}). "
             f"בודק שלישי הכריע ב-{found['disputes']} המחלוקות.", "",
             "| שיטה | תוכניות | תוכניות עם הסבר שגוי | הסברים | הסברים שגויים |", "|---|---|---|---|---|"]
    for condition, title in NAMES.items():
        mine = [item for item, row in key.items() if row["condition"] == condition]
        lines.append(f"| {title} | {len(mine)} | {sum(bool(false[item]) for item in mine)} | "
                     f"{sum(len(key[item]['explanations']) for item in mine)} | {sum(len(false[item]) for item in mine)} |")
    why = {**flagged("b"), **flagged("a")}
    lines += ["", "## ההסברים השגויים", ""] + [
        f"- {NAMES[row['condition']]}, {row['scenario']}, ריצה {row['run']}, `{one}`: {why[item, one]}"
        for item, row in key.items() for one in sorted(false[item])]
    (FOLDER / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    {"pack": pack, "disputes": disputes, "count": count}[sys.argv[1]]()
