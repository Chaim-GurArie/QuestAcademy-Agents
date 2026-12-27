"""Tests of the single agent's code. No model is called and no .env is needed."""
import json

import run_single
from trip_team.llm import LLMError, Reply
from trip_team.official import check_plan


def saved_plan() -> dict:
    """Return a real plan from the log that passed the official validator."""
    lines = (run_single.RUNS / "s2" / "answers.jsonl").read_text(encoding="utf-8").splitlines()
    return next(row["plan"] for row in map(json.loads, lines) if row["run_id"] == "s2-7280f55d")


def read_rows(file) -> list:
    return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]


def test_json_wrapped_in_text_is_read():
    plan, fix = run_single.read_plan('Here is the plan:\n```json\n{"status": "feasible"}\n```\nEnjoy!')
    assert plan == {"status": "feasible"}
    assert fix["fixed"]


def test_failed_run_is_logged(tmp_path, monkeypatch):
    def failing_model(*args):
        error = LLMError("No model answered")
        error.failures = ["attempt 1/1 failed"]
        raise error

    monkeypatch.setattr(run_single, "RUNS", tmp_path)
    monkeypatch.setattr(run_single, "ask", failing_model)
    run_single.run_once("system", "user", {}, "s2")

    [row] = read_rows(tmp_path / "s2" / "runs.jsonl")
    assert row["success"] is False
    assert row["technical_error"] == "attempt 1/1 failed"
    assert not (tmp_path / "s2" / "answers.jsonl").exists()


def test_new_run_keeps_earlier_rows(tmp_path, monkeypatch):
    answer = json.dumps(saved_plan(), ensure_ascii=False)
    monkeypatch.setattr(run_single, "RUNS", tmp_path)
    monkeypatch.setattr(run_single, "ask", lambda *args: Reply(answer, "fake-model", "fake"))
    log = tmp_path / "s2" / "runs.jsonl"

    run_single.run_once("system", "user", {}, "s2")
    first = log.read_text(encoding="utf-8")
    run_single.run_once("system", "user", {}, "s2")

    assert log.read_text(encoding="utf-8").startswith(first)
    assert [row["success"] for row in read_rows(log)] == [True, True]
    assert len(read_rows(tmp_path / "s2" / "answers.jsonl")) == 2


def test_wrong_total_is_caught_by_official_validator():
    plan = saved_plan()
    assert check_plan(plan, "s2") == []
    plan["budget"]["total"] += 100
    errors = check_plan(plan, "s2")
    assert len(errors) == 1
    assert errors[0].startswith("budget:")
