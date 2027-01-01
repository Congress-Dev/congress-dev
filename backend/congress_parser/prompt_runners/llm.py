"""
Runs prompts on the models chosen on the admin pages, and records what they use.

Each kind of work is a task (prompts.llm_task) with a prompt, a model and a switch. The
address of Ollama and the key for Gemini are set there too (prompts.llm_provider).
"""

import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import litellm
import requests
from litellm import completion
from sqlalchemy.orm import Session as OrmSession

from congress_db.models import LLMModel, LLMProvider, LLMTask, LLMUsage, Prompt
from congress_db.session import engine

litellm.turn_off_message_logging = True
litellm._logging._disable_debugging()

OLLAMA = "ollama"
GEMINI = "gemini"

GEMINI_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"

# Gemini's limits are per minute and per day. Waiting this long covers the first kind
LIMIT_WAITS = (15, 30, 60)


class TaskUnavailable(Exception):
    """The task is turned off, or has no prompt or model that can be used"""


class ModelUnavailable(Exception):
    """
    The model can't be reached or refuses all calls, such as when it is not installed, the
    key is wrong or the limit is reached. Other calls would fail as well, so stop.
    """


@dataclass(frozen=True)
class Model:
    provider: str
    name: str
    input_price: Optional[float] = None
    output_price: Optional[float] = None

    @property
    def full_name(self) -> str:
        return f"{self.provider}/{self.name}"

    def cost(self, input_tokens: int, output_tokens: int) -> Optional[float]:
        if self.input_price is None or self.output_price is None:
            return None
        return (
            input_tokens * self.input_price + output_tokens * self.output_price
        ) / 1_000_000


@dataclass(frozen=True)
class Task:
    key: str
    model: Model
    prompt_id: Optional[int] = None
    prompt: str = ""
    fallback: Optional[Model] = None

    @property
    def prompt_parts(self) -> List[str]:
        return [part.strip() for part in self.prompt.split("=====")]


def to_model(row: LLMModel) -> Model:
    return Model(row.provider, row.name, row.input_price, row.output_price)


def get_task(key: str) -> Task:
    """
    Reads the settings of a task. Do this for each bill, so changes made on the admin
    pages are used right away.
    """
    with OrmSession(engine) as session:
        task = session.get(LLMTask, key)
        if task is None or not task.enabled:
            raise TaskUnavailable(f"{key} is turned off")
        if not task.prompt_parts:
            raise TaskUnavailable(f"{key} does not use prompts")
        prompt = session.get(Prompt, task.prompt_id) if task.prompt_id else None
        model = session.get(LLMModel, task.llm_model_id) if task.llm_model_id else None
        if prompt is None:
            raise TaskUnavailable(f"{key} has no prompt")
        if model is None or not model.enabled or model.kind != "text":
            raise TaskUnavailable(f"{key} has no model that is turned on")
        fallback = (
            session.get(LLMModel, task.fallback_model_id)
            if task.has_fallback and task.fallback_model_id
            else None
        )
        return Task(
            key=key,
            model=to_model(model),
            prompt_id=prompt.prompt_id,
            prompt=prompt.prompt,
            fallback=to_model(fallback) if fallback and fallback.enabled else None,
        )


def record_usage(**values) -> None:
    # A connection of its own, so that it is kept if the caller rolls back
    try:
        with OrmSession(engine) as session:
            session.add(LLMUsage(**values))
            session.commit()
    except Exception:
        logging.exception("Could not record model usage")


def ollama_host() -> str:
    with OrmSession(engine) as session:
        row = session.get(LLMProvider, OLLAMA)
        if row is None or not row.base_url:
            raise ModelUnavailable("The address of the Ollama server is not set. Add it under Connections")
        return row.base_url.rstrip("/")


def gemini_key() -> str:
    with OrmSession(engine) as session:
        row = session.get(LLMProvider, GEMINI)
        if row is None or not row.api_key:
            raise ModelUnavailable("There is no Gemini key yet. Add it under Connections")
        return row.api_key


def provider_options(model: Model, json: bool, num_ctx: int) -> Dict[str, Any]:
    if model.provider == OLLAMA:
        return {
            "api_base": ollama_host(),
            "format": "json" if json else None,
            "num_ctx": num_ctx,
            "timeout": 60,
        }
    if model.provider == GEMINI:
        options: Dict[str, Any] = {"api_key": gemini_key(), "timeout": 120}
        if json:
            options["response_format"] = {"type": "json_object"}
        return options
    raise ModelUnavailable(f"Unknown provider {model.provider}")


