"""Runs the team on one scenario: the order, the rounds, the best version and the final gate.

The agents never talk to each other. Every message goes through the travel agent and into the trace.
"""
from dataclasses import dataclass, field
from typing import Optional, Sequence

from .agents import itinerary, logistics, travel_agent, travelers_rep
from .agents.base import ROUNDS
from .agents.logistics import NoLegalDestination
from .agents.rules_checker import TOOLS, check_rules
from .checks import apply_change, check_budget, check_structure
from .llm import LLMError
from .official import compute_cost, validate, validate_trace
from .readable import CONSTRAINTS
from .relaxations import CAPS, ENOUGH, find_options, official, smaller_scenario
from .trace import MANAGER, Trace
from .world import World

MOST_ALTERNATIVES = 3
GIVEN_UP = {**CONSTRAINTS, "budget": "התקציב הקבוצתי", CAPS: "התקרה האישית"}


class TeamError(RuntimeError):
    """The team has no result that may be published."""


@dataclass
class Job:
    """One trip to plan: the task's scenario, or an alternative that gives up some rules.

    scenario is what the planners see. In an alternative it has one destination and maybe fewer travelers.
    """
    scenario: dict
    relaxes: list[str] = field(default_factory=list)
    note: Optional[str] = None


@dataclass
class Version:
    """One full proposal and what the checkers said about it. review is None if a rule is broken.

    stopped means that a technical failure ended the rounds after this version.
    """
    round: int
    bookings: dict
    activities: dict
    plan: dict
    violations: list[dict]
    review: Optional[dict]
    forgotten: list[str]
    stopped: bool = False
    facts: list[dict] = field(default_factory=list)  # what the code counted for each traveler

    @property
    def accepted(self) -> bool:
        """Whether both checkers approved."""
        return not self.violations and (self.review is None or self.review["verdict"] == "approve")

    @property
    def problems(self) -> list[dict]:
        """What is left to fix: broken rules, or the travelers' fixable problems."""
        rows = self.review["travelers"] if self.review else []
        return self.violations or [row for row in rows if row["fixable"]]

    @property
    def score(self) -> tuple:
        """Lower is better: broken rules, then false explanations, forgotten travelers and other problems."""
        rows = self.review["travelers"] if self.review else []
        return (len(self.violations), sum(not row["explanations_correct"] for row in rows),
                len(self.forgotten), len(self.problems))


