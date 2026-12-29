"""Tests of the whole team with a fake model: the order, the rounds, the final gate and the outputs."""
import json
from datetime import date, timedelta

import pytest

import run_team
from conftest import ALL, APPROVE, CHECK_ALL, edit, made_up, person, step
from evaluation.run import TeamWithoutRep
from trip_team import llm
from trip_team.agents.rules_checker import NO_FIX
from trip_team.agents.travel_agent import route_veto
from trip_team.flow import Job, Team, TeamError, Version, final_gate, finish, fixes_work_together
from trip_team.official import validate, validate_trace
from trip_team.readable import render_plan
from trip_team.trace import Trace
from trip_team.world import load_scenario

CLEAN = [CHECK_ALL, APPROVE]
VEGETARIAN, MEAT, FREE = "A-ETH-06", "A-ETH-09", "A-LON-04"


def room(hotel: str, *guests: str) -> dict:
    return {"hotel_id": hotel, "room_type": "double" if len(guests) > 1 else "single", "traveler_ids": list(guests)}


def bookings(rooms: list, city: str = "ETH", way_back: str = "R2", reason: str = "שקט וקרוב") -> dict:
    return {"destination": city, "outbound_id": f"T-{city}-F1",
            "return_id": f"T-{city}-{way_back}", "rooms": rooms, "reason": reason}


def visits(*rows: tuple, tradeoffs: list = ()) -> dict:
    """Return an itinerary. Each row is (date, activity, start, travelers)."""
    return {"activities": [dict(zip(("date", "activity_id", "start", "traveler_ids"), row)) for row in rows],
            "tradeoffs": list(tradeoffs)}


def week(food: str = VEGETARIAN, evening: str = "A-ETH-07") -> dict:
    """Return a legal s3 itinerary: a shared meal and evening on each full day."""
    days = ["2027-03-22", "2027-03-23", "2027-03-24"]
    return visits(*[(day, food, "13:00", ALL) for day in days], ("2027-03-22", "A-ETH-01", "09:00", ALL), ("2027-03-23", evening, "21:00" if evening == "A-ETH-10" else "20:30", ALL))


def review(ids: list = ALL, wishes: tuple = ("noa", "itai"), **problems: dict) -> dict:
    """Return the representative's answer. problems maps a traveler to the fields that differ from a good row."""
    return {"travelers": [{"traveler_id": one, "wish_met": "yes" if one in wishes else "not_relevant",
                           "explanations_correct": True, "wrong_explanation": None, "problem": None, "fixable": False,
                           "suggested_fix": None,
                           **problems.get(one, {})} for one in ids]}


def veto(number: int) -> dict:
    """Return the rules checker's last step for this many violations without a fix."""
    return step("decide", verdict="veto", violations=[(f"v{n}", NO_FIX, None) for n in range(1, number + 1)])


def order(*to: str) -> dict:
    return {"orders": [{"send_to": one, "instruction": f"לתקן את {one}"} for one in to]}


ROOMS = [room("H-ETH-1", "noa"), room("H-ETH-1", "dana", "yael"), room("H-ETH-1", "itai", "ran")]
S3 = load_scenario("s3")
BORED = {"problem": "אין לה מה לעשות בערב", "fixable": True, "suggested_fix": "להוסיף ערב"}
FALSE = {"problem": "כתוב שהמלון רועש, והוא שקט", "fixable": True, "suggested_fix": "לתקן", "explanations_correct": False,
         "wrong_explanation": "logistics_reason"}
DISPUTE = {"question_for_human": "לאשר את התוכנית כך או לתקן קודם?"}
TRY = step(change={"remove": "A-XXX"})  # A veto without a fix is accepted only after a failed try.


def run(scenario: dict) -> tuple:
    trace = Trace()
    plan = Team(scenario, trace).run()
    assert validate(plan, scenario) == []
    assert validate_trace(trace.events, scenario, plan["status"])[0] == []
    assert [event["step"] for event in trace.events] == list(range(1, len(trace.events) + 1))
    return plan, trace.events


def answers(events: list) -> list:
    """Return (agent, action, round) of every answer, without the travel agent's own messages."""
    return [(event["agent"], event["action"], event["round"]) for event in events if event["agent"] != "travel_agent"]


# A legal destination

