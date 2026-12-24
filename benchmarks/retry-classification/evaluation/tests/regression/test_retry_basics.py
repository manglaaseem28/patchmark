from payments.errors import GatewayTimeoutError, TransientError
from payments.retry import RetryPolicy, call_with_retry


def test_success_needs_no_wait():
    waits = []
    assert call_with_retry(lambda: "paid", sleep=waits.append) == "paid"
    assert waits == []


def test_recovers_from_transient_errors():
    results = [TransientError("a"), GatewayTimeoutError("b"), "paid"]

    def operation():
        result = results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    waits = []
    assert call_with_retry(operation, RetryPolicy(), waits.append) == "paid"
    assert len(waits) == 2


def test_none_is_a_valid_result():
    assert call_with_retry(lambda: None, sleep=lambda _: None) is None
