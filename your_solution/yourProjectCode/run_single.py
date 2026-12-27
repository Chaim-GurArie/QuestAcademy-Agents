"""Stage 1: run the single agent on one scenario and log every run.

The answer is checked and logged as is. The agent is never asked to fix its plan.

Examples:
    python run_single.py               s2 and then s3, one run each
    python run_single.py s2 --times 3  three runs of s2
"""
import argparse
import json
import re
from typing import Any, Optional

from trip_team.llm import LLMError, Target, ask
from trip_team.official import check_plan
from trip_team.readable import render_plan
from trip_team.run_log import save_run
from trip_team.structured import extract_json
from trip_team.world import PACK, REPO, load_scenario, read_json

STAGE = REPO / "your_solution" / "stage1-single-agent"
RUNS = REPO / "your_solution" / "yourProjectCode" / "runs" / "single_agent"

DATA = ["data/rules.json", "data/transport.json", "data/hotels.json", "data/activities.json"]
DEFAULT_SCENARIOS = ["s2", "s3"]  # the scenarios of stage 1


def load_prompt() -> str:
    """Return the system prompt from the text block in prompt.md."""
    # Read from the submitted file, so the prompt we hand in is the one that ran.
    text = (STAGE / "prompt.md").read_text(encoding="utf-8")
    block = re.search(r"```text\n(.+?)\n```", text, re.DOTALL)
    if not block:
        raise SystemExit("No ```text block with the prompt in prompt.md")
    return block[1]


def build_input(scenario_id: str) -> str:
    """Join the scenario and the DATA files, each under its file name."""
    files = [f"scenarios/{scenario_id}.json"] + DATA
    return "\n\n".join(f"=== {name} ===\n{(PACK / name).read_text(encoding='utf-8')}" for name in files)


def read_plan(answer: str) -> tuple[Optional[dict], Optional[dict]]:
    """Parse the answer and return (plan, json_fix).

    plan is None if no JSON could be read. json_fix is None if the answer was already valid JSON.
    """
    try:
        return json.loads(answer), None
    except ValueError as error:
        problem = str(error)
    try:
        plan, fix = extract_json(answer), "Extracted the JSON object from the text around it"
    except ValueError:
        plan, fix = None, None
    return plan, {"original_text": answer, "problem": problem, "fix": fix, "fixed": plan is not None}


def run_once(system: str, user: str, schema: dict, scenario_id: str) -> tuple[dict, Any, Optional[list[str]]]:
    """Run the agent once, log the result and return (log row, plan, validator errors).

    Failed runs are logged too. Without a plan, the plan and the errors are None.
    """
    folder = RUNS / scenario_id
    try:
        reply = ask(system, user, schema)
    except LLMError as error:
        target = Target.from_env("PRIMARY")
        run = save_run(folder, target.provider_name, target.model,
                       technical_error="\n".join(error.failures), usage=error.usage)
        return run, None, None

    problems = list(reply.failures)
    plan, json_fix = read_plan(reply.text)
    if plan is None:
        problems.append("Answer is not valid JSON and could not be fixed")
    errors = None if plan is None else check_plan(plan, scenario_id)
    run = save_run(folder, reply.provider, reply.model, plan, json_fix, validator_errors=errors,
                   technical_error="\n".join(problems), usage=reply.usage)
    return run, plan, errors


def show(run: dict, plan: Any, errors: Optional[list[str]], scenario_id: str) -> None:
    """Print the plan for people, and the result of the official validator."""
    print(f"\n{run['run_id']} ({run['model']})")
    if run["technical_error"]:
        print(f"Technical error: {run['technical_error']}")
    if plan is None:
        print("אין תוכנית להצגה")
        return
    print(render_plan(plan, load_scenario(scenario_id)))
    print("\n## הבודק הרשמי")
    print("\n".join(f"- {error}" for error in errors) if errors else "- עבר, בלי שגיאות")


def main() -> None:
    """Parse the command line and run the agent the requested number of times."""
    parser = argparse.ArgumentParser(description="Run the single agent and log every run")
    parser.add_argument("scenario", nargs="?", help="default: s2 and then s3",
                        choices=sorted(path.stem for path in (PACK / "scenarios").glob("s*.json")))
    parser.add_argument("--times", type=int, default=1, help="how many runs of each scenario (default: 1)")
    args = parser.parse_args()

    system = load_prompt()
    schema = read_json(PACK / "output-format" / "trip_plan.schema.json")
    for scenario_id in [args.scenario] if args.scenario else DEFAULT_SCENARIOS:
        user = build_input(scenario_id)
        for number in range(1, args.times + 1):
            print(f"\n{scenario_id}: run {number}/{args.times}. This can take a few minutes.")
            result = run_once(system, user, schema, scenario_id)
            try:
                show(*result, scenario_id)
            except Exception as error:
                # The run is already logged. A display problem must not stop the next runs.
                print(f"Could not show the plan: {type(error).__name__}")


if __name__ == "__main__":
    main()