def test_a_clean_run(model):
    model(bookings(ROOMS), week(), *CLEAN, review())
    plan, events = run(S3)
    assert plan["status"] == "feasible" and plan["tradeoffs"] == []
    assert answers(events) == [("logistics", "propose", 1), ("itinerary", "propose", 1),
                               ("rules_checker", "approve", 1), ("travelers_rep", "approve", 1)]
    assert "veto" not in {event["action"] for event in events}
    assert events[-1]["action"] == "approve" and events[-1]["to"] == "human"
    assert "question_for_human" not in plan


def test_the_team_without_the_representative_still_fixes_a_broken_rule(model):
    model(bookings(ROOMS), week(MEAT), CHECK_ALL, TRY, veto(3), order("itinerary"), week(), *CLEAN)
    trace = Trace()
    plan = TeamWithoutRep(S3, trace).run()
    assert validate(plan, S3) == [] and plan["tradeoffs"] == []
    assert "travelers_rep" not in {event["agent"] for event in trace.events}
    assert ("itinerary", "revise", 2) in answers(trace.events)


def test_a_veto_is_fixed_in_the_next_round(model):
    model(bookings(ROOMS), week(MEAT), CHECK_ALL, TRY, veto(3), order("itinerary"), week(), *CLEAN, review())
    plan, events = run(S3)
    assert plan["status"] == "feasible"
    assert ("rules_checker", "veto", 1) in answers(events) and ("itinerary", "revise", 2) in answers(events)
    assert ("logistics", "revise", 2) not in answers(events)


def test_a_new_flight_runs_the_itinerary_again(model):
    prompts = model(bookings(ROOMS), week(), *CLEAN, review(noa=BORED), order("logistics"),
                    bookings(ROOMS, way_back="R1"), week(), *CLEAN, review())
    _, events = run(S3)
    assert ("itinerary", "revise", 2) in answers(events)
    assert "ההזמנות השתנו" in prompts[7] and "לתקן" in json.loads(prompts[7])["veto_instruction"]


def test_new_rooms_keep_the_itinerary(model):
    model(bookings(ROOMS), week(), *CLEAN, review(noa=FALSE), order("logistics"), bookings(ROOMS, reason="שקט"),
          *CLEAN, review())
    _, events = run(S3)
    assert ("logistics", "revise", 2) in answers(events) and ("itinerary", "revise", 2) not in answers(events)


def test_a_worse_fix_is_dropped(model):
    model(bookings(ROOMS), week(), *CLEAN, review(noa=BORED),
          order("itinerary"), week(MEAT), CHECK_ALL, TRY, veto(3),
          order("itinerary"), week(evening="A-ETH-07"), *CLEAN, review(noa=BORED), DISPUTE)
    plan, events = run(S3)
    assert any("חוזרים לגרסה מסבב 1" in event["summary"] for event in events)
    assert MEAT not in json.dumps(plan)


def test_a_mixed_veto_is_fixed_by_both_agents_in_one_round(model):
    prompts = model(bookings(ROOMS), week(), *CLEAN, review(noa=BORED, dana=FALSE), order("logistics", "itinerary"),
                    bookings(ROOMS, reason="שקט"), week(evening="A-ETH-10"), *CLEAN, review())
    plan, events = run(S3)
    assert answers(events)[4:] == [("logistics", "revise", 2), ("itinerary", "revise", 2),
                                   ("rules_checker", "approve", 2), ("travelers_rep", "approve", 2)]
    assert json.loads(prompts[7])["veto_instruction"] == "לתקן את itinerary"
    assert "A-ETH-10" in json.dumps(plan) and events[-1]["action"] == "approve"


def test_a_new_flight_and_an_order_run_the_itinerary_once(model):
    prompts = model(bookings(ROOMS), week(), *CLEAN, review(noa=BORED, dana=FALSE), order("logistics", "itinerary"),
                    bookings(ROOMS, way_back="R1"), week(), *CLEAN, review())
    _, events = run(S3)
    assert answers(events).count(("itinerary", "revise", 2)) == 1
    instruction = json.loads(prompts[7])["veto_instruction"]
    assert "ההזמנות השתנו" in instruction and "לתקן את itinerary" in instruction


