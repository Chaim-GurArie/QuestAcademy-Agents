"""The official validator, validate.py, as functions."""
import copy
import importlib.util
from functools import lru_cache
from types import ModuleType
from typing import Optional

from .world import PACK, load_scenario


@lru_cache  # The facts sheet asks for many costs, and the file never changes during a run.
def load_validator() -> ModuleType:
    """Import validate.py from the read-only task folder."""
    spec = importlib.util.spec_from_file_location("validate", PACK / "selfValidationTool" / "validate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_plan(plan: dict, scenario_id: str) -> list[str]:
    """Return the errors the official validator found. An empty list means the plan passed."""
    validator = load_validator()
    world = validator.World(str(PACK / "data"))
    try:
        # The validator adds its own fields to the plan, so it gets a copy.
        errors, _ = validator.check_trip_plan(world, load_scenario(scenario_id), copy.deepcopy(plan))
        return errors
    except Exception as error:
        # A malformed plan can crash the validator. That is a finding to log, not a reason to stop.
        return [f"crash: {type(error).__name__}: {error}"]


def compute_cost(plan: dict, scenario: dict) -> Optional[dict]:
    """Return the validator's own cost: total, by_category and per_traveler.

    Returns None if it cannot be computed. Items that are not in the data are not counted.
    """
    validator = load_validator()
    plan = copy.deepcopy(plan)
    try:
        validator.compute(validator.World(str(PACK / "data")), scenario, plan, [])
    except Exception:
        # A malformed plan can crash the validator, as in check_plan.
        return None
    return plan.get("_computed")