def ollama_has(name: str) -> bool:
    try:
        response = requests.post(
            f"{ollama_host()}/api/show", json={"model": name}, timeout=10
        )
        return response.status_code == 200
    except (requests.RequestException, ModelUnavailable):
        return False


def stops_all_calls(model: Model, error: Exception) -> bool:
    """Whether other calls to the model would fail as well"""
    if isinstance(error, litellm.Timeout):
        return False
    if model.provider == OLLAMA:
        # LiteLLM reports most of its errors as connection errors, so ask the server
        return not ollama_has(model.name)
    return isinstance(
        error,
        (
            litellm.APIConnectionError,
            litellm.AuthenticationError,
            litellm.PermissionDeniedError,
            litellm.NotFoundError,
            litellm.RateLimitError,
        ),
    )


def run_query(
    query: str,
    task: Task,
    *,
    model: Optional[Model] = None,
    prompt_batch_id: Optional[int] = None,
    num_ctx: int = 4096,
    json: bool = True,
    max_tokens: int = 10000,
    wait_for_limit: bool = True,
):
    """
    Runs a query on the task's model, or on the given one. Raises ModelUnavailable if
    there is no point in trying other queries.
    """
    model = model or task.model
    options = provider_options(model, json, num_ctx)
    waits = list(LIMIT_WAITS) if wait_for_limit else []

    while True:
        start_time = time.monotonic()
        usage = {
            "task_key": task.key,
            "provider": model.provider,
            "model": model.name,
            "prompt_id": task.prompt_id,
            "prompt_batch_id": prompt_batch_id,
        }
        try:
            response = completion(
                model=model.full_name,
                messages=[{"role": "user", "content": query}],
                max_tokens=max_tokens,
                **options,
            )
        except Exception as error:
            # Only the kind of error, messages can hold parts of the request
            kind = type(error).__name__
            record_usage(
                **usage,
                duration_ms=int((time.monotonic() - start_time) * 1000),
                error=kind,
            )
            if isinstance(error, litellm.RateLimitError) and waits:
                time.sleep(waits.pop(0))
                continue
            if stops_all_calls(model, error):
                raise ModelUnavailable(f"{model.full_name}: {kind}") from error
            raise

        duration_ms = int((time.monotonic() - start_time) * 1000)
        input_tokens, output_tokens = count_tokens(response)
        record_usage(
            **usage,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost=model.cost(input_tokens, output_tokens),
            duration_ms=duration_ms,
        )
        logging.info(
            "Model response",
            extra={
                "model": {
                    "name": model.full_name,
                    "response_time": duration_ms / 1000,
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": input_tokens + output_tokens,
                }
            },
        )
        return response


def count_tokens(response) -> tuple:
    usage = getattr(response, "usage", None)
    if not usage:
        return 0, 0
    input_tokens = getattr(usage, "prompt_tokens", 0) or 0
    output_tokens = getattr(usage, "completion_tokens", 0) or 0
    total = getattr(usage, "total_tokens", 0) or 0
    # The total always includes thinking, the output doesn't for every model
    return input_tokens, max(output_tokens, total - input_tokens)


def available_models() -> Dict[str, Dict[str, Any]]:
    """The models that the providers offer right now, for the admin pages"""
    return {OLLAMA: _ollama_models(), GEMINI: _gemini_models()}


def _ollama_models() -> Dict[str, Any]:
    try:
        response = requests.get(f"{ollama_host()}/api/tags", timeout=10)
        response.raise_for_status()
        names = [x["name"] for x in response.json().get("models", [])]
        return {"available": True, "models": sorted(names), "detail": None}
    except ModelUnavailable as reason:
        return {"available": False, "models": [], "detail": str(reason)}
    except (requests.RequestException, ValueError):
        return {
            "available": False,
            "models": [],
            "detail": "The Ollama server can't be reached",
        }


def _gemini_models() -> Dict[str, Any]:
    try:
        key = gemini_key()
    except ModelUnavailable as reason:
        return {"available": False, "models": [], "detail": str(reason)}
    try:
        response = requests.get(
            GEMINI_MODELS_URL,
            headers={"x-goog-api-key": key},
            params={"pageSize": 1000},
            timeout=10,
        )
        response.raise_for_status()
        names = [
            x["name"].removeprefix("models/")
            for x in response.json().get("models", [])
            if "generateContent" in x.get("supportedGenerationMethods", [])
        ]
        return {"available": True, "models": sorted(names), "detail": None}
    except (requests.RequestException, ValueError):
        return {
            "available": False,
            "models": [],
            "detail": "Gemini can't be reached, or refused the key",
        }