def test_an_old_false_explanation_that_is_noticed_late_does_not_drop_a_fix(model):
    model(bookings(ROOMS), week(), *CLEAN, review(noa=BORED),
          order("itinerary"), week(evening="A-ETH-10"), *CLEAN, review(noa=FALSE),
          order("logistics"), bookings(ROOMS, reason="שקט"), *CLEAN, review())
    plan, events = run(S3)
    assert "A-ETH-10" in json.dumps(plan) and plan["tradeoffs"] == []
    assert not any("חוזרים לגרסה" in event["summary"] for event in events)


def test_a_new_false_explanation_still_drops_a_fix(model):
    model(bookings(ROOMS), week(), *CLEAN, review(noa=BORED),
          order("logistics"), bookings(ROOMS, reason="רועש"), *CLEAN, review(noa=FALSE),
          order("itinerary"), week(evening="A-ETH-10"), *CLEAN, review())
    _, events = run(S3)
    assert any("חוזרים לגרסה מסבב 1" in event["summary"] for event in events)


def test_the_code_asks_if_the_travel_agent_cannot(model):
    down = llm.LLMError("503 overloaded")
    model(bookings(ROOMS), week(), *CLEAN, review(noa=BORED), down, down)
    plan, events = run(S3)
    assert BORED["problem"] in plan["question_for_human"] and plan["question_for_human"].count("?") == 1
    assert events[-1]["action"] == "escalate" and events[-1]["to"] == "human"


def test_a_problem_that_the_representative_accepts_in_round_three_is_a_tradeoff(model):
    rounds = [answer for _ in range(2) for answer in (order("itinerary"), week(), *CLEAN, review(noa=BORED))]
    model(bookings(ROOMS), week(), *CLEAN, review(noa=BORED), *rounds)
    plan, events = run(S3)
    assert plan["status"] == "feasible"
    assert [(row["traveler_id"], row["issue"]) for row in plan["tradeoffs"]] == [("noa", BORED["problem"])]
    assert [event["round"] for event in events][-1] == 3
    assert plan["tradeoffs"][0]["reason"] == "נציג המטיילים אישר את התוכנית למרות זה"
    assert events[-1]["action"] == "approve" and "question_for_human" not in plan


def test_a_veto_in_round_three_goes_to_the_human(model):
    rounds = [answer for _ in range(2)
              for answer in (order("logistics"), bookings(ROOMS), *CLEAN, review(noa=FALSE))]
    model(bookings(ROOMS), week(), *CLEAN, review(noa=FALSE), *rounds, DISPUTE)
    plan, events = run(S3)
    assert ("travelers_rep", "veto", 3) in answers(events)
    assert plan["status"] == "feasible"
    assert plan["tradeoffs"][-1]["issue"] == FALSE["problem"]
    assert plan["tradeoffs"][-1]["reason"] == "אחרי 3 סבבים אין הסכמה בצוות"
    assert plan["question_for_human"] == events[-1]["summary"] == DISPUTE["question_for_human"]
    assert (events[-1]["action"], events[-1]["to"]) == ("escalate", "human")
    readable = render_plan(plan, S3)
    assert readable.index(DISPUTE["question_for_human"]) < readable.index("**תחבורה**")


@pytest.mark.parametrize("before", [
    [],                                                          # The travel agent itself fails.
    [order("itinerary")],                                        # The agent that fixes fails.
    [order("itinerary"), week(evening="A-ETH-10")],              # The rules checker fails.
    [order("itinerary"), week(evening="A-ETH-10"), *CLEAN],      # The representative fails.
])
def test_a_technical_failure_after_a_legal_version_keeps_it(model, before):
    model(bookings(ROOMS), week(), *CLEAN, review(noa=BORED), *before, llm.LLMError("503 overloaded"), DISPUTE)
    plan, events = run(S3)
    assert plan["status"] == "feasible"
    assert "A-ETH-07" in json.dumps(plan) and "A-ETH-10" not in json.dumps(plan)
    [left] = plan["tradeoffs"]
    assert (left["traveler_id"], left["issue"]) == ("noa", BORED["problem"]) and "תקלה טכנית" in left["reason"]
    [failed] = [event for event in events if "technical_failures" in event]
    assert failed["round"] == 2 and "503 overloaded" in failed["technical_failures"][0]
    assert events[-1]["action"] == "escalate" and plan["question_for_human"] == DISPUTE["question_for_human"]