class Team:
    """The travel agent's work on one scenario."""

    def __init__(self, scenario: dict, trace: Trace) -> None:
        self.scenario = scenario
        self.trace = trace
        self.given_up = []  # the rules that each published alternative gives up

    def run(self) -> dict:
        """Return the final trip_plan. Raises LLMError after a technical failure, and TeamError without a result."""
        try:
            best = self.plan_trip(Job(self.scenario))
        except NoLegalDestination as error:
            names = World().rules["destinations"]
            problems = [f"{name}: {rule['message'].removeprefix(f'{name}: ')}" for row in error.facts
                        for name in [names[row["destination"]]["name"]] for rule in row["blocked_by"]]
            plan = self.escalate(problems, after_failure=False)
        else:
            if best.violations:
                problems = [f"לא נמצאה תוכנית מותרת בתוך {ROUNDS} סבבים. זה לא אומר שאין כזאת",
                            *[row["message"] for row in best.violations]]
                plan = self.escalate(problems, after_failure=True)
            else:
                plan = finish(best)
                if best.accepted:
                    self.trace.add(MANAGER, "human", "approve",
                                   f"התוכנית מוכנה, מסבב {best.round}. עלות: {plan['budget']['total']}")
                else:
                    plan["question_for_human"] = self.ask_about_dispute(best)
        errors = final_gate(plan, self.scenario, self.given_up) + validate_trace(self.trace.events, self.scenario, plan["status"])[0]
        if errors:
            raise TeamError("The final checks refused the result:\n" + "\n".join(errors))
        return plan

    def plan_trip(self, job: Job) -> Version:
        """Run up to ROUNDS rounds and return the best version. A fix that made things worse is dropped.

        A technical failure ends the rounds. It is raised only if there is no legal version yet.
        """
        self.trace.round = 1
        self.send("logistics", "propose", job.note or "מתחילים: צריך יעד, נסיעות, מלונות וחדרים")
        bookings = self.ask_logistics(job, None, job.note)
        self.send("itinerary", "propose", "ההזמנות נבחרו. צריך פעילויות וארוחות")
        activities = self.ask_itinerary(job, bookings, None, job.note)
        best = self.check(job, bookings, activities)
        failed_fix = None
        while not best.accepted and self.trace.round < ROUNDS:
            self.trace.round += 1
            try:
                version = self.revise(job, best, failed_fix)
            except LLMError:  # The failure itself is already in the trace.
                if best.violations:
                    raise
                best.stopped = True
                self.trace.add(MANAGER, MANAGER, "revise",
                               f"התיקון נעצר בגלל תקלה טכנית. ממשיכים עם הגרסה המותרת מסבב {best.round}")
                break
            share_late_findings(best, version)
            if version.score <= best.score:
                best, failed_fix = version, None
            else:
                failed_fix = [row.get("message") or row["problem"] for row in version.problems]
                self.trace.add(MANAGER, MANAGER, "revise", f"התיקון החמיר את המצב. חוזרים לגרסה מסבב {best.round}")
        return best

    def revise(self, job: Job, best: Version, failed_fix: Optional[list[str]]) -> Version:
        """Let the travel agent choose who fixes the best version, and check the result."""
        vetoed_by = "rules_checker" if best.violations else "travelers_rep"
        context = {"round": self.trace.round, "last_fix_made_it_worse": failed_fix}
        if job.note:
            context["alternative"] = job.note
        if best.violations:
            context["fixes_work_together"] = fixes_work_together(best, job)
        order = self.trace.call(MANAGER, lambda: travel_agent.route_veto(vetoed_by, best.problems, context),
                                lambda out: ("revise", "; ".join(f"אל {row['send_to']}: {row['instruction']}"
                                                                 for row in out["orders"])), to="team")
        orders = {row["send_to"]: f"{job.note}. {row['instruction']}" if job.note else row["instruction"]
                  for row in order["orders"]}
        bookings, activities, moved = best.bookings, best.activities, []
        if "logistics" in orders:
            bookings = self.ask_logistics(job, bookings, orders["logistics"])
            moved = [key for key in ("destination", "outbound_id", "return_id") if bookings[key] != best.bookings[key]]
        if moved:
            note = "ההזמנות השתנו. התאם את הפעילויות ליעד ולשעות החדשים"
            previous = None if "destination" in moved else activities
            if previous:  # An order about the activities of the old destination does not fit the new one.
                note += (". תקן גם את מה שנוגע לפעילויות בהוראה הזאת: "
                         f"{orders.get('itinerary', orders['logistics'])}")
            self.send("itinerary", "revise", note)
            activities = self.ask_itinerary(job, bookings, previous, note)
        elif "itinerary" in orders:
            activities = self.ask_itinerary(job, bookings, activities, orders["itinerary"])
        return self.check(job, bookings, activities)

    # One message to an agent, and its answer

    def send(self, to: str, action: str, summary: str) -> None:
        """Add a message from the travel agent to an agent."""
        self.trace.add(MANAGER, to, action, summary)

    def ask_logistics(self, job: Job, previous: Optional[dict], instruction: Optional[str]) -> dict:
        """Return the logistics agent's choice."""
        return self.trace.call(
            "logistics", lambda: logistics.choose_bookings(job.scenario, job.relaxes, previous, instruction),
            lambda out: ("revise" if previous else "propose", out["reason"]))

    def ask_itinerary(self, job: Job, bookings: dict, previous: Optional[dict], instruction: Optional[str]) -> dict:
        """Return the itinerary agent's choice."""
        plan = logistics.build_plan(bookings, job.scenario)

        def describe(out: dict) -> tuple[str, str]:
            cost = itinerary.build_plan(plan, out, job.scenario)["budget"]["total"]
            return ("revise" if previous else "propose",
                    f"{len(out['activities'])} פעילויות וארוחות, {len(out['tradeoffs'])} פשרות. עלות מלאה: {cost}")

        return self.trace.call(
            "itinerary", lambda: itinerary.choose_activities(plan, job.scenario, previous, instruction), describe)

    def check(self, job: Job, bookings: dict, activities: dict) -> Version:
        """Ask the rules checker, and then the travelers' representative if the plan is legal."""
        plan = itinerary.build_plan(logistics.build_plan(bookings, job.scenario), activities, job.scenario)
        number, review, facts = self.trace.round, None, []
        self.send("rules_checker", "propose", "תוכנית מלאה. האם היא מותרת?")
        rules = self.trace.call("rules_checker", lambda: check_rules(plan, self.scenario, job.relaxes), describe_rules)
        if not rules["violations"]:
            self.send("travelers_rep", "propose", "התוכנית מותרת. האם היא הוגנת וההסברים נכונים?")
            review = self.trace.call(
                "travelers_rep", lambda: travelers_rep.review_plan(plan, job.scenario, bookings["reason"], number,
                                                                  job.relaxes, job.note),
                describe_review)
            facts = travelers_rep.traveler_facts(plan, job.scenario, job.relaxes)
        return Version(number, bookings, activities, plan, rules["violations"], review,
                       [row["id"] for row in facts if row["forgotten"]], facts=facts)

    # The human decides

    def ask_about_dispute(self, best: Version) -> str:
        """Return one question about what is left open in a legal plan.

        If the travel agent does not answer, the code writes the question, so a legal plan is not lost.
        """
        reason = unsolved_reason(best)
        try:
            answer = self.trace.call(MANAGER, lambda: travel_agent.ask_about_dispute(reason, best.problems, best.plan),
                                     lambda out: ("escalate", out["question_for_human"]), to="human")
            return answer["question_for_human"]
        except LLMError:
            open_problems = "; ".join(row["problem"].rstrip("?. ") for row in best.problems)
            question = f"{reason}. נשאר פתוח: {open_problems}. לאשר את התוכנית כך?"
            self.trace.add(MANAGER, "human", "escalate", question)
            return question

    def escalate(self, problems: list[str], after_failure: bool) -> dict:
        """Build full alternatives, and let the travel agent write the question for the human."""
        self.trace.add(MANAGER, MANAGER, "escalate", "אין תוכנית מותרת. בונים חלופות. " + "; ".join(problems))
        built, failures = [], []
        for step in find_options(self.scenario, after_failure):
            for option in step:
                if len(built) == MOST_ALTERNATIVES:
                    break
                try:
                    best = self.plan_alternative(option)
                except LLMError as error:  # The other alternatives may still succeed.
                    failures.append(f"תקלה טכנית בחלופה: {error}")
                    continue
                if not best.violations:
                    plan = finish(best)
                    built.append({**option, "losses": losses(best), "plan": {**plan, "relaxes": official(option["relaxes"]),
                                                     "tradeoffs": plan["tradeoffs"] + self.over_caps(plan)}})
            if len(built) == MOST_ALTERNATIVES:
                break
        if len(built) < ENOUGH:
            raise TeamError(f"Only {len(built)} legal alternatives were found, and {ENOUGH} are needed. "
                            "The trip is not possible as asked:\n" + "\n".join(problems + failures))
        self.given_up = [option["relaxes"] for option in built]
        rows = [describe_option(number, option, self.scenario) for number, option in enumerate(built, 1)]
        answer = self.trace.call(MANAGER, lambda: travel_agent.ask_human(problems, rows, self.scenario["trip"]),
                                 lambda out: ("escalate", out["question_for_human"]), to="human")
        return {"scenario_id": self.scenario["scenario_id"], "status": "infeasible", "violated_constraints": problems,
                "question_for_human": answer["question_for_human"],
                "alternatives": [option["plan"] for option in built]}

    def over_caps(self, plan: dict) -> list[dict]:
        """Return a tradeoff for each traveler who pays more than their cap, in an alternative that gives it up."""
        return [{"traveler_id": row["traveler_id"], "issue": row["message"], "decision": "חורגים מהתקרה האישית",
                 "reason": "לא נמצאה אפשרות שעומדת בתקרה"}
                for row in check_budget(plan, self.scenario, ["budget"]) if row["code"] == CAPS]

    def plan_alternative(self, option: dict) -> Version:
        """Plan a trip that gives up the rules of one option."""
        rules = ", ".join(GIVEN_UP[rule] for rule in option["relaxes"])
        note = f"זו חלופה. האילוץ הזה לא חל בה, ומותר לחרוג ממנו: {rules}. שמור על כל שאר המגבלות, ואל תתרחק מהתקציב יותר מהנדרש"
        smaller = smaller_scenario(self.scenario, option["destination"], option["left_out"])
        return self.plan_trip(Job(smaller, option["relaxes"], note))


