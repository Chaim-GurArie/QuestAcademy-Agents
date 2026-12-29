"""Write every table of comparison.md and README.md, and the chart, from the saved runs.

    python -m evaluation.tables           write them
    python -m evaluation.tables --check   fail if a table in the documents is not what the data gives

A table lives between two comments in the document: <!-- start:name --> and <!-- end:name -->.
The numbers of the runs come from results.json, which evaluation.metrics writes.
"""
import argparse
import json
import random
import re
import sys
from collections import Counter
from typing import Callable

from evaluation import blind
from evaluation.metrics import NAMES, measure_trip, tidy
from evaluation.run import HERE, RUNS, TESTED
from trip_team.official import validate
from trip_team.world import REPO, load_scenario, read_json

SOLUTION = REPO / "your_solution"
SHUFFLES = 20_000
OLD, NEW, FOUR = ["s2", "s3"], ["h1", "h2", "h3"], ["single", "facts", "facts_checks", "team"]
SHORT = {"single": "1. יחיד שהוגש", "facts": "2. יחיד עם דף העובדות", "facts_checks": "3. אותו יחיד, עם בדיקות קוד",
         "team": "4. הצוות", "team_no_rep": "5. הצוות בלי הנציג"}
LABELS = {"no_meal_days": "ימים מלאים בלי ארוחה, מכל סיבה", "missed_meals": "מתוכם: הייתה מסעדה אפשרית ונשאר כסף",
          "empty_days": "ימים מלאים בלי כלום", "last_day_unused": "מטיילים בלי תוכנית ביום האחרון",
          "wishes_unmet": "רצונות שלא התקיימו", "repeats": "פעילויות שחזרו אצל אותו מטייל", "cost": "עלות הטיול (ש\"ח)",
          "calls": "קריאות למודל", "seconds": "שניות"}
MODELS = ["Sonnet", "Opus"]
COUNTED = ["empty_day", "no_meal", "three_times"]  # Faults that are already a number in the input of the representative.


def table(head: list, rows: list) -> str:
    """Return a Markdown table."""
    return "\n".join(["| " + " | ".join(map(str, row)) + " |" for row in [head, ["---"] * len(head), *rows]])


def runs(condition: str, names: list, numbers: range = range(1, 6)) -> list:
    """Return the numbers of the runs of one condition. A run without a plan is None."""
    found = read_json(HERE / "results.json")
    return [row for name in names for number, row in enumerate(found[f"{condition}/{name}"], 1) if number in numbers]


def average(rows: list, key: str) -> str:
    """Return the average over the runs, and in brackets the lowest and the highest run."""
    values = [row[key] for row in rows if row and row.get(key) is not None]
    if not values:
        return "-"
    return f"{tidy(sum(values) / len(values)):,} ({tidy(min(values)):,} עד {tidy(max(values)):,})"


def passed(rows: list) -> str:
    """Return how many runs passed the official validator. A run without a plan did not."""
    return f"{sum(row is not None and row['errors'] == 0 for row in rows)} מתוך {len(rows)}"


def p_value(first: dict, second: dict) -> float:
    """Return how often shuffling the labels inside each scenario gives a difference at least this big."""
    names = [name for name in first if first[name] and second.get(name)]
    chance = random.Random(29)

    def gap(a: dict, b: dict) -> float:
        return abs(sum(sum(a[name]) / len(a[name]) - sum(b[name]) / len(b[name]) for name in names))
    real, hits = gap(first, second), 0
    for _ in range(SHUFFLES):
        a, b = {}, {}
        for name in names:
            both = first[name] + second[name]
            chance.shuffle(both)
            a[name], b[name] = both[:len(first[name])], both[len(first[name]):]
        hits += gap(a, b) >= real - 1e-9
    return (hits + 1) / (SHUFFLES + 1)


def shown(p: float) -> str:
    """Return a p-value. The shuffles cannot show a smaller one than 0.001 reliably."""
    return "מתחת ל-0.001" if p < 0.001 else f"{p:.3f}"


def compare(first: dict, second: dict) -> list:
    """Return in how many scenarios the first is lower, equal and higher, and the p-value."""
    means = [(sum(first[name]) / len(first[name]), sum(second[name]) / len(second[name]))
             for name in first if first[name] and second.get(name)]
    return [f"{sum(a < b for a, b in means)} / {sum(a == b for a, b in means)} / {sum(a > b for a, b in means)}",
            p_value(first, second)]