def test_a_technical_failure_without_a_legal_version_is_an_error(model):
    model(bookings(ROOMS), week(MEAT), CHECK_ALL, TRY, veto(3), order("itinerary"), llm.LLMError("503 overloaded"))
    trace = Trace()
    with pytest.raises(llm.LLMError, match="503 overloaded"):
        Team(S3, trace).run()
    assert trace.events[-1]["technical_failures"]


def test_a_problem_that_cannot_be_fixed_is_a_tradeoff(model):
    no_meal = {"problem": "אין ארוחה בשבת", "fixable": False}
    model(bookings(ROOMS), week(), *CLEAN, review(dana=no_meal))
    plan, _ = run(S3)
    assert [(row["traveler_id"], row["issue"]) for row in plan["tradeoffs"]] == [("dana", "אין ארוחה בשבת")]


# No legal plan

def meals(food: str, going: list = ALL, first: str = "2027-03-08") -> dict:
    """Return an itinerary with one shared meal on each of the three full days."""
    day = date.fromisoformat(first)
    return visits(*[(str(day + timedelta(days=number)), food, "13:00", going) for number in range(3)])


def alternative(rooms: list, city: str, food: str, going: list = ALL, first: str = "2027-03-08") -> list:
    """Return the answers of one alternative that every checker approves."""
    happy = tuple(one for one in ("noa", "itai") if one in going)
    return [bookings(rooms, city), meals(food, going, first), *CLEAN, review(going, wishes=happy)]


LONDON_ROOMS = [room("H-LON-1", "noa"), room("H-LON-1", "dana", "yael"), room("H-LON-3", "itai", "ran")]
LONDON = alternative(LONDON_ROOMS, "LON", FREE)  # Three meals would put Ran over his cap.
EILAT = alternative(ROOMS, "ETH", VEGETARIAN)
WITHOUT_YAEL = [one for one in ALL if one != "yael"]
ATHENS_ROOMS = [room("H-ATH-2", one) for one in WITHOUT_YAEL]
ATHENS = alternative(ATHENS_ROOMS, "ATH", "A-ATH-06", WITHOUT_YAEL)
QUESTION = {"question_for_human": "לחרוג מהתקציב בלונדון (נועה, דנה, איתי, רן), להישאר באילת או לנסוע לאתונה בלי יעל?"}


def test_an_infeasible_scenario_ends_with_a_question(model):
    model(*LONDON, *EILAT, *ATHENS, QUESTION)
    plan, events = run(load_scenario("s4"))
    assert plan["status"] == "infeasible" and len(plan["violated_constraints"]) >= 3
    assert plan["violated_constraints"][0].count("אילת") == 1
    assert [(one["destination"], one["relaxes"]) for one in plan["alternatives"]] == [
        ("LON", ["budget"]), ("ETH", ["abroad_only"]), ("ATH", ["everyone_travels"])]
    assert "yael" not in plan["alternatives"][2]["traveler_ids"]
    assert events[-1]["action"] == "escalate" and events[-1]["summary"] == QUESTION["question_for_human"]
    assert answers(events).count(("travelers_rep", "approve", 1)) == 3


def test_an_alternative_that_fails_does_not_lose_the_others(model):
    scenario = {**load_scenario("s4"), "destinations_allowed": ["ATH", "LON", "ETH"]}
    down = llm.LLMError("503 overloaded")
    model(down, *EILAT, *ATHENS, down, QUESTION)  # The last failure is London without one traveler.
    plan, events = run(scenario)
    assert [(one["destination"], one["relaxes"]) for one in plan["alternatives"]] == [
        ("ETH", ["abroad_only"]), ("ATH", ["everyone_travels"])]
    assert any("503 overloaded" in str(event.get("technical_failures")) for event in events)


def test_an_unmet_wish_in_an_alternative_is_a_tradeoff_and_reaches_the_question(model):
    noisy = {"wish_met": "no", "problem": "המלון של נועה לא שקט", "fixable": False}
    athens = [*ATHENS[:-1], review(WITHOUT_YAEL, noa=noisy)]
    prompts = model(*LONDON, *EILAT, *athens, QUESTION)
    plan, _ = run(load_scenario("s4"))
    assert [row["issue"] for row in plan["alternatives"][2]["tradeoffs"]] == [noisy["problem"]]
    asked = json.loads(prompts[-1])["alternatives"]
    assert asked[2]["travelers_lose"] == {"נועה": [f"רצון שלא התקיים: {noisy['problem']}"]}
    assert asked[0]["travelers_lose"]["רן"] == ["3 ימים מלאים בלי ארוחה"]