def describe_rules(out: dict) -> tuple[str, str]:
    """Return the trace action and summary of the rules checker's answer."""
    if not out["violations"]:
        return "approve", "ארבע הבדיקות עברו"
    return "veto", "; ".join(f"{row['message']}. תיקון: {row['suggested_fix']}" for row in out["violations"])


def describe_review(out: dict) -> tuple[str, str]:
    """Return the trace action and summary of the representative's answer."""
    rows = [row for row in out["travelers"] if row["problem"]]
    text = "; ".join(f"{row['traveler_id']}: {row['problem']}"
                     + (f" תיקון: {row['suggested_fix']}" if row["suggested_fix"] else "") for row in rows)
    return out["verdict"], text or "לכל מטייל יש תוכנית הוגנת, וההסברים נכונים"


def describe_option(number: int, option: dict, scenario: dict) -> dict:
    """Return the facts of one alternative for the question to the human."""
    names = {person["id"]: person["name"] for person in scenario["travelers"]}
    cost = compute_cost(option["plan"], scenario)
    over = {person["name"]: cost["per_traveler"][person["id"]] - person["personal_budget_ils"]
            for person in scenario["travelers"] if person["personal_budget_ils"] is not None
            and cost["per_traveler"].get(person["id"], 0) > person["personal_budget_ils"]}
    return {"number": number, "destination": World().rules["destinations"][option["destination"]]["name"],
            "gives_up": [GIVEN_UP[rule] for rule in option["relaxes"]],
            "stays_home": [names[one] for one in option["left_out"]],
            "total": cost["total"], "group_budget": scenario["group_budget_ils"],
            "over_group_budget_by": max(0, cost["total"] - scenario["group_budget_ils"]),
            "over_personal_cap_by": over,
            "travelers_lose": option["losses"]}