def by_scenario(condition: str, key: str, numbers: range) -> dict:
    """Return the values of the runs that have one, by scenario."""
    return {name: [row[key] for row in runs(condition, [name], numbers) if row and row.get(key) is not None] for name in TESTED}


def false_plans(condition: str) -> dict:
    """Return 1 for each judged plan with a false explanation and 0 for the others, by scenario."""
    key, false = blind.verdicts()
    return {name: [int(bool(false[item])) for item, row in key.items() if (row["condition"], row["scenario"]) == (condition, name)]
            for name in TESTED}


def main_table() -> str:
    groups = [(one, names) for names in (OLD, NEW) for one in ("single", "team")]
    return table(["ממוצע לריצה (הנמוך עד הגבוה)", "יחיד, `s2` `s3`", "צוות, `s2` `s3`", "יחיד, `h1` עד `h3`", "צוות, `h1` עד `h3`"],
                 [["עברו את הבודק הרשמי", *[passed(runs(*group)) for group in groups]],
                  *[[label, *[average(runs(*group), key) for group in groups]] for key, label in LABELS.items()]])


def parts_table() -> str:
    held_out = [*NEW, "h4"]
    return table(["", *SHORT.values()],
                 [["עברו את הבודק הרשמי, `s2` `s3`", *[passed(runs(one, OLD)) for one in SHORT]],
                  ["עברו את הבודק הרשמי, `h1` עד `h4`", *[passed(runs(one, held_out)) for one in SHORT]],
                  *[[f"{LABELS[key]}, `h1` עד `h3`", *[average(runs(one, NEW), key) for one in SHORT]]
                    for key in ("no_meal_days", "empty_days", "last_day_unused", "repeats", "calls")]])


def stable_table() -> str:
    """The first three runs next to the two that were added later."""
    rows = []
    for title, numbers in (("ריצות 1 עד 3", range(1, 4)), ("ריצות 4 ו-5", range(4, 6))):
        rows.append([f"{title}: עברו את הבודק הרשמי", *[passed(runs(one, TESTED, numbers)) for one in FOUR]])
        rows.append([f"{title}: {LABELS['no_meal_days']}, `s2` עד `h3`", *[average(runs(one, OLD + NEW, numbers), "no_meal_days") for one in FOUR]])
    return table(["", *[SHORT[one] for one in FOUR]], rows)


def explanations_table() -> str:
    key, false = blind.verdicts()
    mine = {one: [item for item, row in key.items() if row["condition"] == one] for one in SHORT}
    return table(["", *SHORT.values()], [
        ["תוכניות עם הסבר שגוי", *[f"{sum(bool(false[item]) for item in mine[one])} מתוך {len(mine[one])}" for one in SHORT]],
        ["הסברים שגויים", *[f"{sum(len(false[item]) for item in mine[one])} מתוך {sum(len(key[item]['explanations']) for item in mine[one])}"
                            for one in SHORT]],
        ["אחוז ההסברים השגויים", *[f"{sum(len(false[item]) for item in mine[one]) / sum(len(key[item]['explanations']) for item in mine[one]):.0%}"
                                   for one in SHORT]]])


def failed(condition: str) -> dict:
    """Return 1 for each run that did not pass the official validator and 0 for the others, by scenario."""
    return {name: [int(row is None or row["errors"] > 0) for row in runs(condition, [name])] for name in TESTED}


def tests_table() -> str:
    """The three hypotheses of the addendum, corrected by Holm, and one check on runs that were not seen before."""
    every, late = range(1, 6), range(4, 6)
    rows = [["א", "4 מול 1", "ימים בלי ארוחה", *compare(by_scenario("team", "no_meal_days", every), by_scenario("single", "no_meal_days", every))],
            ["ב", "4 מול 3", "תוכניות עם הסבר שגוי", *compare(false_plans("team"), false_plans("facts_checks"))],
            ["ג", "4 מול 5", "תוכניות עם הסבר שגוי", *compare(false_plans("team"), false_plans("team_no_rep"))]]
    fixed, highest = {}, 0
    for place, row in enumerate(sorted(rows, key=lambda row: row[-1])):
        highest = max(highest, min(1, row[-1] * (len(rows) - place)))
        fixed[row[0]] = highest
    late_row = ["א, רק ריצות 4 ו-5", "4 מול 1", "ימים בלי ארוחה",
                *compare(by_scenario("team", "no_meal_days", late), by_scenario("single", "no_meal_days", late))]
    added = [["נוסף אחרי הביקורת", f"4 מול {number}", "ריצות שנכשלו בבודק", *compare(failed("team"), failed(one))]
             for number, one in ((3, "facts_checks"), (1, "single"))]
    return table(["השערה", "השוואה", "מדד", "תרחישים שבהם הצוות טוב יותר / שווה / פחות טוב", "p", "p אחרי תיקון Holm"],
                 [*[[*row[:-1], shown(row[-1]), shown(fixed[row[0]])] for row in rows], [*late_row[:-1], shown(late_row[-1]), "-"],
                  *[[*row[:-1], shown(row[-1]), "-"] for row in added]])


