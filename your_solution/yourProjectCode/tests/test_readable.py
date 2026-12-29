"""Tests of the readable plan."""
from trip_team.readable import render_plan
from trip_team.world import load_scenario

PLAN = {
    "scenario_id": "s2", "status": "feasible", "destination": "ETH",
    "transport": [{"transport_id": "T-ETH-F1", "date": "2027-03-11",
                   "traveler_ids": ["noa", "dana", "itai", "ran", "yael"]}],
    "budget": {"total": 1},
}


def test_names_and_computed_cost_are_shown():
    text = render_plan(PLAN, load_scenario("s2"))
    assert "טיסה פנימית תל אביב לאילת (בוקר). נוסעים: כולם" in text
    assert "T-ETH-F1" not in text
    assert '1,400 ש"ח מתוך תקציב של 17,500 ש"ח' in text  # 5 tickets at 280
    assert 'הסכום שכתוב בתוכנית שונה מהחישוב: 1 ש"ח' in text


def test_ids_become_names_and_equal_tradeoffs_are_joined():
    rows = [{"traveler_id": one, "issue": "אין ארוחה", "decision": "בלי ארוחה", "reason": "ו-A-ETH-06 סגורה"}
            for one in ("noa", "dana")]
    text = render_plan({**PLAN, "tradeoffs": rows}, load_scenario("s2"))
    assert "- אין ארוחה (נועה, דנה)" in text and text.count("סיבה:") == 1
    assert "A-ETH-06" not in text and "הפרדס" in text


def test_gaps_and_unknown_ids_are_marked():
    text = render_plan({**PLAN, "lodging": [{"hotel_id": "H-XXX"}, None], "days": "none"}, load_scenario("s2"))
    assert "H-XXX (לא בנתונים)" in text
    assert "חסר בתוכנית" in text
