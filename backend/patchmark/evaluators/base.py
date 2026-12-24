"""Run evaluation: turns raw sandbox results into a structured report.

To add an evaluator, write a function taking an EvaluationContext and returning a
pydantic model, and register it with `@evaluator("name")`. Its output appears
under that name in the stored report and in the API.
"""

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel

from patchmark.patches.diff import Patch
from patchmark.sandbox.base import SandboxResult, SuiteResult


@dataclass(frozen=True)
class EvaluationContext:
    has_regression_suite: bool
    patch: Patch | None = None
    patch_error: str | None = None
    sandbox: SandboxResult | None = None
    generation_latency_ms: int | None = None
    total_duration_ms: int | None = None

    def suite(self, name: str) -> SuiteResult | None:
        suites = self.sandbox.suites if self.sandbox else []
        return next((suite for suite in suites if suite.name == name), None)


Evaluator = Callable[[EvaluationContext], BaseModel]
_REGISTRY: dict[str, Evaluator] = {}


def evaluator[T: BaseModel](
    name: str,
) -> Callable[[Callable[[EvaluationContext], T]], Callable[[EvaluationContext], T]]:
    def register(function: Callable[[EvaluationContext], T]) -> Callable[[EvaluationContext], T]:
        if name in _REGISTRY:
            raise ValueError(f"evaluator {name!r} is already registered")
        _REGISTRY[name] = function
        return function

    return register


def evaluate(context: EvaluationContext) -> dict[str, object]:
    return {name: run(context).model_dump(mode="json") for name, run in _REGISTRY.items()}
