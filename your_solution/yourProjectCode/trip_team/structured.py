"""Structured JSON answers: validate what the model returned and ask again if it is invalid."""
import json
import sys

from pydantic import BaseModel, ValidationError

from .llm import ATTEMPTS, LLMError, Reply, Usage, ask


def extract_json(text: str) -> dict:
    """Return the JSON object in the text, ignoring a code fence or words around it.

    Raises ValueError if there is none.
    """
    start = text.find("{")
    if start == -1:
        raise ValueError("No JSON object in the answer")
    value, _ = json.JSONDecoder().raw_decode(text, start)
    return value


def describe(error: ValueError) -> list[str]:
    """Turn a parsing or validation error into short lines the model can act on."""
    if isinstance(error, ValidationError):
        return [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()]
    return [str(error)]


def ask_json(system: str, user: str, schema: type[BaseModel]) -> tuple[BaseModel, Reply]:
    """Ask until the answer fits the pydantic model. Return it as an instance, with the model's reply.

    The reply's usage and failures cover the invalid answers too.
    Raises LLMError after ATTEMPTS invalid answers.
    """
    prompt, usage, failures = user, [], []
    for attempt in range(1, ATTEMPTS + 1):
        reply = ask(system, prompt, schema.model_json_schema())
        usage.append(reply.usage)
        failures += reply.failures
        try:
            answer = schema.model_validate(extract_json(reply.text))
            reply.usage, reply.failures = Usage.total(usage), failures
            return answer, reply
        except ValueError as error:  # Covers both JSON errors and pydantic's ValidationError.
            problems = "\n".join(f"- {line}" for line in describe(error))
        failures.append(f"{reply.model}: invalid answer {attempt}/{ATTEMPTS}\n{problems}")
        print(failures[-1], file=sys.stderr)
        prompt = (f"{user}\n\nהתשובה הקודמת שלך:\n{reply.text}\n\n"
                  f"היא נפסלה בגלל השגיאות האלה:\n{problems}\n\nתקן והחזר רק את ה-JSON המלא.")
    error = LLMError(f"No valid JSON after {ATTEMPTS} attempts. Last problems:\n{problems}", Usage.total(usage))
    error.failures = failures
    raise error