def checkers_table() -> str:
    """How many injected faults each checker found, and how many of them the code had already counted for it."""
    found = {agent: Counter() for agent in ("travelers_rep", "rules_checker")}
    for agent, counts in found.items():
        for path in (HERE / "checkers" / "answers" / agent).glob("*.json"):
            row = read_json(path)
            kind = "clean" if "clean" in path.stem else "fault"
            counts[kind] += 1
            if "clean" not in path.stem:
                source = "code" if any(case in path.stem for case in COUNTED) else "model"
                counts[f"fault {source}"] += 1
            counts[f"{kind} good"] += not row["veto"] if kind == "clean" else bool(row.get("found_fault", row.get("fix_works")))
    return table(["", "תקלות שנמצאו", "תוכניות תקינות שנפסלו בטעות"],
                 [[title, f"{found[agent]['fault good']} מתוך {found[agent]['fault']}{extra}",
                   f"{found[agent]['clean'] - found[agent]['clean good']} מתוך {found[agent]['clean']}"]
                  for agent, title, extra in (("travelers_rep", "נציג המטיילים", f". ב-{found['travelers_rep']['fault code']} מהן הקוד כבר ספר את הבעיה בשבילו"),
                                              ("rules_checker", "בודק הכללים", ", והתיקון שהציע עבד בכולן"))])


def models_table() -> str:
    """The single agent of stage 1 with stronger models, from the log of stage 1."""
    found = {}
    for name in OLD:
        folder = SOLUTION / "yourProjectCode" / "runs" / "single_agent" / name
        plans = {row["run_id"]: row["plan"] for row in map(json.loads, (folder / "answers.jsonl").open(encoding="utf-8"))}
        for row in map(json.loads, (folder / "runs.jsonl").open(encoding="utf-8")):
            model = next((one for one in MODELS if one.lower() in row["model"]), None)
            if model and isinstance(plans.get(row["run_id"]), dict):
                found.setdefault((model, name), []).append(measure_trip(plans[row["run_id"]], load_scenario(name), []))
    cells = [(model, name) for name in OLD for model in MODELS]
    return table(["מה נמדד, בכל ריצה", *[f"{model}, `{name}`" for model, name in cells]],
                 [[LABELS[key], *[", ".join(str(row[key]) for row in found[cell]) for cell in cells]]
                  for key in ("no_meal_days", "empty_days", "last_day_unused", "repeats")])


def without(scenario: dict, trip: dict) -> str:
    """Return who stays home in an alternative, if anyone does."""
    going = trip.get("traveler_ids") or [person["id"] for person in scenario["travelers"]]
    home = [person["name"] for person in scenario["travelers"] if person["id"] not in going]
    return f" בלי {' ו'.join(home)}" if home else ""


def outputs_table() -> str:
    """The submitted runs, for the README."""
    rows = []
    for name in ("s1", "s2", "s3", "s4"):
        scenario, plan = load_scenario(name), read_json(SOLUTION / "outputs" / f"trip_plan_{name}.json")
        events = read_json(SOLUTION / "outputs" / f"trace_{name}.json")
        vetoes = sum(event["action"] == "veto" for event in events)
        cities = {"LON": "לונדון", "ETH": "אילת", "ATH": "אתונה"}
        trips = plan.get("alternatives") or [plan]
        cost = f"{plan['budget']['total']:,}" if len(trips) == 1 else ", ".join(
            f"{cities[one['destination']]}{without(scenario, one)} {one['budget']['total']:,}" for one in trips)
        status = "`feasible`" if len(trips) == 1 else f"`infeasible`, {len(trips)} חלופות"
        rows.append([f"[{name}: {scenario['title'].split(': ')[-1]}](your_solution/outputs/trip_plan_{name}.md)", status, cost,
                     f"{scenario['group_budget_ils']:,}", max(event["round"] for event in events),
                     "נכשל" if validate(plan, scenario) else "עבר" if vetoes else "עבר, עם הערה שלא הייתה פסילה", vetoes])
    return table(["תרחיש", "סטטוס", "עלות (ש\"ח)", "תקציב (ש\"ח)", "סבבים", "`validate.py`", "פסילות"], rows)


