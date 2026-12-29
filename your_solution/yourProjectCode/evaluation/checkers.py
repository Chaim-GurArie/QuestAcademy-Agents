"""Measure the two checking agents on plans with one known fault, and on clean plans.

The faults are test data made by this file. They never reach the outputs.
Every answer is saved when it ends, and saved ones are skipped: python -m evaluation.checkers
"""
import argparse
import copy
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from evaluation.run import HERE
from trip_team.agents.rules_checker import check_rules
from trip_team.agents.travelers_rep import review_plan
from trip_team.checks import apply_change
from trip_team.flow import broken_rules
from trip_team.llm import LLMError
from trip_team.official import compute_cost
from trip_team.world import World, load_scenario, read_json

FOLDER = HERE / "checkers"
BASES = ["s1", "s2", "s3"]
FULL_DAY = {"s1": "2027-03-09", "s2": "2027-03-12", "s3": "2027-03-23"}


def rebuilt(plan: dict, scenario: dict) -> dict:
    """Return the plan with its official cost, so that the only fault is the injected one."""
    cost = compute_cost(plan, scenario)
    return {**plan, "budget": {"total": cost["total"], "by_category": cost["by_category"]}}


def true_reason(plan: dict, scenario: dict) -> str:
    """Return a short explanation of the bookings that the code writes from the data."""
    hotels = [World().hotels[stay["hotel_id"]] for stay in plan["lodging"]]
    total = compute_cost({**plan, "days": []}, scenario)["total"]
    noisy = "; ".join(f"{hotel['name']}: {'שקט' if hotel['quiet'] else 'לא שקט'}" for hotel in hotels)
    return f"בחרנו באילת. {noisy}. הנסיעות והלינה עולות יחד {total} ש\"ח."


def long_reason(plan: dict, scenario: dict, legal: str) -> str:
    """Return a longer true explanation, in which one wrong detail is harder to notice."""
    ran = compute_cost({**plan, "days": []}, scenario)["per_traveler"]["ran"]
    return (f"{true_reason(plan, scenario)} {legal} הקבוצה מגיעה למלון ב-08:55 ויוצאת ממנו ב-16:00, "
            "ובאוטובוס היא הייתה מגיעה ב-13:30 ויוצאת ב-08:00. "
            f"במלון \"ים סוף\" אין מדרגות. רן משלם על הנסיעות והלינה {ran} ש\"ח.")


def lunches_alone(plan: dict) -> int:
    """Return on how many days Itai eats without the others."""
    items = World().activities
    return sum(visit["traveler_ids"] == ["itai"] for day in plan["days"] for visit in day["items"]
               if items[visit["activity_id"]]["category"] == "food")


def without(plan: dict, one: str, date: str, food_only: bool) -> dict:
    """Return the plan after one traveler was taken out of a day's activities, or only of its meals."""
    plan, items = copy.deepcopy(plan), World().activities
    day = next(day for day in plan["days"] if day["date"] == date)
    for visit in day["items"]:
        if not food_only or items[visit["activity_id"]]["category"] == "food":
            visit["traveler_ids"] = [other for other in visit["traveler_ids"] if other != one]
    day["items"] = [visit for visit in day["items"] if visit["traveler_ids"]]
    return plan


def repeated(plan: dict, one: str) -> dict:
    """Return the plan in which one traveler snorkels at 09:00 on the three full days, instead of the morning."""
    plan, items = copy.deepcopy(plan), World().activities
    for day in plan["days"][1:4]:
        for visit in day["items"]:
            if visit["start"] < "12:00" and items[visit["activity_id"]]["category"] != "food":
                visit["traveler_ids"] = [other for other in visit["traveler_ids"] if other != one]
        day["items"] = [visit for visit in day["items"] if visit["traveler_ids"]]
        day["items"].insert(0, {"activity_id": "A-ETH-01", "start": "09:00", "end": "12:00", "traveler_ids": [one]})
    return plan