def test_an_unmet_wish_that_the_itinerary_explained_is_not_written_twice():
    facts = [{"id": "noa", "wishes": ["שקט"], "full_days_without_meal": []}]
    noisy = review(["noa"], noa={"wish_met": "no", "problem": "המלון לא שקט"})

    def issues(issue):
        tradeoff = {"traveler_id": "noa", "issue": issue, "decision": "-", "reason": "-"}
        version = Version(1, {}, {}, {"tradeoffs": [tradeoff]}, [], noisy, [], facts=facts)
        return [row["issue"] for row in finish(version)["tradeoffs"]]

    assert issues("נועה רצתה שקט") == ["נועה רצתה שקט"]
    assert issues("אין ארוחה") == ["אין ארוחה", "המלון לא שקט"]


def test_a_day_on_which_no_meal_is_possible_is_a_tradeoff():
    facts = [{"id": "ran", "full_days_without_meal": [{"date": "2027-03-08", "meal_possible": False},
                                                      {"date": "2027-03-09", "meal_possible": True}]}]
    version = Version(1, {}, {}, {"tradeoffs": []}, [], review(["ran"], wishes=()), [], facts=facts)
    [row] = finish(version)["tradeoffs"]
    assert row["traveler_id"] == "ran" and "2027-03-08" in row["issue"] and "2027-03-09" not in row["issue"]


def test_an_alternative_is_fixed_after_a_veto_of_the_representative(model):
    london = [*LONDON[:-1], review(noa=BORED), order("itinerary"), *LONDON[1:]]
    model(*london, *EILAT, *ATHENS, QUESTION)
    _, events = run(load_scenario("s4"))
    assert ("travelers_rep", "veto", 1) in answers(events) and ("travelers_rep", "approve", 2) in answers(events)


def test_a_fix_of_an_alternative_knows_what_it_gives_up(model):
    failed = [LONDON[0], meals(FREE)]
    failed[1]["activities"][0]["start"] = "03:00"
    prompts = model(*failed, CHECK_ALL, TRY, veto(1), order("itinerary"), *LONDON[1:], *EILAT, *ATHENS, QUESTION)
    run(load_scenario("s4"))
    assert "האילוץ הזה לא חל בה" in prompts[5] and "האילוץ הזה לא חל בה" in json.loads(prompts[6])["veto_instruction"]


def test_three_failed_rounds_end_with_alternatives(model):
    failed = [week(MEAT), CHECK_ALL, TRY, veto(3)]
    eilat = alternative(ROOMS, "ETH", VEGETARIAN, first="2027-03-22")
    london = alternative(LONDON_ROOMS, "LON", FREE, first="2027-03-22")
    athens = alternative(ATHENS_ROOMS, "ATH", "A-ATH-06", WITHOUT_YAEL, first="2027-03-22")
    model(bookings(ROOMS), *failed, order("itinerary"), *failed, order("itinerary"), *failed, *eilat, *london, *athens, QUESTION)
    plan, events = run(S3)
    assert plan["status"] == "infeasible"
    assert "לא נמצאה" in plan["violated_constraints"][0]
    assert max(event["round"] for event in events) == 3


ONE_ALTERNATIVE = [bookings([room("H-ATH-2", "p2")], "ATH"), meals("A-ATH-06", ["p2"], "2027-04-05"),
                   *CLEAN, review(["p2"])]


def test_too_few_alternatives_is_an_error(model):
    scenario, _ = made_up([person("p1", passport_expires="2027-04-20"), person("p2")])
    model(*ONE_ALTERNATIVE)
    with pytest.raises(TeamError, match="Only 1 legal(.|\n)*דרכון"):
        Team(scenario, Trace()).run()


# Made-up scenarios

