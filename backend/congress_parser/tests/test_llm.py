from types import SimpleNamespace

import litellm
import pytest

from congress_parser.importers import prompts
from congress_parser.prompt_runners import llm

GEMINI = llm.Model("gemini", "gemini-test", 1.0, 10.0)
OLLAMA = llm.Model("ollama", "local:7b")


@pytest.fixture
def calls(monkeypatch):
    """Records usage and the arguments sent to the provider, without any of them"""
    state = SimpleNamespace(usage=[], sent=[], waits=[], answers=[])

    def completion(**kwargs):
        state.sent.append(kwargs)
        answer = state.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(llm, "completion", completion)
    monkeypatch.setattr(llm, "record_usage", lambda **x: state.usage.append(x))
    monkeypatch.setattr(llm.time, "sleep", state.waits.append)
    monkeypatch.setattr(llm, "gemini_key", lambda: "test-key")
    monkeypatch.setattr(llm, "ollama_host", lambda: "http://ollama")
    return state


def answer(prompt, completion, total):
    return SimpleNamespace(
        usage=SimpleNamespace(
            prompt_tokens=prompt, completion_tokens=completion, total_tokens=total
        )
    )


def rate_limit():
    return litellm.RateLimitError("secret text", "gemini", "gemini-test")


def test_records_tokens_and_cost_for_the_task_and_model(calls):
    # 50 tokens of thinking are only in the total
    calls.answers = [answer(1000, 100, 1150)]
    task = llm.Task("bill_tagger", GEMINI, prompt_id=5)

    llm.run_query("text", task, prompt_batch_id=7)

    (row,) = calls.usage
    assert (row["task_key"], row["provider"], row["model"]) == (
        "bill_tagger",
        "gemini",
        "gemini-test",
    )
    assert (row["prompt_id"], row["prompt_batch_id"]) == (5, 7)
    assert (row["input_tokens"], row["output_tokens"]) == (1000, 150)
    assert row["cost"] == pytest.approx(0.0025)


def test_each_provider_gets_its_own_options(calls):
    calls.answers = [answer(1, 1, 2), answer(1, 1, 2)]

    llm.run_query("text", llm.Task("a", OLLAMA), num_ctx=9000)
    llm.run_query("text", llm.Task("a", OLLAMA), model=GEMINI)

    ollama, gemini = calls.sent
    assert ollama["model"] == "ollama/local:7b"
    assert (ollama["num_ctx"], ollama["format"]) == (9000, "json")
    assert ollama["api_base"] == "http://ollama"
    assert "api_key" not in ollama
    assert gemini["api_key"] == "test-key"
    assert gemini["model"] == "gemini/gemini-test"
    assert gemini["response_format"] == {"type": "json_object"}
    assert "api_base" not in gemini and "num_ctx" not in gemini
    # A local model has no price
    assert calls.usage[0]["cost"] is None


def test_waits_for_a_limit_and_then_stops(calls):
    calls.answers = [rate_limit() for _ in range(4)]

    with pytest.raises(llm.ModelUnavailable) as error:
        llm.run_query("text", llm.Task("a", GEMINI))

    assert calls.waits == list(llm.LIMIT_WAITS)
    assert [x["error"] for x in calls.usage] == ["RateLimitError"] * 4
    assert "secret text" not in str(error.value)


def test_does_not_wait_when_a_user_is_waiting(calls):
    calls.answers = [rate_limit()]

    with pytest.raises(llm.ModelUnavailable):
        llm.run_query("text", llm.Task("a", GEMINI), wait_for_limit=False)

    assert calls.waits == []


@pytest.mark.parametrize("installed, expected", [(True, ValueError), (False, llm.ModelUnavailable)])
def test_only_stops_for_ollama_if_the_model_is_gone(calls, monkeypatch, installed, expected):
    monkeypatch.setattr(llm, "ollama_has", lambda name: installed)
    calls.answers = [ValueError("bad answer")]

    with pytest.raises(expected):
        llm.run_query("text", llm.Task("a", OLLAMA))


def test_gemini_needs_a_key(calls, monkeypatch):
    def no_key():
        raise llm.ModelUnavailable("no key")

    monkeypatch.setattr(llm, "gemini_key", no_key)

    with pytest.raises(llm.ModelUnavailable):
        llm.run_query("text", llm.Task("a", GEMINI))

    assert calls.sent == []


def test_import_stops_at_the_first_unavailable_model(monkeypatch):
    seen = []

    def runner(version_id, task):
        seen.append(version_id)
        raise llm.ModelUnavailable("gone")

    monkeypatch.setattr(prompts, "get_task", lambda key: llm.Task(key, OLLAMA))
    monkeypatch.setattr(prompts, "get_outstanding_legis_versions", lambda key: [3, 2, 1])
    monkeypatch.setitem(prompts.RUNNERS, "bill_tagger", runner)

    prompts.run_task("bill_tagger")

    assert seen == [3]


def test_import_does_nothing_for_a_task_that_is_off(monkeypatch):
    def get_task(key):
        raise llm.TaskUnavailable(key)

    monkeypatch.setattr(prompts, "get_task", get_task)
    monkeypatch.setattr(
        prompts, "get_outstanding_legis_versions", lambda key: pytest.fail("looked")
    )

    prompts.run_task("bill_tagger")
