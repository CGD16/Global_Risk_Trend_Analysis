from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import BaseModel

from src.llm import client


@pytest.mark.parametrize(
    "choices",
    [
        [],
        [
            SimpleNamespace(
                finish_reason="length", message=SimpleNamespace(content="partial")
            )
        ],
        [SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=""))],
    ],
)
def test_rejects_missing_empty_or_truncated_response(monkeypatch, choices):
    fake = Mock()
    fake.chat.completions.create.return_value = SimpleNamespace(
        choices=choices, usage=None
    )
    monkeypatch.setattr(client, "get_client", lambda: fake)
    with pytest.raises(client.InvalidModelOutput):
        client.complete("system", "prompt")


def test_completion_preserves_model_configuration(monkeypatch):
    fake = Mock()
    fake.chat.completions.create.return_value = SimpleNamespace(
        choices=[
            SimpleNamespace(
                finish_reason="stop", message=SimpleNamespace(content="Hello")
            )
        ],
        usage=SimpleNamespace(total_tokens=15),
    )
    monkeypatch.setattr(client, "get_client", lambda: fake)
    assert client.complete("system", "prompt") == ("Hello", 15)
    kwargs = fake.chat.completions.create.call_args.kwargs
    assert kwargs["model"] == client.MODEL
    assert kwargs["max_tokens"] == 512
    assert kwargs["extra_body"]["chat_template_kwargs"]["enable_thinking"] is False


def test_schema_is_sent_as_response_format(monkeypatch):
    class Answer(BaseModel):
        value: int

    fake = Mock()
    fake.chat.completions.create.return_value = SimpleNamespace(
        choices=[
            SimpleNamespace(
                finish_reason="stop", message=SimpleNamespace(content='{"value":1}')
            )
        ],
        usage=None,
    )
    monkeypatch.setattr(client, "get_client", lambda: fake)
    client.complete("system", "prompt", schema=Answer)
    sent = fake.chat.completions.create.call_args.kwargs["response_format"]
    assert sent["json_schema"]["schema"] == Answer.model_json_schema()
