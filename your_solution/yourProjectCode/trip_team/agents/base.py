"""What all the agents share: the closed form, the result, and the loop that sends wrong answers back."""
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from pydantic import BaseModel, ConfigDict

from ..llm import LLMError, Usage
from ..prompts import load_prompt
from ..structured import ask_json
from ..world import REPO

AGENTS = REPO / "your_solution" / "stage3-agents"
ROUNDS = 3  # of proposing and checking one trip
CORRECTIONS = 3  # wrong answers that are sent back before giving up


class Form(BaseModel):
    """A closed object: every field is required and no other is allowed, as strict JSON modes need."""
    model_config = ConfigDict(extra="forbid")


class WrongStep(ValueError):
    """The model's answer breaks the agent's limits. The message goes back to the model."""


@dataclass
class Result:
    """The agent's answer, and what the trace needs."""
    output: dict
    corrections: list[str]
    model: str
    provider: str
    usage: Usage
    failures: list[str] = field(default_factory=list)  # technical failures that a retry solved
    tool_calls: list[dict] = field(default_factory=list)


def run_agent(prompt: Path, given: dict, form: type[Form],
              handle: Callable[[Any], tuple[Optional[dict], Optional[dict]]]) -> Result:
    """Ask the model until handle accepts its answer.

    handle gets each answer and returns (output, None) to finish, or (None, reply) to go on with a
    reply for the model. It raises WrongStep to send the answer back.
    Raises LLMError if there is no valid answer after CORRECTIONS wrong ones.
    """
    system, text = load_prompt(prompt), json.dumps(given, ensure_ascii=False)
    corrections, usage, failures = [], [], []
    while True:
        try:
            answer, reply = ask_json(system, text, form)
        except LLMError as error:
            error.usage = Usage.total([*usage, error.usage])
            raise
        usage.append(reply.usage)
        failures += reply.failures
        try:
            output, response = handle(answer)
        except WrongStep as problem:
            corrections.append(str(problem))
            if len(corrections) > CORRECTIONS:
                raise LLMError(f"{prompt.parent.name} gave no valid answer:\n" + "\n".join(corrections),
                               Usage.total(usage)) from None
            output, response = None, {"error": str(problem)}
        if output is not None:
            return Result(output, corrections, reply.model, reply.provider, Usage.total(usage), failures)
        # The model keeps no memory between calls, so each request carries the steps so far.
        text += (f"\n\n=== הצעד שלך ===\n{answer.model_dump_json()}"
                 f"\n\n=== התוצאה ===\n{json.dumps(response, ensure_ascii=False)}")
