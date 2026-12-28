"""Tests of the search for rules to give up."""
import pytest

from conftest import made_up, person
from trip_team.facts import destination_facts
from trip_team.relaxations import ENOUGH, find_options, smaller_scenario
from trip_team.world import load_scenario


def first_options(scenario: dict, **options) -> list:
    """Return the options of the first steps that together have ENOUGH."""
    rows = []
    for step in find_options(scenario, **options):
        rows += step
        if len(rows) >= ENOUGH:
            break
    return rows


def found(scenario: dict, **options) -> list:
    return [(row["destination"], row["relaxes"], row["left_out"]) for row in first_options(scenario, **options)]


def test_options_of_s4():
    assert found(load_scenario("s4")) == [("LON", ["budget"], []), ("ETH", ["abroad_only"], [])]


def test_someone_stays_home_only_if_there_is_no_other_way():
    scenario = {**load_scenario("s4"), "destinations_allowed": ["ETH", "ATH"]}
    assert found(scenario) == [("ETH", ["abroad_only"], []), ("ATH", ["everyone_travels"], ["yael"])]


def test_one_destination_over_budget():
    scenario, _ = made_up([person("p1"), person("p2"), person("p3")], group_budget_ils=5000)
    options = found(scenario)
    assert options[0] == ("ATH", ["budget"], [])
    assert {tuple(relaxes) for _, relaxes, _ in options[1:]} == {("everyone_travels",)}


def test_two_rules_together_when_one_is_not_enough():
    travelers = [person("p1", passport_expires="2027-04-20"), person("p2")]
    scenario, _ = made_up(travelers, group_budget_ils=100, destinations_allowed=["ETH", "ATH"])
    options = found(scenario)
    assert ("ETH", ["budget", "abroad_only"], []) in options
    assert ("ATH", ["budget", "everyone_travels"], ["p1"]) in options


def test_the_passport_rule_is_never_given_up():
    scenario, _ = made_up([person("p1", passport_expires="2027-04-20")])
    assert found(scenario) == []


def test_after_a_failure_a_legal_destination_is_an_option_too():
    scenario, _ = made_up([person("p1")])
    assert found(scenario) == []
    assert found(scenario, after_failure=True) == [("ATH", ["budget"], [])]


@pytest.mark.parametrize("scenario_id", ["s1", "s2", "s3", "s4"])
def test_every_option_is_legal_and_needs_all_its_rules(scenario_id):
    scenario = load_scenario(scenario_id)
    for row in first_options(scenario):
        smaller = smaller_scenario(scenario, row["destination"], row["left_out"])
        assert destination_facts(smaller, row["relaxes"])[0]["legal"]
        assert not destination_facts(smaller_scenario(scenario, row["destination"], []))[0]["legal"]
