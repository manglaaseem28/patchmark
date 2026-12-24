"""Adapters against a fake HTTP transport: no network, no credentials."""

import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from patchmark.core.errors import InvalidRequestError
from patchmark.models.enums import Outcome
from patchmark.orchestration.retry import backoff_seconds
from patchmark.providers.anthropic import AnthropicProvider
from patchmark.providers.base import GenerationRequest, GenerationResult
from patchmark.providers.openai import OpenAIProvider
from patchmark.services.model_configs import check_parameters

Handler = Callable[[httpx2.Request], httpx2.Response]
PROVIDERS = {"anthropic": AnthropicProvider, "openai": OpenAIProvider}


def generate(provider: str, handler: Handler, **overrides: Any) -> GenerationResult:
    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    options: dict[str, Any] = {
        "model": "some-model",
        "system": "be good",
        "prompt": "fix it",
        "max_output_tokens": 100,
        "timeout_seconds": 5,
    }
    request = GenerationRequest(**{**options, **overrides})
    return PROVIDERS[provider]("sk-secret", http_client=client).generate(request)


def anthropic_stream(stop_reason: str = "end_turn") -> bytes:
    message = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "some-model-1",
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 1, "cache_read_input_tokens": 5},
    }
    events: list[dict[str, Any]] = [
        {"type": "message_start", "message": message},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        *(
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": part},
            }
            for part in ("hel", "lo")
        ),
        {"type": "content_block_stop", "index": 0},
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop_reason, "stop_sequence": None},
            "usage": {"output_tokens": 7},
        },
        {"type": "message_stop"},
    ]
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()


def test_anthropic_success() -> None:
    sent: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.update(json.loads(request.content))
        headers = {"content-type": "text/event-stream"}
        return httpx2.Response(200, headers=headers, content=anthropic_stream())

    result = generate("anthropic", handler, settings={"effort": "high"})
    assert result.error is None
    assert (result.text, result.model, result.finish_reason) == (
        "hello",
        "some-model-1",
        "end_turn",
    )
    assert (result.input_tokens, result.output_tokens, result.total_tokens) == (15, 7, 22)
    assert sent["output_config"] == {"effort": "high"}
    assert sent["system"] == "be good"
    assert "temperature" not in sent


def openai_response(**overrides: Any) -> dict[str, Any]:
    content = [{"type": "output_text", "text": "hello", "annotations": []}]
    return {
        "id": "resp_1",
        "object": "response",
        "created_at": 1,
        "model": "some-model-1",
        "status": "completed",
        "output": [
            {
                "id": "m",
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": content,
            }
        ],
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "usage": {
            "input_tokens": 15,
            "output_tokens": 7,
            "total_tokens": 22,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0},
        },
        **overrides,
    }


def test_openai_success() -> None:
    sent: dict[str, Any] = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.update(json.loads(request.content))
        return httpx2.Response(200, json=openai_response())

    result = generate("openai", handler, temperature=0.5)
    assert (result.text, result.total_tokens, result.finish_reason) == ("hello", 22, "completed")
    assert (sent["temperature"], sent["store"], sent["instructions"]) == (0.5, False, "be good")
    assert "reasoning" not in sent


def test_openai_failed_response_keeps_usage() -> None:
    body = openai_response(
        status="failed", output=[], error={"code": "server_error", "message": "oops"}
    )
    result = generate("openai", lambda _: httpx2.Response(200, json=body))
    assert result.error
    assert result.error.category is Outcome.PROVIDER_SERVER
    assert result.total_tokens == 22


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize(
    ("status", "category", "retryable"),
    [
        (400, Outcome.PROVIDER_REQUEST, False),
        (401, Outcome.PROVIDER_AUTH, False),
        (403, Outcome.PROVIDER_AUTH, False),
        (404, Outcome.PROVIDER_REQUEST, False),
        (429, Outcome.PROVIDER_RATE_LIMIT, True),
        (500, Outcome.PROVIDER_SERVER, True),
        (529, Outcome.PROVIDER_SERVER, True),
    ],
)
def test_http_errors(provider: str, status: int, category: Outcome, retryable: bool) -> None:
    calls = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls.append(request)
        body = {"type": "error", "error": {"type": "x", "message": "bad sk-secret"}}
        return httpx2.Response(status, headers={"retry-after": "7"}, json=body)

    error = generate(provider, handler).error
    assert error
    assert (error.category, error.retryable) == (category, retryable)
    assert len(calls) == 1  # The SDK must not retry behind the orchestrator's back.
    if status == 429:
        assert error.retry_after_seconds == 7
    if category is Outcome.PROVIDER_AUTH:
        assert "sk-secret" not in error.message


@pytest.mark.parametrize("provider", PROVIDERS)
def test_network_errors(provider: str) -> None:
    def refuse(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused")

    def stall(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("slow")

    refused, stalled = generate(provider, refuse).error, generate(provider, stall).error
    assert refused
    assert stalled
    assert refused.category is Outcome.PROVIDER_NETWORK
    assert stalled.category is Outcome.PROVIDER_TIMEOUT
    assert stalled.possibly_billed


def test_openai_exhausted_quota_is_not_retried() -> None:
    body = {"error": {"message": "quota", "code": "insufficient_quota", "type": "x"}}
    error = generate("openai", lambda _: httpx2.Response(429, json=body)).error
    assert error
    assert not error.retryable


def test_unsupported_parameters_are_rejected_early() -> None:
    assert check_parameters("anthropic", "m", None, {"effort": "low"}) == {"effort": "low"}
    with pytest.raises(InvalidRequestError, match="temperature"):
        check_parameters("anthropic", "m", 0.5, {})
    with pytest.raises(InvalidRequestError, match="effort"):
        check_parameters("anthropic", "m", None, {"effort": "extreme"})
    with pytest.raises(InvalidRequestError, match="no model"):
        check_parameters("mock", "gpt", None, {})


def test_backoff_is_bounded_and_respects_retry_after() -> None:
    delays = [backoff_seconds(n, base=2, maximum=10) for n in range(1, 50)]
    assert all(0 <= delay <= 10 for delay in delays)
    assert 5 <= backoff_seconds(1, base=2, maximum=60, minimum=5) <= 7
    assert backoff_seconds(1, base=2, maximum=10, minimum=999) == 10