def fixes_work_together(version: Version, job: Job) -> Optional[bool]:
    """Try all the tested fixes at once. Return None if there are not several of them."""
    changes = [row["change"] for row in version.violations if row["change"]]
    if len(changes) < 2:
        return None
    plan = version.plan
    try:
        for number, change in enumerate(changes):
            if change not in changes[:number]:
                plan = apply_change(plan, change)
    except ValueError:
        return False
    return not broken_rules(plan, job.scenario, job.relaxes)


def losses(version: Version) -> dict[str, list[str]]:
    """Return what each traveler loses in a plan, by name. Travelers who lose nothing are left out."""
    unmet = {row["traveler_id"]: row["problem"] for row in version.review["travelers"] if row["wish_met"] == "no"}
    found = {}
    for row in version.facts:
        lines = [f"רצון שלא התקיים: {unmet[row['id']]}"] if row["id"] in unmet else []
        for key, text in (("full_days_without_meal", "בלי ארוחה"), ("empty_full_days", "בלי שום תוכנית")):
            if row[key]:
                lines.append(f"{len(row[key])} ימים מלאים {text}")
        if lines:
            found[row["name"]] = lines
    return found


def finish(version: Version) -> dict:
    """Return the plan, with every problem that was not solved written as a tradeoff.

    A full day on which no meal was possible is added by the code if nobody wrote about that traveler.
    """
    explained = {row["traveler_id"] for row in version.plan["tradeoffs"]}
    wishes = {row["id"]: row.get("wishes", []) for row in version.facts}
    wish_explained = {row["traveler_id"] for row in version.plan["tradeoffs"]
                      if any(wish in row["issue"] for wish in wishes.get(row["traveler_id"], []))}
    rows = version.review["travelers"] if version.review else []
    added = [{"traveler_id": row["traveler_id"], "issue": row["problem"],
              "decision": "הטעות היא בנימוק של הלוגיסטיקה ביומן הריצה, והתוכנית עצמה לא השתנתה"
              if row["wrong_explanation"] == "logistics_reason" else "נשאר כך בתוכנית",
              "reason": unsolved_reason(version) if row["fixable"] else "אי אפשר לתקן את זה עם האפשרויות הקיימות"}
             for row in rows if row["problem"] and (
                 row["fixable"] or row["traveler_id"] not in explained
                 or (row["wish_met"] == "no" and row["traveler_id"] not in wish_explained))]
    explained |= {row["traveler_id"] for row in added}
    for row in version.facts:
        days = [day["date"] for day in row["full_days_without_meal"] if not day["meal_possible"]]
        if days and row["id"] not in explained:
            added.append({"traveler_id": row["id"], "issue": f"אין ארוחה בתאריכים {', '.join(days)}",
                          "decision": "נשאר כך בתוכנית",
                          "reason": "אין באותם ימים מסעדה פתוחה שמתאימה למטייל ולכסף שנשאר"})
    return {**version.plan, "tradeoffs": version.plan["tradeoffs"] + added}