TABLES: dict[str, dict[str, Callable[[], str]]] = {
    "comparison.md": {"main": main_table, "parts": parts_table, "stable": stable_table, "explanations": explanations_table,
                      "tests": tests_table, "checkers": checkers_table, "models": models_table},
    "../README.md": {"outputs": outputs_table}}


def chart() -> str:
    """Draw two panels as an SVG: plans with a false explanation, and days without a meal. Hebrew runs right to left."""
    key, false = blind.verdicts()
    shares, meals = [], []
    for one in SHORT:
        mine = [bool(false[item]) for item, row in key.items() if row["condition"] == one]
        shares.append(100 * sum(mine) / len(mine))
        values = [row["no_meal_days"] for row in runs(one, NEW) if row]
        meals.append(sum(values) / len(values))
    ink, soft, bar, line = "#191919", "#666666", "#257de0", "#c2c2c2"
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 470" font-family="Arial, sans-serif" direction="rtl" role="img" '
           'aria-label="השוואה בין חמש השיטות">', '<rect width="760" height="470" fill="#ffffff"/>']

    def write(x: float, y: float, words: str, size: int = 14, color: str = ink) -> None:
        out.append(f'<text x="{x:.1f}" y="{y}" font-size="{size}" fill="{color}" text-anchor="start">{words}</text>')
    for top, title, note, values, unit in (
            (0, "תוכניות עם הסבר שגוי", "אחוז מהתוכניות שנבדקו, כל התרחישים. פחות זה טוב יותר", shares, "%"),
            (235, "ימים מלאים בלי ארוחה", "ממוצע לריצה, h1 עד h3. פחות זה טוב יותר", meals, "")):
        write(745, top + 26, title, 16)
        write(745, top + 45, note, 12, soft)
        for place, (one, value) in enumerate(zip(SHORT, values)):
            y, width = top + 60 + place * 32, 420 * value / max(values)
            write(745, y + 15, SHORT[one])
            if width > 4:
                out.append(f'<path d="M520 {y}h-{width - 4:.1f}q-4 0 -4 4v12q0 4 4 4h{width - 4:.1f}z" fill="{bar}"/>')
            write(520 - width - 8, y + 15, f"{tidy(round(value))}{unit}" if unit else f"{tidy(value)}")
        out.append(f'<path d="M520.5 {top + 54}v164" stroke="{line}"/>')
    return "\n".join([*out, "</svg>"]) + "\n"


def put(text: str, name: str, content: str) -> str:
    """Return the document with the new table between its two comments."""
    changed, times = re.subn(rf"(<!-- start:{name} -->\n).*?(\n<!-- end:{name} -->)", lambda found: found[1] + content + found[2],
                             text, flags=re.S)
    if times != 1:
        raise ValueError(f"{name}: {times} places in the document")
    return changed


def main() -> None:
    """Write or check every table."""
    parser = argparse.ArgumentParser(description="Tables of the comparison")
    parser.add_argument("--check", action="store_true")
    check, wrong = parser.parse_args().check, []
    for document, tables in TABLES.items():
        path = SOLUTION / document
        text = new = path.read_text(encoding="utf-8")
        for name, make in tables.items():
            new = put(new, name, make())
        if new != text:
            wrong.append(document)
            if not check:
                path.write_text(new, encoding="utf-8")
    picture = HERE / "chart.svg"
    if not picture.exists() or picture.read_text(encoding="utf-8") != chart():
        wrong.append("chart.svg")
        if not check:
            picture.write_text(chart(), encoding="utf-8")
    if check and wrong:
        sys.exit(f"The tables do not match the data: {', '.join(wrong)}")


if __name__ == "__main__":
    main()
