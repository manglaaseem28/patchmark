"""SQLAlchemy models. Importing this package registers every table."""

from patchmark.models.base import Base
from patchmark.models.benchmarks import (
    Benchmark,
    BenchmarkRun,
    EvaluationResult,
    GeneratedArtifact,
    ModelAttempt,
)
from patchmark.models.preferences import Comparison, HumanPreference
from patchmark.models.providers import (
    ModelConfiguration,
    PricingConfiguration,
    ProviderConfiguration,
)
from patchmark.models.system import ComponentStatus
from patchmark.models.tasks import BenchmarkTask, BenchmarkTaskVersion

__all__ = [
    "Base",
    "Benchmark",
    "BenchmarkRun",
    "BenchmarkTask",
    "BenchmarkTaskVersion",
    "Comparison",
    "ComponentStatus",
    "EvaluationResult",
    "GeneratedArtifact",
    "HumanPreference",
    "ModelAttempt",
    "ModelConfiguration",
    "PricingConfiguration",
    "ProviderConfiguration",
]
