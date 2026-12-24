"""Anthropic Messages API adapter."""

import time

import anthropic
import httpx2
from anthropic.types import Message, OutputConfigParam

from patchmark.providers.base import (
    NETWORK,
    TIMEOUT,
    GenerationRequest,
    GenerationResult,
    ProviderFailure,
    failure_from_status,
)


class AnthropicProvider:
    def __init__(self, api_key: str, http_client: httpx2.Client | None = None) -> None:
        self._client = anthropic.Anthropic(api_key=api_key, max_retries=0, http_client=http_client)

    def generate(self, request: GenerationRequest) -> GenerationResult:
        started = time.monotonic()
        try:
            message = self._send(request, deadline=started + request.timeout_seconds)
        except (TimeoutError, anthropic.APITimeoutError, httpx2.TimeoutException):
            return _failed(request, started, TIMEOUT)
        except (anthropic.APIConnectionError, httpx2.TransportError):
            return _failed(request, started, NETWORK)
        except anthropic.APIStatusError as error:
            failure = failure_from_status(
                error.status_code, error.message, error.response.headers.get("retry-after")
            )
            return _failed(request, started, failure)
        usage = message.usage
        return GenerationResult(
            model=message.model,
            latency_ms=_elapsed_ms(started),
            text="".join(block.text for block in message.content if block.type == "text"),
            input_tokens=usage.input_tokens
            + (usage.cache_creation_input_tokens or 0)
            + (usage.cache_read_input_tokens or 0),
            output_tokens=usage.output_tokens,
            request_id=message.id,
            # A refusal is a normal result here: it contains no patch. Falling back
            # to another model would credit this one with someone else's answer.
            finish_reason=message.stop_reason,
        )

    def _send(self, request: GenerationRequest, deadline: float) -> Message:
        effort = request.settings.get("effort")
        output_config: OutputConfigParam | anthropic.Omit = (
            {"effort": effort} if effort else anthropic.omit
        )
        # Streaming avoids idle-connection timeouts on long outputs. The client
        # timeout only covers gaps between events, so the total is checked here.
        with self._client.messages.stream(
            model=request.model,
            max_tokens=request.max_output_tokens,
            system=request.system,
            messages=[{"role": "user", "content": request.prompt}],
            output_config=output_config,
            timeout=request.timeout_seconds,
        ) as stream:
            for _ in stream:
                if time.monotonic() > deadline:
                    raise TimeoutError
            return stream.get_final_message()


def _elapsed_ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


def _failed(
    request: GenerationRequest, started: float, failure: ProviderFailure
) -> GenerationResult:
    return GenerationResult(model=request.model, latency_ms=_elapsed_ms(started), error=failure)
