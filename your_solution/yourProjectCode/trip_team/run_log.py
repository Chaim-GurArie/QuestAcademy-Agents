"""Append-only run log: up to five JSON Lines files per scenario.

runs.jsonl               one row per run, failed runs included (PK: run_id)
answers.jsonl            the returned plan (FK: run_id)
json_fixes.jsonl         only for answers that were not valid JSON: the original text and the fix (FK: run_id)
validation_errors.jsonl  one row per official validator error (PK: error_id, FK: run_id)
events.jsonl             only for the team: one row per trace event (FK: run_id)
"""
import json
import os
import uuid
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Optional

from trip_team.llm import Usage


def clean(text: str) -> str:
    """Mask API keys and the home folder path, because the log is published."""
    for name, value in os.environ.items():
        if name.endswith("_API_KEY") and value:
            text = text.replace(value, "***")
    return text.replace(str(Path.home()), "~")


def add_row(file: Path, row: dict) -> None:
    """Append one row to a JSON Lines file, creating its folder if needed."""
    file.parent.mkdir(parents=True, exist_ok=True)
    with open(file, "a", encoding="utf-8") as log:
        log.write(json.dumps(row, ensure_ascii=False) + "\n")


def save_run(folder: Path, provider: str, model: str, plan: Optional[dict] = None,
             json_fix: Optional[dict] = None, validator_errors: Optional[list[str]] = None,
             technical_error: Optional[str] = None, usage: Optional[Usage] = None,
             events: Optional[list[dict]] = None) -> dict:
    """Log one run and return its runs.jsonl row.

    validator_errors is None if there was no plan to check, and an empty list if the plan passed.
    usage adds input_tokens, output_tokens and cost_usd, which are None if the provider did not report them.
    """
    run_id = f"{folder.name}-{uuid.uuid4().hex[:8]}"
    run = {
        "run_id": run_id,
        "time": datetime.now().isoformat(timespec="seconds"),
        "provider": provider,
        "model": model,
        "success": validator_errors == [],
        "validator_errors": None if validator_errors is None else len(validator_errors),
        "technical_error": clean(technical_error) if technical_error else None,
        **asdict(usage or Usage()),
    }
    add_row(folder / "runs.jsonl", run)
    if plan is not None:
        add_row(folder / "answers.jsonl", {"run_id": run_id, "plan": plan})
    if json_fix:
        add_row(folder / "json_fixes.jsonl", {"run_id": run_id, **json_fix})
    for event in events or []:
        add_row(folder / "events.jsonl", {"run_id": run_id, **event})
    for number, error in enumerate(validator_errors or [], 1):
        # The validator writes every error as "type: message".
        kind, _, message = error.partition(": ")
        add_row(folder / "validation_errors.jsonl",
                {"error_id": f"{run_id}-e{number}", "run_id": run_id, "type": kind, "message": message})
    return run
