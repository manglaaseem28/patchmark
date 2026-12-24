"""Small, dependency-free statistics. Every function returns None when the sample
is too small for the result to mean anything."""

import math
import statistics
from collections.abc import Sequence

_Z_95 = 1.959963984540054


def mean(values: Sequence[float]) -> float | None:
    return statistics.fmean(values) if values else None


def percentile(values: Sequence[float], fraction: float) -> float | None:
    """Linear interpolation between closest ranks (the NumPy default)."""
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    low, high = math.floor(position), math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def sample_stdev(values: Sequence[float]) -> float | None:
    return statistics.stdev(values) if len(values) >= 2 else None


def wilson_interval(successes: int, total: int) -> tuple[float, float] | None:
    """95% confidence interval for a proportion. Unlike the textbook formula it
    stays honest for small samples and for 0% and 100%."""
    if total == 0:
        return None
    rate = successes / total
    denominator = 1 + _Z_95**2 / total
    centre = (rate + _Z_95**2 / (2 * total)) / denominator
    margin = _Z_95 * math.sqrt(rate * (1 - rate) / total + _Z_95**2 / (4 * total**2)) / denominator
    return max(0.0, centre - margin), min(1.0, centre + margin)