def unsolved_reason(version: Version) -> str:
    """Return why a problem that can be fixed is still in the plan."""
    if version.stopped:
        return "תקלה טכנית עצרה את התיקון"
    return (f"אחרי {ROUNDS} סבבים אין הסכמה בצוות" if not version.accepted
            else "נציג המטיילים אישר את התוכנית למרות זה")


def share_late_findings(old: Version, new: Version) -> None:
    """Add to the old version every false explanation that it already had, and that was noticed only in the new one.

    Without this, a good fix looks worse only because the representative read more carefully.
    """
    if old.review is None or new.review is None:
        return

    def written(version: Version, one: str, source: str) -> object:
        if source == "logistics_reason":
            return version.bookings
        return ([row for row in version.plan["tradeoffs"] if row["traveler_id"] == one],
                [row for row in version.activities["activities"] if one in row["traveler_ids"]])

    known = {(row["traveler_id"], row["wrong_explanation"]) for row in old.review["travelers"]}
    late = [row for row in new.review["travelers"] if row["wrong_explanation"]
            for one, source in [(row["traveler_id"], row["wrong_explanation"])]
            if (one, source) not in known and written(old, one, source) == written(new, one, source)]
    old.review["travelers"] = old.review["travelers"] + late


def broken_rules(plan: dict, scenario: dict, relaxes: list[str]) -> list[str]:
    """Return the messages of the structure check and the four rule checks."""
    found = check_structure(plan, scenario)
    for check in TOOLS.values():
        found += check(plan, scenario, relaxes)
    return [row["message"] for row in found]


def final_gate(plan: dict, scenario: dict, given_up: Sequence[list[str]] = ()) -> list[str]:
    """Return everything that is wrong with the final trip_plan, by our checks and by the official validator.

    given_up has the rules that each alternative gives up. Without it, personal caps are never given up.
    """
    errors = validate(plan, scenario)
    for number, trip in enumerate([plan] if plan["status"] == "feasible" else plan["alternatives"]):
        errors += broken_rules(trip, scenario, given_up[number] if given_up else trip.get("relaxes", []))
        cost = compute_cost(trip, scenario)
        if not cost or trip["budget"]["total"] != cost["total"]:
            errors.append("budget.total is not the official cost")
    return errors
