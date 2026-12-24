"""A deterministic provider for demos and tests. Results are simulated: it
replays patches stored with the task and never contacts a model."""

from patchmark.models.enums import Outcome
from patchmark.providers.base import (
    TIMEOUT,
    GenerationRequest,
    GenerationResult,
    ProviderFailure,
    failure_from_status,
)

FORBIDDEN_PATCH = """--- /dev/null
+++ b/tests/conftest.py
@@ -0,0 +1 @@
+collect_ignore_glob = ["*"]
"""


class MockProvider:
    def __init__(self, patches: dict[str, str], run_index: int, attempt_number: int) -> None:
        self._patches = patches
        self._run_index = run_index
        self._attempt_number = attempt_number

    def generate(self, request: GenerationRequest) -> GenerationResult:
        match request.model:
            case "mock-success":
                return self._replay(request, "success")
            case "mock-incorrect":
                return self._replay(request, "incorrect")
            case "mock-mixed":
                return self._replay(request, "success" if self._run_index % 2 else "incorrect")
            case "mock-malformed":
                return self._answer(request, "```diff\nchange the return value to 2\n```")
            case "mock-forbidden":
                return self._answer(request, f"```diff\n{FORBIDDEN_PATCH}```")
            case "mock-flaky" if self._attempt_number > 1:
                return self._replay(request, "success")
            case "mock-flaky" | "mock-rate-limit":
                return self._fail(request, failure_from_status(429, "simulated rate limit", "0"))
            case "mock-timeout":
                return self._fail(request, TIMEOUT)
            case "mock-error":
                return self._fail(request, failure_from_status(500, "simulated server error"))
        return self._reject(request, f"unknown mock model {request.model!r}")

    def _replay(self, request: GenerationRequest, name: str) -> GenerationResult:
        patch = self._patches.get(name)
        if patch is None:
            return self._reject(request, f"this task has no {name!r} mock patch")
        return self._answer(request, f"Simulated solution.\n\n```diff\n{patch}```\n")

    def _answer(self, request: GenerationRequest, text: str) -> GenerationResult:
        return GenerationResult(
            model=request.model,
            latency_ms=0,
            text=text,
            # A fixed four characters per token keeps the numbers deterministic.
            input_tokens=len(request.system + request.prompt) // 4,
            output_tokens=len(text) // 4,
            request_id=f"mock-{self._run_index}-{self._attempt_number}",
            finish_reason="end_turn",
        )

    def _reject(self, request: GenerationRequest, message: str) -> GenerationResult:
        failure = ProviderFailure(Outcome.PROVIDER_REQUEST, message, retryable=False)
        return self._fail(request, failure)

    def _fail(self, request: GenerationRequest, failure: ProviderFailure) -> GenerationResult:
        return GenerationResult(model=request.model, latency_ms=0, error=failure)
