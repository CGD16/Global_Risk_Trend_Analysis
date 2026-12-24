"""Bounded communication with the language model: local, or Gemini on the server."""

import logging
import os
import time
from functools import lru_cache

from openai import OpenAI, omit
from pydantic import BaseModel

logger = logging.getLogger("uvicorn.error")

# The Ollama/4090 setup wins if configured, then Docker/3060, then the Docker defaults.
MODEL = (
    os.getenv("LLM_MODEL_4090")
    or os.getenv("LLM_MODEL_3060")
    or "ai/qwen3.5:9B-UD-Q4_K_XL"
)
BASE_URL = (
    os.getenv("LLM_BASE_URL_ollama")
    or os.getenv("LLM_BASE_URL_docker")
    or "http://localhost:12434/engines/v1"
)
BACKEND = os.getenv("LLM_BACKEND_ollama") or os.getenv("LLM_BACKEND_docker") or "docker"

# Docker Model Runner and Ollama switch thinking off differently.
THINKING_OFF = (
    {"reasoning_effort": "none"}
    if BACKEND == "ollama"
    else {"chat_template_kwargs": {"enable_thinking": False}}
)

# Only used if chosen explicitly, so a key in .env alone never sends texts to Google.
GEMINI = os.getenv("LLM_PROVIDER") == "gemini"
if GEMINI:
    BACKEND = "gemini"
    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
    MODEL = os.getenv("GEMINI_MODEL") or "gemini-3.5-flash-lite"
    # Current Gemini models always think a little, which counts as output.
    THINKING_OFF = {"reasoning_effort": "low"}
THINKING_TOKENS = 4096 if GEMINI else 0
# The free tier allows a limited number of requests per minute.
SECONDS_PER_REQUEST = 60 / float(os.getenv("GEMINI_RPM") or 10) if GEMINI else 0.0
_next_request = 0.0


class InvalidModelOutput(ValueError):
    """The model did not return a complete, usable response."""


@lru_cache
def get_client() -> OpenAI:
    key = os.getenv("GEMINI_API_KEY", "").strip() if GEMINI else "not-needed"
    if not key:
        raise ValueError("GEMINI_API_KEY is missing")
    return OpenAI(
        base_url=BASE_URL,
        api_key=key,
        timeout=120.0,
        max_retries=4 if GEMINI else 0,  # the free tier is sometimes overloaded
    )


def _wait_for_turn() -> None:
    global _next_request
    now = time.monotonic()
    if now < _next_request:
        time.sleep(_next_request - now)
    _next_request = max(now, _next_request) + SECONDS_PER_REQUEST


def complete(
    system: str,
    prompt: str,
    max_tokens: int = 512,
    schema: type[BaseModel] | None = None,
) -> tuple[str, int | None]:
    """Return text and token usage; with a schema, the server only allows matching JSON."""
    response_format = omit
    if schema:
        response_format = {
            "type": "json_schema",
            "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()},
        }
    client = get_client()
    _wait_for_turn()
    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        max_tokens=max_tokens + THINKING_TOKENS,
        temperature=0,
        extra_body=THINKING_OFF,
        response_format=response_format,
    )
    if not response.choices:
        raise InvalidModelOutput("Missing response choices")
    choice = response.choices[0]
    if choice.finish_reason != "stop" or not choice.message.content:
        logger.warning(
            "LLM response rejected: finish_reason=%r characters=%d usage=%s",
            choice.finish_reason,
            len(choice.message.content or ""),  # logs on the server are public
            response.usage,
        )
        raise InvalidModelOutput("Incomplete or empty model response")
    return (
        choice.message.content,
        response.usage.total_tokens if response.usage else None,
    )
