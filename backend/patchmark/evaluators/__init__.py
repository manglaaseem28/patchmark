"""Importing this package registers the built-in evaluators."""

from patchmark.evaluators import builtin as _builtin  # noqa: F401
from patchmark.evaluators.base import EvaluationContext, evaluate
from patchmark.evaluators.builtin import determine_outcome

__all__ = ["EvaluationContext", "determine_outcome", "evaluate"]
