"""Model access for all agents: one entry point, ask(), configured in .env."""
import json
import os
import subprocess
import sys
import time
from dataclasses import astuple, dataclass, field
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

ATTEMPTS = int(os.environ.get("LLM_ATTEMPTS") or 3)
RETRY_WAITS = [10, 30]  # seconds after the first and second failed attempts; later waits repeat the last
SCHEMA_REQUEST = "החזר רק JSON שמתאים ל-JSON Schema הזאת:"


@dataclass
class Usage:
    """Tokens and cost as the provider reported them. None means it did not report the value."""
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    cost_usd: Optional[float] = None

    @classmethod
    def total(cls, attempts: list) -> "Usage":
        """Add up the attempts that reported usage.

        A field is None if one of them did not report it, so a partial sum never looks complete.
        """
        rows = [astuple(usage) for usage in attempts if usage != cls()]
        return cls(*(None if None in column else sum(column) for column in zip(*rows)))


class LLMError(RuntimeError):
    """The model failed, but another attempt may succeed.

    usage is what the failed call used. When ask() raises the error, usage covers all
    attempts and failures lists every failed one.
    """

    def __init__(self, message: str, usage: Optional[Usage] = None):
        super().__init__(message)
        self.usage = usage or Usage()
        self.failures = []


class LLMConfigError(LLMError):
    """The configuration is wrong, for example a missing key. Retrying cannot help."""


class SchemaRefusedError(LLMError):
    """The provider refused a request that carries a JSON Schema. It may accept one without it."""


@dataclass
class Reply:
    """A model answer, the model that gave it, and the attempts that failed before it.

    usage covers all attempts, including the failed ones.
    """
    text: str
    model: str
    provider: str
    failures: list = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)


@dataclass
class Target:
    """The connection details of one model."""
    provider: str
    model: str
    base_url: str
    api_key: str = field(repr=False)  # Keeps the key out of printed output.

    @classmethod
    def from_env(cls, role: str) -> "Target":
        """Read the LLM_<role>_* variables. role is PRIMARY or FALLBACK."""
        return cls(
            provider=os.environ.get(f"LLM_{role}_PROVIDER", ""),
            model=os.environ.get(f"LLM_{role}_MODEL", ""),
            base_url=os.environ.get(f"LLM_{role}_BASE_URL", ""),
            api_key=os.environ.get(f"LLM_{role}_API_KEY", ""),
        )

    @property
    def provider_name(self) -> str:
        """Return the name for the log: the API host, or the provider if there is no URL."""
        return urlparse(self.base_url).hostname or self.provider


def ask_claude_code(target: Target, system: str, user: str, schema: Optional[dict] = None) -> tuple[str, Usage]:
    """Ask through the Claude Code CLI signed in on this computer.

    With a schema, Claude Code enforces the JSON structure of the answer.
    """
    command = ["claude", "-p", "--safe-mode", "--tools", "", "--no-session-persistence",
               "--output-format", "json", "--model", target.model, "--system-prompt", system]
    if schema:
        # Claude Code rejects the "$schema" key, which only names the JSON Schema version.
        schema = {key: value for key, value in schema.items() if key != "$schema"}
        command += ["--json-schema", json.dumps(schema, ensure_ascii=False)]
    # Without the key, the run uses the subscription and not the paid API account.
    env = {name: value for name, value in os.environ.items() if name != "ANTHROPIC_API_KEY"}
    try:
        run = subprocess.run(command, input=user, env=env, capture_output=True,
                             text=True, encoding="utf-8", timeout=900)
    except FileNotFoundError:
        raise LLMConfigError("claude command not found. Install Claude Code or use the api provider") from None
    except subprocess.TimeoutExpired:
        raise LLMError("Claude Code timed out after 15 minutes") from None
    try:
        answer = json.loads(run.stdout)
    except json.JSONDecodeError:
        raise LLMError(f"Claude Code failed: {(run.stderr or run.stdout).strip()[:300]}") from None
    tokens = answer.get("usage") or {}
    # Cached input is reported apart from input_tokens.
    input_parts = [tokens[name] for name in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
                   if tokens.get(name) is not None]
    usage = Usage(sum(input_parts) if input_parts else None, tokens.get("output_tokens"), answer.get("total_cost_usd"))
    if run.returncode or answer.get("is_error"):
        raise LLMError(f"Claude Code failed: {answer.get('result') or answer.get('errors')}", usage)
    if answer.get("structured_output") is not None:
        return json.dumps(answer["structured_output"], ensure_ascii=False), usage
    return answer["result"], usage


