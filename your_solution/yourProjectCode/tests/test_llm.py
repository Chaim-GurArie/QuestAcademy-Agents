"""Tests of the model connection: a refused JSON schema and wrong settings. The API client is fake."""
import json
from types import SimpleNamespace

import openai
import pytest

from trip_team.llm import LLMError, ask

SCHEMA = {"type": "object", "required": ["status"]}


def bad_request() -> openai.BadRequestError:
    """Return the error without a real response, whose HTTP library depends on the openai version."""
    error = openai.BadRequestError.__new__(openai.BadRequestError, "schema not supported")
    error.status_code = 400
    return error


def answer(text: str) -> SimpleNamespace:
    choice = SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=text))
    return SimpleNamespace(usage=None, choices=[choice])


@pytest.fixture
def fake_api(monkeypatch):
    """Replace the API client. Returns (results to give in order, requests received)."""
    results, requests = [], []

    def create(**request):
        requests.append(request)
        result = results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(openai, "OpenAI", lambda **options: client)
    settings = {"PRIMARY_PROVIDER": "api", "PRIMARY_MODEL": "fake-model", "PRIMARY_API_KEY": "fake-key",
                "PRIMARY_BASE_URL": "https://example.test", "FALLBACK_PROVIDER": ""}
    for name, value in settings.items():
        monkeypatch.setenv(f"LLM_{name}", value)
    return results, requests


def test_refused_schema_is_sent_again_in_the_prompt(fake_api):
    results, requests = fake_api
    results += [bad_request(), answer('{"status": "feasible"}')]

    reply = ask("system", "user", SCHEMA)

    assert reply.text == '{"status": "feasible"}'
    assert len(requests) == 2
    assert "response_format" in requests[0]
    assert "response_format" not in requests[1]
    assert json.dumps(SCHEMA) in requests[1]["messages"][0]["content"]
    assert "refused the JSON schema" in reply.failures[0]


def test_second_refusal_is_a_configuration_error(fake_api):
    results, requests = fake_api
    results += [bad_request(), bad_request()]

    with pytest.raises(LLMError) as caught:
        ask("system", "user", SCHEMA)

    assert len(requests) == 2
    assert len(caught.value.failures) == 2


@pytest.mark.parametrize("name, value, reason", [
    ("PROVIDER", "other", "Unknown provider 'other'"), ("PROVIDER", "", "Unknown provider ''"),
    ("MODEL", "", "MODEL is missing"), ("API_KEY", "", "API_KEY is missing"),
])
def test_wrong_settings_give_a_clear_error(fake_api, monkeypatch, name, value, reason):
    monkeypatch.setenv(f"LLM_PRIMARY_{name}", value)
    with pytest.raises(LLMError, match=reason):
        ask("system", "user")
    assert fake_api[1] == []
