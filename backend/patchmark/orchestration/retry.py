import random


def backoff_seconds(
    failures: int, *, base: float, maximum: float, minimum: float | None = None
) -> float:
    """Exponential backoff with full jitter, so runs that failed together do not
    all retry together. A provider's own `retry-after` sets the minimum."""
    ceiling = min(maximum, base * 2 ** max(0, failures - 1))
    delay = random.uniform(0, ceiling)  # noqa: S311 - not a security decision
    return min(maximum, delay + (minimum or 0))
