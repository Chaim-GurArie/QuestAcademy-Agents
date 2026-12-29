"""Stage 4: run the whole team and write trip_plan and trace files to your_solution/outputs.

Examples:
    python run_team.py       all the scenarios, one after the other
    python run_team.py s2    one scenario
"""
import argparse
import json
import sys
import time
import traceback

from trip_team.flow import Team, TeamError
from trip_team.llm import LLMError, Target, Usage
from trip_team.official import validate, validate_trace
from trip_team.readable import render_plan
from trip_team.run_log import save_run
from trip_team.trace import Trace
from trip_team.world import PACK, REPO, load_scenario

OUTPUTS = REPO / "your_solution" / "outputs"
RUNS = REPO / "your_solution" / "yourProjectCode" / "runs" / "team"


def run_scenario(scenario: dict) -> bool:
    """Run the team, log the run, and write the outputs only if the final checks passed. Return whether they did."""
    name, trace, plan, problem = scenario["scenario_id"], Trace(), None, None
    start = time.monotonic()
    try:
        plan = Team(scenario, trace).run()
    except (LLMError, TeamError) as error:
        problem = f"{type(error).__name__}: {error}"
    except Exception as error:  # A bug in one scenario must not stop the others.
        traceback.print_exc()
        problem = f"Unexpected {type(error).__name__}: {error}"
    target = Target.from_env("PRIMARY")
    providers, models = zip(*(trace.answered_by or [(target.provider_name, target.model)]))
    run = save_run(RUNS / name, ", ".join(dict.fromkeys(providers)), ", ".join(dict.fromkeys(models)), plan,
                   validator_errors=None if plan is None else validate(plan, scenario),
                   technical_error=problem, usage=Usage.total(trace.usage), events=trace.events)
    seconds = round(time.monotonic() - start)
    if plan is None:
        print(f"\n{name} failed after {seconds} seconds ({run['run_id']}). Nothing was written to outputs.\n"
              f"{run['technical_error']}", file=sys.stderr)
        return False
    text = render_plan(plan, scenario)
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    for file, content in ((f"trip_plan_{name}.json", json.dumps(plan, ensure_ascii=False, indent=2)),
                          (f"trace_{name}.json", json.dumps(trace.events, ensure_ascii=False, indent=2)),
                          (f"trip_plan_{name}.md", text)):
        (OUTPUTS / file).write_text(content + "\n", encoding="utf-8")
    print(f"\n{text}\n\n## הבודק הרשמי\n- עבר, בלי שגיאות")
    for warning in validate_trace(trace.events, scenario, plan["status"])[1]:
        print(f"- הערה: {warning}")
    print(f"\n{name}: {plan['status']}, {seconds} seconds ({run['run_id']})")
    return True


def main() -> None:
    """Run one scenario, or all of them. The exit code is 1 if one of them failed."""
    names = sorted(path.stem for path in (PACK / "scenarios").glob("s*.json"))
    parser = argparse.ArgumentParser(description="Run the whole team and write the outputs")
    parser.add_argument("scenario", nargs="?", choices=names, help="default: all the scenarios")
    args = parser.parse_args()
    passed = []
    for name in [args.scenario] if args.scenario else names:
        print(f"\n{name}: the team is working. This can take several minutes.")
        try:
            passed.append(run_scenario(load_scenario(name)))
        except Exception:  # For example, a file that cannot be written. The other scenarios still run.
            traceback.print_exc()
            passed.append(False)
    sys.exit(0 if all(passed) else 1)


if __name__ == "__main__":
    main()