def declare_required(schema: Any) -> Any:
    """Return a copy of a JSON Schema in which every required property is also declared."""
    if isinstance(schema, list):
        return [declare_required(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    schema = {key: declare_required(value) for key, value in schema.items()}
    if isinstance(schema.get("required"), list):
        schema["properties"] = {**{name: {} for name in schema["required"]}, **schema.get("properties", {})}
    return schema


def is_closed(schema: Any) -> bool:
    """Return whether every object in a JSON Schema requires all its properties and allows no others."""
    if isinstance(schema, list):
        return all(map(is_closed, schema))
    if not isinstance(schema, dict):
        return True
    if schema.get("type") == "object" or isinstance(schema.get("properties"), dict):
        if schema.get("additionalProperties") is not False or set(schema.get("required", [])) != set(schema.get("properties", {})):
            return False
    return all(map(is_closed, schema.values()))


def ask_api(target: Target, system: str, user: str, schema: Optional[dict] = None) -> tuple[str, Usage]:
    """Ask through any API in the OpenAI format, such as OpenAI, Google or Anthropic.

    A schema is sent as response_format, for the provider to enforce.
    Raises SchemaRefusedError if a request with a schema is refused as a bad request.
    """
    try:
        import openai
    except ImportError:
        raise LLMConfigError("Missing library. Run: pip install -r requirements.txt") from None

    if not target.base_url or not target.api_key:
        raise LLMConfigError("BASE_URL or API_KEY is missing in .env")
    # ask() handles and logs the retries, so the library's own retries are off.
    client = openai.OpenAI(base_url=target.base_url, api_key=target.api_key, max_retries=0, timeout=900)
    options = {}
    if schema:
        # Gemini rejects a schema that requires a property without declaring it.
        schema = declare_required(schema)
        answer_format = {"name": "answer", "schema": schema}
        # Strict mode guarantees the structure, but providers accept it only for a closed schema.
        if is_closed(schema):
            answer_format["strict"] = True
        options["response_format"] = {"type": "json_schema", "json_schema": answer_format}
    try:
        response = client.chat.completions.create(
            model=target.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            **options,
        )
    except openai.APIStatusError as error:
        if schema and error.status_code == 400:
            raise SchemaRefusedError(f"API returned an error: {error}") from error
        # A bad request, key, permission or model name fails the same way every time.
        kind = LLMConfigError if error.status_code in (400, 401, 403, 404) else LLMError
        raise kind(f"API returned an error: {error}") from error
    except openai.OpenAIError as error:
        raise LLMError(f"Could not reach the API: {error}") from error
    usage = Usage(response.usage.prompt_tokens, response.usage.completion_tokens) if response.usage else Usage()
    answer = response.choices[0]
    if answer.finish_reason != "stop" or not answer.message.content:
        raise LLMError(f"Model did not finish its answer: {answer.finish_reason}", usage)
    return answer.message.content, usage


PROVIDERS = {"api": ask_api, "claude_code": ask_claude_code}


def try_model(target: Target, system: str, user: str, schema: Optional[dict],
              failures: list, attempts: list) -> Reply:
    """Ask one model up to ATTEMPTS times.

    If the provider refuses the schema, the schema moves into the system prompt and the model
    is asked again at once. This does not count as an attempt.
    Failed attempts are appended to failures, and the usage of every attempt to attempts.
    Raises LLMError after the last one.
    """
    if target.provider not in PROVIDERS or not target.model:
        raise LLMConfigError(f"Set a model and a valid provider in .env ({', '.join(PROVIDERS)})")
    attempt = 1
    while True:
        try:
            text, usage = PROVIDERS[target.provider](target, system, user, schema)
            attempts.append(usage)
            return Reply(text, target.model, target.provider_name, failures, Usage.total(attempts))
        except SchemaRefusedError as error:
            failures.append(f"{target.model}: the provider refused the JSON schema, "
                            f"asked again without enforcement. {error}")
            print(failures[-1], file=sys.stderr)
            system = f"{system}\n\n{SCHEMA_REQUEST}\n{json.dumps(schema, ensure_ascii=False)}"
            schema = None
        except LLMConfigError:
            raise
        except LLMError as error:
            attempts.append(error.usage)
            failures.append(f"{target.model}: attempt {attempt}/{ATTEMPTS} failed. {error}")
            print(failures[-1], file=sys.stderr)
            if attempt >= ATTEMPTS:
                raise
            time.sleep(RETRY_WAITS[min(attempt, len(RETRY_WAITS)) - 1])
            attempt += 1


def ask(system: str, user: str, schema: Optional[dict] = None) -> Reply:
    """Ask the primary model, then the fallback model if one is set.

    schema is an optional JSON Schema for the answer. Raises LLMError if no model answered.
    """
    failures, attempts, summary = [], [], []
    for role in ("PRIMARY", "FALLBACK"):
        target = Target.from_env(role)
        if role == "FALLBACK" and not target.provider:
            continue
        try:
            return try_model(target, system, user, schema, failures, attempts)
        except LLMError as error:
            summary.append(f"{role} ({target.provider}, {target.model}): {error}")
            if isinstance(error, LLMConfigError):
                failures.append(summary[-1])
    error = LLMError("No model answered.\n" + "\n".join(summary), Usage.total(attempts))
    error.failures = failures
    raise error


if __name__ == "__main__":
    try:
        reply = ask("ענה במשפט אחד קצר בעברית.", "החיבור עובד?")
    except LLMError as error:
        raise SystemExit(f"Error: {error}")
    print(f"{reply.model}: {reply.text}")