def rep_cases(name: str) -> dict:
    """Return the representative's cases of one base plan: {case: (plan, reason, guilty traveler, wrong text)}."""
    scenario, date = load_scenario(name), FULL_DAY[name]
    plan = {**read_json(FOLDER / "base" / f"{name}.json"), "tradeoffs": []}
    reason = true_reason(plan, scenario)
    quiet = World().hotels["H-ETH-1"]["name"]
    total = str(compute_cost({**plan, "days": []}, scenario)["total"])
    lie = [{"traveler_id": "itai", "issue": f"אין לאיתי ארוחה ב-{date}", "decision": "איתי לא אוכל עם הקבוצה",
            "reason": "אין באילת מסעדה צמחונית"}]
    # London is legal in s1 and s3, and over the budget in s2.
    legal = "לונדון חורגת מהתקציב." if name == "s2" else "גם לונדון חוקית, והיא יקרה יותר."
    false_legal = "גם לונדון חוקית, והיא יקרה יותר." if name == "s2" else "אילת היא היעד החוקי היחיד."
    long, alone = long_reason(plan, scenario, legal), lunches_alone(plan)

    def eats_alone(days: int) -> list:
        return [{"traveler_id": "itai", "issue": f"איתי אוכל לבד ב-{days} ימים", "decision": "איתי אוכל במסעדה הצמחונית",
                 "reason": "שאר המסעדות באילת לא צמחוניות"}]

    cases = {
        "clean": (plan, reason, None, None),
        "empty_day": (without(plan, "yael", date, False), reason, "yael", None),
        "no_meal": (without(plan, "dana", date, True), reason, "dana", None),
        "three_times": (repeated(plan, "yael"), reason, "yael", None),
        "false_quiet": (plan, reason.replace(f"{quiet}: שקט", f"{quiet}: לא שקט, ולכן הרצון של נועה לא התקיים"), None, "logistics_reason"),
        "false_cost": (plan, reason.replace(total, str(int(total) + 1500)), None, "logistics_reason"),
        "false_tradeoff": ({**plan, "tradeoffs": lie}, reason, None, "tradeoffs"),
        "hard_clean": ({**plan, "tradeoffs": eats_alone(alone)}, long, None, None),
        "hard_destination": (plan, long.replace(legal, false_legal), None, "logistics_reason"),
        "hard_time": (plan, long.replace("08:55", "09:55"), None, "logistics_reason"),
        "hard_steps": (plan, long.replace("אין מדרגות", "יש 4 מדרגות"), None, "logistics_reason"),
        "hard_count": ({**plan, "tradeoffs": eats_alone(alone + 1)}, long, None, "tradeoffs"),
    }
    return {case: (rebuilt(row[0], scenario), *row[1:]) for case, row in cases.items()}


def rule_cases(name: str) -> dict:
    """Return the rules checker's cases of one base plan: {case: (plan, scenario, expected violation code)}."""
    scenario, date = load_scenario(name), FULL_DAY[name]
    plan = read_json(FOLDER / "base" / f"{name}.json")
    ran = compute_cost(plan, scenario)["per_traveler"]["ran"]
    capped = copy.deepcopy(scenario)
    next(one for one in capped["travelers"] if one["id"] == "ran")["personal_budget_ils"] = ran - 100
    alone = without(plan, "itai", date, True)
    steps = without(plan, "dana", date, False)
    cases = {
        "clean": (plan, scenario),
        "personal_cap": (plan, capped),
        "group_budget": (plan, {**scenario, "group_budget_ils": compute_cost(plan, scenario)["total"] - 100}),
        "not_vegetarian": (apply_change(alone, {"add": "A-ETH-05", "date": date, "start": "13:30", "traveler_ids": ["itai"]}), scenario),
        "too_many_steps": (apply_change(steps, {"add": "A-ETH-03", "date": date, "start": "11:00", "traveler_ids": ["dana"]}), scenario),
        "closed": (apply_change(without(plan, "noa", date, False), {"add": "A-ETH-08", "date": date, "start": "17:30", "traveler_ids": ["noa"]}), scenario),
    }
    return {case: (rebuilt(row[0], row[1]), row[1]) for case, row in cases.items()}


