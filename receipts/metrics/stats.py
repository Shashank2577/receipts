"""Small statistics helpers, kept explicit so the arithmetic is auditable."""

from __future__ import annotations

from collections.abc import Sequence


def percentile(values: Sequence[float], fraction: float) -> float | None:
    """Linear-interpolated percentile, matching the usual convention.

    Written out rather than pulled from a library so a reviewer recomputing a
    published p90 by hand gets the same answer.
    """
    if not values:
        return None
    if not 0.0 <= fraction <= 1.0:
        raise ValueError(f"fraction must be between 0 and 1, got {fraction}")
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    position = fraction * (len(ordered) - 1)
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return float(ordered[lower] * (1 - weight) + ordered[upper] * weight)


def median(values: Sequence[float]) -> float | None:
    return percentile(values, 0.5)


def safe_pct(numerator: float, denominator: float, digits: int = 1) -> float | None:
    """Percentage, or None when there is no denominator to divide by.

    Returning None rather than 0.0 matters: "0% of pull requests were reviewed"
    and "no pull requests existed to review" are different findings, and only one
    of them is a problem.
    """
    if not denominator:
        return None
    return round(100.0 * numerator / denominator, digits)


def safe_ratio(numerator: float, denominator: float, digits: int = 2) -> float | None:
    if not denominator:
        return None
    return round(numerator / denominator, digits)


def mean(values: Sequence[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def stdev(values: Sequence[float]) -> float | None:
    """Population standard deviation. None for fewer than two values."""
    if len(values) < 2:
        return None
    average = sum(values) / len(values)
    variance = sum((v - average) ** 2 for v in values) / len(values)
    return variance ** 0.5


def gini(values: Sequence[float]) -> float | None:
    """Inequality of a distribution, from 0 (even) to 1 (all in one place).

    Used for reviewer load and contribution concentration, where the shape of
    the distribution is the finding rather than its total.
    """
    positive = sorted(v for v in values if v > 0)
    if len(positive) < 2:
        return None
    total = sum(positive)
    if total == 0:
        return None
    cumulative = 0.0
    for index, value in enumerate(positive, start=1):
        cumulative += index * value
    n = len(positive)
    return round((2 * cumulative) / (n * total) - (n + 1) / n, 3)


def smallest_prefix_over(values: Sequence[float], share: float = 0.5) -> int:
    """How many of the largest values are needed to exceed `share` of the total.

    This is the bus-factor calculation: sort contributions descending and count
    how few people it takes to account for half the code.
    """
    ordered = sorted((v for v in values if v > 0), reverse=True)
    total = sum(ordered)
    if total <= 0:
        return 0
    running = 0.0
    for index, value in enumerate(ordered, start=1):
        running += value
        if running > share * total:
            return index
    return len(ordered)
