"""Enumerations shared by the database, the API and the orchestrator."""

from enum import StrEnum


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class Category(StrEnum):
    BUG_FIXING = "bug_fixing"
    FEATURE = "feature_implementation"
    REFACTORING = "refactoring"
    PERFORMANCE = "performance_optimization"
    ERROR_HANDLING = "error_handling"
    CONCURRENCY = "concurrency"
    API = "api_development"
    DATABASE = "database_operations"
    TESTING = "testing"
    SECURITY = "security_improvement"


class BenchmarkStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    CANCELLING = "cancelling"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class RunStatus(StrEnum):
    PENDING = "pending"
    GENERATING = "generating"
    VALIDATING_PATCH = "validating_patch"
    EVALUATING = "evaluating"
    COMPLETED = "completed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"


class Outcome(StrEnum):
    """Why a run ended. Exactly one per terminal run."""

    PASSED = "passed"
    TESTS_FAILED = "tests_failed"
    REGRESSION = "regression_detected"
    NO_TESTS = "no_tests_collected"
    PATCH_MISSING = "patch_missing"
    PATCH_MALFORMED = "patch_malformed"
    PATCH_REJECTED = "patch_rejected"
    PATCH_APPLY_FAILED = "patch_apply_failed"
    EVALUATION_TIMEOUT = "evaluation_timeout"
    RESOURCE_LIMIT = "resource_limit_exceeded"

    PROVIDER_NETWORK = "provider_network"
    PROVIDER_RATE_LIMIT = "provider_rate_limit"
    PROVIDER_TIMEOUT = "provider_timeout"
    PROVIDER_SERVER = "provider_server_error"
    PROVIDER_AUTH = "provider_auth"
    PROVIDER_REQUEST = "provider_invalid_request"
    SANDBOX_INFRASTRUCTURE = "sandbox_infrastructure"
    BUDGET_EXCEEDED = "budget_exceeded"
    WORKER_LOST = "worker_lost"
    INTERNAL_ERROR = "internal_error"
    CANCELLED = "cancelled"


class AttemptStatus(StrEnum):
    STARTED = "started"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    # The worker disappeared before recording a result. The provider may have
    # processed, and billed, the request.
    ABANDONED = "abandoned"


class ArtifactKind(StrEnum):
    RESPONSE = "response"
    PATCH = "patch"
    SANDBOX_LOG = "sandbox_log"


class PreferenceChoice(StrEnum):
    LEFT = "left"
    RIGHT = "right"
    TIE = "tie"
    NEITHER = "neither"


class PreferenceReason(StrEnum):
    CORRECTNESS = "correctness"
    READABILITY = "readability"
    MAINTAINABILITY = "maintainability"
    ARCHITECTURAL_FIT = "architectural_fit"
    SIMPLICITY = "simplicity"
    ERROR_HANDLING = "error_handling"
    PERFORMANCE = "performance"
    COMPLETENESS = "completeness"