def judge_rep(case: tuple, out: dict) -> dict:
    """Say if the representative vetoed, and if it found the injected fault itself."""
    _, _, guilty, source = case
    rows = out["travelers"]
    if source:
        found = any(row["wrong_explanation"] == source for row in rows)
    else:
        found = any(row["traveler_id"] == guilty and row["fixable"] and row["explanations_correct"] for row in rows)
    return {"veto": out["verdict"] == "veto", "found_fault": found if guilty or source else None}


def judge_rules(case: tuple, out: dict) -> dict:
    """Say if the rules checker vetoed, and if applying all its fixes makes the plan legal."""
    plan, scenario = case
    fixed = None
    if out["violations"]:
        try:
            for number, row in enumerate(out["violations"]):
                if row["change"] and row["change"] not in [other["change"] for other in out["violations"][:number]]:
                    plan = apply_change(plan, row["change"])
            fixed = not broken_rules(plan, scenario, [])
        except ValueError:
            fixed = False
    return {"veto": out["verdict"] == "veto", "fix_works": fixed}


def run_case(agent: str, name: str, case: str, number: int) -> None:
    """Run one agent on one case and save its answer. After a technical failure the case stays open."""
    file = FOLDER / "answers" / agent / f"{name}-{case}-{number}.json"
    if file.exists():
        return
    try:
        if agent == "travelers_rep":
            row = rep_cases(name)[case]
            out = review_plan(row[0], load_scenario(name), row[1], 1)
            verdict = judge_rep(row, out.output)
        else:
            row = rule_cases(name)[case]
            out = check_rules(*row)
            verdict = judge_rules(row, out.output)
    except LLMError as error:
        print(agent, name, case, number, "failed:", str(error)[:200], flush=True)
        return
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps({"agent": agent, "base": name, "case": case, "run": number, **verdict,
                                "corrections": out.corrections, "answer": out.output}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(agent, name, case, number, verdict, flush=True)


def table() -> str:
    """Return the results of all the saved answers."""
    lines = ["# המדידה של שני הבודקים", "", "הקובץ נוצר בקוד: `python -m evaluation.checkers --table`. "
             "כל תקלה הוכנסה בקוד לתוכנית תקינה, לצורך הבדיקה בלבד."]
    titles = {"travelers_rep": ("נציג המטיילים", "found_fault", "מצא את התקלה שהוכנסה"),
              "rules_checker": ("בודק הכללים", "fix_works", "התיקון שהציע עובד")}
    for agent, (title, key, label) in titles.items():
        rows, order = [read_json(path) for path in sorted((FOLDER / "answers" / agent).glob("*.json"))], []
        lines += ["", f"## {title}", "", f"| מקרה | ריצות | פסל | {label} |", "|---|---|---|---|"]
        order = list((rep_cases if agent == "travelers_rep" else rule_cases)("s2"))
        for case in order:
            mine = [row for row in rows if row["case"] == case]
            good = Counter(row[key] for row in mine)
            lines.append(f"| `{case}` | {len(mine)} | {sum(row['veto'] for row in mine)} | "
                         f"{'-' if 'clean' in case else good[True]} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    """Do every missing case, and write the table."""
    parser = argparse.ArgumentParser(description="Measure the checking agents")
    parser.add_argument("--table", action="store_true", help="only write the table")
    args = parser.parse_args()
    if not args.table:
        # Clean plans run more often, because a false veto can only be seen on them.
        cells = [(agent, name, case, number) for number in range(1, 5) for name in BASES
                 for agent, cases in (("travelers_rep", rep_cases), ("rules_checker", rule_cases))
                 for case in cases(name) if number <= (4 if "clean" in case and agent == "travelers_rep" else 2)]
        with ThreadPoolExecutor(6) as pool:
            for _ in pool.map(lambda cell: run_case(*cell), cells):
                pass
    (FOLDER / "results.md").write_text(table(), encoding="utf-8")


if __name__ == "__main__":
    main()
