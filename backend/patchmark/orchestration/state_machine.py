"""Run lifecycle: which transitions exist and what each outcome means."""

from patchmark.models.enums import Outcome, RunStatus

_S = RunStatus

TERMINAL = frozenset({_S.COMPLETED, _S.FAILED, _S.TIMED_OUT, _S.CANCELLED})
ACTIVE = frozenset({_S.GENERATING, _S.VALIDATING_PATCH, _S.EVALUATING})

# Active states can return to `pending` for a retry or after a lost worker.
# Terminal states have no way out.
TRANSITIONS: dict[RunStatus, frozenset[RunStatus]] = {
    _S.PENDING: frozenset({_S.GENERATING, _S.CANCELLED}),
    _S.GENERATING: frozenset(
        {_S.VALIDATING_PATCH, _S.PENDING, _S.FAILED, _S.TIMED_OUT, _S.CANCELLED}
    ),
    _S.VALIDATING_PATCH: frozenset({_S.EVALUATING, _S.PENDING, _S.FAILED, _S.CANCELLED}),
    _S.EVALUATING: frozenset({_S.COMPLETED, _S.PENDING, _S.FAILED, _S.TIMED_OUT, _S.CANCELLED}),
    **{status: frozenset() for status in TERMINAL},
}

# Outcomes that say something about the model's answer (ADR 0007). These, and only
# these, form the denominator of the success rate.
MODEL_ATTRIBUTABLE = frozenset(
    {
        Outcome.PASSED,
        Outcome.TESTS_FAILED,
        Outcome.REGRESSION,
        Outcome.NO_TESTS,
        Outcome.PATCH_MISSING,
        Outcome.PATCH_MALFORMED,
        Outcome.PATCH_REJECTED,
        Outcome.PATCH_APPLY_FAILED,
        Outcome.EVALUATION_TIMEOUT,
        Outcome.RESOURCE_LIMIT,
    }
)

_STATUS_BY_OUTCOME = {
    # `completed` means the tests ran to a verdict, not that they passed.
    Outcome.PASSED: _S.COMPLETED,
    Outcome.TESTS_FAILED: _S.COMPLETED,
    Outcome.REGRESSION: _S.COMPLETED,
    Outcome.EVALUATION_TIMEOUT: _S.TIMED_OUT,
    Outcome.PROVIDER_TIMEOUT: _S.TIMED_OUT,
    Outcome.CANCELLED: _S.CANCELLED,
}


class InvalidTransitionError(Exception):
    pass


def check_transition(current: RunStatus, new: RunStatus) -> None:
    if new not in TRANSITIONS[current]:
        raise InvalidTransitionError(f"{current} -> {new}")


def status_for(outcome: Outcome) -> RunStatus:
    return _STATUS_BY_OUTCOME.get(outcome, RunStatus.FAILED)
