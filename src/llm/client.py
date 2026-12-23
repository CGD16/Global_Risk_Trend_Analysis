"""Bounded communication with the local Docker Model Runner."""

import logging
import os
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


class InvalidModelOutput(ValueError):
    """The model did not return a complete, usable response."""


@lru_cache
def get_client() -> OpenAI:
    return OpenAI(
        base_url=BASE_URL,
        api_key="not-needed",
        timeout=120.0,
        max_retries=0,
    )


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
    response = get_client().chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        max_tokens=max_tokens,
        temperature=0,
        extra_body=THINKING_OFF,
        response_format=response_format,
    )
    if not response.choices:
        raise InvalidModelOutput("Missing response choices")
    choice = response.choices[0]
    if choice.finish_reason != "stop" or not choice.message.content:
        logger.warning(
            "LLM response rejected: finish_reason=%r content=%r usage=%s",
            choice.finish_reason,
            choice.message.content,
            response.usage,
        )
        raise InvalidModelOutput("Incomplete or empty model response")
    return (
        choice.message.content,
        response.usage.total_tokens if response.usage else None,
    )