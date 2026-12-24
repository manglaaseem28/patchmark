"""The provider interface. See docs/provider-adapters.md for how to add one."""

from dataclasses import dataclass, field
from typing import Any, Protocol

from patchmark.models.enums import Outcome


@dataclass(frozen=True)
class GenerationRequest:
    model: str
    system: str
    prompt: str
    max_output_tokens: int
    timeout_seconds: float
    temperature: float | None = None
    settings: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ProviderFailure:
    category: Outcome
    message: str
    retryable: bool
    # The provider may have processed, and billed, the request.
    possibly_billed: bool = False
    retry_after_seconds: float | None = None


@dataclass(frozen=True)
class GenerationResult:
    """A normalised response. Exactly one of `text` and `error` is meaningful.
    Token counts are None when the provider did not report them."""

    model: str
    latency_ms: int
    text: str = ""
    input_tokens: int | None = None
    output_tokens: int | None = None
    request_id: str | None = None
    finish_reason: str | None = None
    error: ProviderFailure | None = None

    @property
    def total_tokens(self) -> int | None:
        if self.input_tokens is None or self.output_tokens is None:
            return None
        return self.input_tokens + self.output_tokens


class ModelProvider(Protocol):
    def generate(self, request: GenerationRequest) -> GenerationResult:
        """Send one request. Must not retry: the orchestrator records every
        attempt. Expected failures are returned in `error`, not raised."""
        ...


def failure_from_status(
    status: int, message: str, retry_after: str | None = None
) -> ProviderFailure:
    """Classify an HTTP error the same way for every provider."""
    if status in (401, 402, 403):
        # Provider messages can echo part of the key, so they are not kept.
        reason = "billing problem" if status == 402 else "credential rejected"
        return ProviderFailure(Outcome.PROVIDER_AUTH, f"{reason} (HTTP {status})", retryable=False)
    message = f"HTTP {status}: {message}"[:500]
    if status == 429:
        return ProviderFailure(
            Outcome.PROVIDER_RATE_LIMIT,
            message,
            retryable=True,
            retry_after_seconds=_parse_seconds(retry_after),
        )
    if status in (408, 504):
        return ProviderFailure(
            Outcome.PROVIDER_TIMEOUT, message, retryable=True, possibly_billed=True
        )
    # Errors inside a stream arrive after a 200, so anything else below 400 is
    # also the server failing mid-response.
    if status >= 500 or status < 400:
        return ProviderFailure(
            Outcome.PROVIDER_SERVER, message, retryable=True, possibly_billed=status < 400
        )
    return ProviderFailure(Outcome.PROVIDER_REQUEST, message, retryable=False)


def _parse_seconds(value: str | None) -> float | None:
    try:
        return max(0.0, float(value)) if value else None
    except ValueError:
        return None  # An HTTP date; the normal backoff applies.


TIMEOUT = ProviderFailure(
    Outcome.PROVIDER_TIMEOUT, "no complete response in time", retryable=True, possibly_billed=True
)
NETWORK = ProviderFailure(
    Outcome.PROVIDER_NETWORK, "connection failed", retryable=True, possibly_billed=True
)
