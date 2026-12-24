"""OpenAI Responses API adapter."""

import dataclasses
import time

import httpx2
import openai
from openai.types.responses import Response
from openai.types.shared_params import Reasoning

from patchmark.models.enums import Outcome
from patchmark.providers.base import (
    NETWORK,
    TIMEOUT,
    GenerationRequest,
    GenerationResult,
    ProviderFailure,
    failure_from_status,
)


class OpenAIProvider:
    def __init__(self, api_key: str, http_client: httpx2.Client | None = None) -> None:
        self._client = openai.OpenAI(api_key=api_key, max_retries=0, http_client=http_client)

    def generate(self, request: GenerationRequest) -> GenerationResult:
        started = time.monotonic()
        failure: ProviderFailure | None = None
        try:
            response = self._send(request)
        except openai.APITimeoutError:
            failure = TIMEOUT
        except openai.APIConnectionError:
            failure = NETWORK
        except openai.APIStatusError as error:
            failure = _classify(error)
        latency_ms = round((time.monotonic() - started) * 1000)
        if failure:
            return GenerationResult(model=request.model, latency_ms=latency_ms, error=failure)

        usage = response.usage
        result = GenerationResult(
            model=response.model,
            latency_ms=latency_ms,
            text=response.output_text,
            input_tokens=usage.input_tokens if usage else None,
            output_tokens=usage.output_tokens if usage else None,
            request_id=response.id,
            finish_reason=_finish_reason(response),
        )
        if response.status == "failed":
            reason = response.error.message if response.error else "response failed"
            # Usage, if reported, stays on the result: failed responses can be billed.
            return dataclasses.replace(result, error=failure_from_status(500, reason))
        return result

    def _send(self, request: GenerationRequest) -> Response:
        effort = request.settings.get("reasoning_effort")
        reasoning: Reasoning | openai.Omit = {"effort": effort} if effort else openai.omit
        return self._client.responses.create(
            model=request.model,
            instructions=request.system,
            input=request.prompt,
            max_output_tokens=request.max_output_tokens,
            temperature=openai.omit if request.temperature is None else request.temperature,
            reasoning=reasoning,
            store=False,
            timeout=request.timeout_seconds,
        )


def _classify(error: openai.APIStatusError) -> ProviderFailure:
    if error.code == "insufficient_quota":  # Sent as a 429, but waiting won't help.
        return ProviderFailure(Outcome.PROVIDER_AUTH, "quota exhausted", retryable=False)
    return failure_from_status(
        error.status_code, error.message, error.response.headers.get("retry-after")
    )


def _finish_reason(response: Response) -> str | None:
    if response.incomplete_details and response.incomplete_details.reason:
        return response.incomplete_details.reason
    return response.status
