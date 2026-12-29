"""Run the experiment. Every run is saved when it ends, and runs that are already saved are skipped.

Examples:
    python -m evaluation.run --times 1 --only s2     one run of each condition on s2
    python -m evaluation.run --times 3 --workers 6   the whole experiment
"""
import argparse
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from evaluation.baselines import CONDITIONS
from trip_team import llm
from trip_team.flow import Team, TeamError
from trip_team.llm import LLMError, Usage
from trip_team.run_log import clean
from trip_team.trace import Trace
from trip_team.world import PACK, REPO, read_json

HERE = REPO / "your_solution" / "evaluation"
RUNS = HERE / "runs"
SCENARIOS = {path.stem: path for folder in (PACK / "scenarios", HERE / "scenarios") for path in folder.glob("*.json")}
TESTED = ["s2", "s3", "h1", "h2", "h3", "h4"]
NO_ANSWER = ("No valid JSON", "gave no valid answer", "legal alternatives were found", "final checks refused")
calls = threading.local()  # .count: the requests of the run that this thread is doing


def count_calls() -> None:
    """Count every request to a model, repeated ones included."""
    for name, provider in list(llm.PROVIDERS.items()):
        def counted(*args, provider=provider, **kwargs):
            calls.count += 1
            return provider(*args, **kwargs)
        llm.PROVIDERS[name] = counted


def run_cell(condition: str, name: str, number: int) -> None:
    """Do one run and save it. A technical failure is saved too, and the cell stays open for another try."""
    file = RUNS / condition / name / f"{number}.json"
    scenario, trace = read_json(SCENARIOS[name]), Trace()
    calls.count, plan, error, usage = 0, None, None, Usage()
    awake, clock = time.monotonic(), time.time()
    try:
        if condition == "team":
            plan = Team(scenario, trace).run()
        else:
            plan, usage = CONDITIONS[condition](scenario)
    except (LLMError, TeamError) as problem:
        error, usage = str(problem), getattr(problem, "usage", usage)
    except Exception as problem:
        error = f"Unexpected {type(problem).__name__}: {problem}"
    if condition == "team":
        usage = Usage.total(trace.usage)
    seconds, passed = time.monotonic() - awake, time.time() - clock
    outcome = "plan" if plan is not None else "no_answer" if error is None or any(
        text in error for text in NO_ANSWER) else "interrupted"
    row = {"condition": condition, "scenario": name, "run": number, "outcome": outcome,
           "finished": time.strftime("%Y-%m-%dT%H:%M:%S"), "seconds": round(seconds),
           "slept": passed - seconds > 20, "calls": calls.count, "input_tokens": usage.input_tokens,
           "output_tokens": usage.output_tokens, "error": clean(error) if error else None,
           "plan": plan, "trace": trace.events}
    if outcome == "interrupted":
        file = file.with_name(f"{number}-interrupted-{int(clock)}.json")
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(row, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(row["finished"], condition, name, number, outcome, row["seconds"], flush=True)


def main() -> None:
    """Do every missing run."""
    parser = argparse.ArgumentParser(description="Run the experiment")
    parser.add_argument("--times", type=int, default=3)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--only", nargs="+", default=TESTED, choices=sorted(SCENARIOS))
    parser.add_argument("--conditions", nargs="+", default=[*CONDITIONS, "team"], choices=[*CONDITIONS, "team"])
    args = parser.parse_args()
    count_calls()
    cells = [(condition, name, number) for name in args.only for number in range(1, args.times + 1)
             for condition in args.conditions if not (RUNS / condition / name / f"{number}.json").exists()]
    print(f"{len(cells)} runs to do", flush=True)
    with ThreadPoolExecutor(args.workers) as pool:
        for _ in pool.map(lambda cell: run_cell(*cell), cells):
            pass


if __name__ == "__main__":
    main()
