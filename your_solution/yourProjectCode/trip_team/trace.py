"""The run's trace: one event for every message between the travel agent and the other agents."""
import time
from datetime import datetime
from typing import Any, Callable, Optional

from .agents.base import Result
from .llm import LLMError, Usage
from .run_log import clean

MANAGER = "travel_agent"


def brief(call: dict) -> dict:
    """Return a tool call in a few words: what the tool found, or the change it tried and if it worked."""
    if call["tool"] == "try_change":
        change = {key: value for key, value in call["change"].items() if value is not None}
        return {"tool": "try_change", "change": change, "passed": call["result"]["passed"]}
    return {"tool": call["tool"], "passed": not call["result"], "violations": [row["message"] for row in call["result"]]}


class Trace:
    """Collects events as they happen.

    Each event has the official fields step, agent, action, summary and round. We add to, time and,
    for a model call, seconds and tokens. tool_calls, corrections and technical_failures appear only if there were any.
    """

    def __init__(self) -> None:
        self.events = []
        self.round = 1
        self.usage = []
        self.answered_by = {}  # (provider, model) of every answer, in order

    def add(self, agent: str, to: str, action: str, summary: str, **extra: Any) -> None:
        """Add one event with the current time and round."""
        self.events.append({"step": len(self.events) + 1, "agent": agent, "action": action, "summary": clean(summary),
                            "round": self.round, "to": to, "time": datetime.now().isoformat(timespec="seconds"),
                            **{key: value for key, value in extra.items() if value not in (None, [])}})

    def call(self, agent: str, ask: Callable[[], Result],
             describe: Callable[[dict], tuple[str, str]], to: str = MANAGER) -> dict:
        """Run an agent, add its answer as an event and return its output.

        describe turns the output into (action, summary). A failed call is added too, and its error is raised.
        """
        start = time.monotonic()
        try:
            result = ask()
        except LLMError as error:
            self.usage.append(error.usage)
            self.add(agent, to, "escalate", "תקלה טכנית: הסוכן לא החזיר תשובה תקינה",
                     **self.numbers(start, error.usage), technical_failures=self.lines([*error.failures, str(error)]))
            raise
        self.usage.append(result.usage)
        self.answered_by[result.provider, result.model] = True
        self.add(agent, to, *describe(result.output), **self.numbers(start, result.usage),
                 tool_calls=[brief(call) for call in result.tool_calls], corrections=self.lines(result.corrections), technical_failures=self.lines(result.failures))
        return result.output

    @staticmethod
    def lines(texts: list) -> list[str]:
        """Return the texts without keys and personal paths."""
        return [clean(text) for text in texts]

    @staticmethod
    def numbers(start: float, usage: Usage) -> dict[str, Optional[float]]:
        """Return how long a call took and its tokens."""
        return {"seconds": round(time.monotonic() - start, 1),
                "input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens}