@pytest.mark.parametrize("dates, travelers", [
    (("2027-04-08", "2027-04-12"), ["p1", "p2"]),
    (("2027-04-04", "2027-04-08"), ["p1", "p2", "p3", "p4", "p5", "p6", "p7"]),
    (("2027-04-04", "2027-04-08"), ["p1"]),
])
def test_other_dates_and_group_sizes(model, dates, travelers):
    people = [person(one, dietary="vegetarian") for one in travelers[:2]] + [person(one) for one in travelers[2:]]
    people[0]["wishes"] = ["סקי"]
    scenario, _ = made_up(people, trip=dict(zip(("start_date", "end_date"), dates)))
    days = [f"2027-04-{int(dates[0][-2:]) + number:02d}" for number in (1, 2, 3)]
    no_ski = {"wish_met": "no", "problem": "אין סקי ביעד"}
    model(bookings([room("H-ATH-2", one) for one in travelers], "ATH"),
          visits(*[(one, "A-ATH-06", "13:00", travelers) for one in days]), *CLEAN,
          review(travelers, wishes=(), p1=no_ski))
    plan, _ = run(scenario)
    assert len(plan["days"]) == 5
    assert [(row["traveler_id"], row["issue"]) for row in plan["tradeoffs"]] == [("p1", "אין סקי ביעד")]


def test_a_departure_on_a_day_without_transport():
    scenario, _ = made_up([person("p1")], trip={"start_date": "2027-04-10", "end_date": "2027-04-14"})
    trace = Trace()
    with pytest.raises(TeamError, match="Only 0 legal(.|\n)*אין תחבורה"):  # No rule that may be given up adds a flight.
        Team(scenario, trace).run()
    assert "אין תחבורה" in trace.events[-1]["summary"]


# The gate, the fixes and the command

def test_an_alternative_over_a_personal_cap_is_refused_unless_it_gives_the_cap_up(model):
    model(*LONDON, *EILAT, *ATHENS, QUESTION)
    scenario = load_scenario("s4")
    plan, _ = run(scenario)
    capped = edit(scenario, "travelers.3.personal_budget_ils", 4000)  # London costs Ran more than this.
    assert validate(plan, capped) == []
    assert any("התקרה האישית" in error for error in final_gate(plan, capped))
    given_up = [["budget", "personal_budget"], ["abroad_only"], ["everyone_travels"]]
    assert final_gate(plan, capped, given_up) == []
    team = Team(capped, Trace())
    [tradeoff] = team.over_caps(plan["alternatives"][0])
    assert tradeoff["traveler_id"] == "ran" and "4000" in tradeoff["issue"]


def test_the_tool_calls_of_the_rules_checker_are_in_the_trace(model):
    model(bookings(ROOMS), week(MEAT), CHECK_ALL, TRY, veto(3), order("itinerary"), week(), *CLEAN, review())
    _, events = run(S3)
    first, second = [event["tool_calls"] for event in events if event["agent"] == "rules_checker"]
    assert [call["passed"] for call in first] == [True, True, True, False, False] and len(first[3]["violations"]) == 3
    assert first[4] == {"tool": "try_change", "change": {"remove": "A-XXX"}, "passed": False}
    assert [call["passed"] for call in second] == [True] * 4


def test_the_final_gate_refuses_a_wrong_total(model):
    model(bookings(ROOMS), week(), *CLEAN, review())
    plan, _ = run(S3)
    assert final_gate(plan, S3) == []
    assert final_gate(edit(plan, "budget.total", 1), S3)
    assert final_gate(edit(plan, "days.3.items.0.activity_id", MEAT), S3)


def test_fixes_that_passed_alone_are_tried_together(model):
    model(bookings(ROOMS), week(), *CLEAN, review())
    plan, _ = run(S3)
    broken = edit(plan, "days.3.items.0.activity_id", MEAT)

    def together(*added: str, evening: str = None):
        rows = [{"change": {"remove": out, "add": new, "date": None, "start": start, "traveler_ids": None}}
                for out, new, start in zip((MEAT, "A-ETH-07"), added, (None, evening))]
        return fixes_work_together(Version(1, {}, {}, broken, rows, None, []), Job(S3))

    assert together(VEGETARIAN) is None
    assert together(VEGETARIAN, "A-ETH-10", evening="21:00") is True
    assert together(VEGETARIAN, "A-ETH-10") is False  # The bars open half an hour later.
    assert together("A-XXX", "A-ETH-10") is False


@pytest.fixture
def folders(monkeypatch, tmp_path):
    monkeypatch.setattr(run_team, "OUTPUTS", tmp_path / "outputs")
    monkeypatch.setattr(run_team, "RUNS", tmp_path / "runs")
    return tmp_path


