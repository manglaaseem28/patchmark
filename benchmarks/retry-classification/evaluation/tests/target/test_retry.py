import pytest
from payments.errors import CardDeclinedError, GatewayTimeoutError, TransientError
from payments.retry import RetryPolicy, call_with_retry


class RunawayRetry(BaseException):
    """Stops an endless loop. Not an Exception, so a retry helper cannot catch it."""


class Operation:
    def __init__(self, *results):
        self.results = list(results)
        self.calls = 0

    def __call__(self):
        self.calls += 1
        if self.calls > 50:
            raise RunawayRetry
        result = self.results[min(self.calls, len(self.results)) - 1]
        if isinstance(result, Exception):
            raise result
        return result


def run(operation, **policy):
    waits = []
    try:
        return call_with_retry(operation, RetryPolicy(**policy), waits.append), waits
    except Exception as error:
        return error, waits


def test_permanent_error_is_raised_at_once():
    operation = Operation(CardDeclinedError("no funds"))
    result, waits = run(operation)
    assert isinstance(result, CardDeclinedError)
    assert (operation.calls, waits) == (1, [])


def test_programming_errors_are_not_retried():
    operation = Operation(KeyError("bug"))
    result, waits = run(operation)
    assert isinstance(result, KeyError)
    assert (operation.calls, waits) == (1, [])


def test_gives_up_after_max_attempts_without_a_final_wait():
    operation = Operation(TransientError("down"))
    result, waits = run(operation, max_attempts=3, base_delay=1, max_delay=100)
    assert isinstance(result, TransientError)
    assert (operation.calls, waits) == (3, [1, 2])


def test_backoff_doubles_and_is_capped():
    operation = Operation(TransientError("down"))
    _, waits = run(operation, max_attempts=6, base_delay=1, max_delay=5)
    assert waits == [1, 2, 4, 5, 5]


def test_permanent_error_after_a_transient_one_stops():
    operation = Operation(TransientError("blip"), CardDeclinedError("no funds"))
    result, waits = run(operation, base_delay=1)
    assert isinstance(result, CardDeclinedError)
    assert (operation.calls, waits) == (2, [1])


def test_single_attempt_never_waits():
    operation = Operation(GatewayTimeoutError("slow"))
    result, waits = run(operation, max_attempts=1)
    assert isinstance(result, GatewayTimeoutError)
    assert (operation.calls, waits) == (1, [])


def test_the_last_error_is_raised():
    first, last = TransientError("first"), TransientError("last")
    with pytest.raises(TransientError) as raised:
        call_with_retry(Operation(first, last), RetryPolicy(max_attempts=2), lambda _: None)
    assert raised.value is last