def test_the_command_writes_the_plan_the_trace_and_the_log(model, folders):
    model(bookings(ROOMS), week(), *CLEAN, review())
    assert run_team.run_scenario(S3)
    assert sorted(path.name for path in (folders / "outputs").iterdir()) == [
        "trace_s3.json", "trip_plan_s3.json", "trip_plan_s3.md"]
    row = json.loads((folders / "runs/s3/runs.jsonl").read_text(encoding="utf-8"))
    assert row["success"] and row["input_tokens"] == 50
    assert (row["provider"], row["model"]) == ("fake", "fake-model")  # The model that answered, not the one in .env.
    assert len((folders / "runs/s3/events.jsonl").read_text(encoding="utf-8").splitlines()) > 5


def test_a_technical_failure_is_logged_and_writes_no_output(monkeypatch, folders, capsys):
    def refuse(*_):
        raise llm.LLMError("503 overloaded")

    monkeypatch.setitem(llm.PROVIDERS, "fake", refuse)
    monkeypatch.setenv("LLM_PRIMARY_PROVIDER", "fake")
    monkeypatch.setenv("LLM_PRIMARY_MODEL", "fake-model")
    monkeypatch.setenv("LLM_FALLBACK_PROVIDER", "")
    monkeypatch.setattr(llm.time, "sleep", lambda _: None)
    assert not run_team.run_scenario(S3)
    assert not (folders / "outputs").exists()
    assert "503 overloaded" in capsys.readouterr().err
    event = json.loads((folders / "runs/s3/events.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert (event["agent"], event["action"]) == ("logistics", "escalate") and event["technical_failures"]


def test_scenarios_without_enough_alternatives_do_not_stop_the_others(model, monkeypatch, folders, capsys):
    one, _ = made_up([person("p1", passport_expires="2027-04-20"), person("p2")], scenario_id="s1")
    none, _ = made_up([person("p1")], scenario_id="s2", trip={"start_date": "2027-04-10", "end_date": "2027-04-14"})
    scenarios = {"s1": one, "s2": none, "s3": S3, "s4": {**S3, "scenario_id": "s4"}}
    monkeypatch.setattr(run_team, "load_scenario", scenarios.get)
    monkeypatch.setattr("sys.argv", ["run_team.py"])
    clean = [bookings(ROOMS), week(), *CLEAN, review()]
    model(*ONE_ALTERNATIVE, *clean, *clean)
    with pytest.raises(SystemExit) as stop:
        run_team.main()
    assert stop.value.code == 1
    assert {path.stem for path in (folders / "outputs").glob("*.json")} == {
        "trip_plan_s3", "trace_s3", "trip_plan_s4", "trace_s4"}
    errors = capsys.readouterr().err
    assert "Only 1 legal" in errors and "דרכון" in errors
    assert "Only 0 legal" in errors and "אין תחבורה" in errors


def test_an_error_while_writing_does_not_stop_the_others(model, monkeypatch, folders, capsys):
    def broken(plan, scenario):
        raise OSError(f"cannot write {scenario['scenario_id']}")

    monkeypatch.setattr(run_team, "render_plan", broken)
    monkeypatch.setattr(run_team, "load_scenario", lambda name: {**S3, "scenario_id": name})
    monkeypatch.setattr("sys.argv", ["run_team.py"])
    model(*[bookings(ROOMS), week(), *CLEAN, review()] * 4)
    with pytest.raises(SystemExit) as stop:
        run_team.main()
    errors = capsys.readouterr().err
    assert stop.value.code == 1 and "cannot write s1" in errors and "cannot write s4" in errors


def test_a_failure_that_a_retry_solved_is_in_the_trace(monkeypatch):
    replies = [llm.LLMError("503 overloaded"), (json.dumps(order("itinerary")), llm.Usage(1, 1))]

    def once(*_):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setitem(llm.PROVIDERS, "fake", once)
    monkeypatch.setenv("LLM_PRIMARY_PROVIDER", "fake")
    monkeypatch.setenv("LLM_PRIMARY_MODEL", "fake-model")
    monkeypatch.setattr(llm.time, "sleep", lambda _: None)
    trace = Trace()
    trace.call("travel_agent", lambda: route_veto("rules_checker", [], {}), lambda out: ("revise", "תיקון"))
    [event] = trace.events
    assert event["action"] == "revise" and "503 overloaded" in event["technical_failures"][0]
