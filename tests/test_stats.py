"""
Tests for the statistics helpers.

Written out by hand rather than pulled from a library so that a reviewer
recomputing a published p90 by hand gets the same answer. These tests are the
proof that they do.
"""

from __future__ import annotations

import pytest

from receipts.metrics.stats import (
    gini,
    mean,
    median,
    percentile,
    safe_pct,
    safe_ratio,
    smallest_prefix_over,
    stdev,
)


@pytest.mark.parametrize(
    "values,fraction,expected",
    [
        ([1, 2, 3, 4, 5], 0.5, 3.0),
        ([1, 2, 3, 4], 0.5, 2.5),
        ([10], 0.9, 10.0),
        ([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 0.9, 9.1),
        ([1, 2, 3, 4, 5], 0.0, 1.0),
        ([1, 2, 3, 4, 5], 1.0, 5.0),
    ],
)
def test_percentile_interpolates(values, fraction, expected):
    assert percentile(values, fraction) == pytest.approx(expected)


def test_percentile_is_order_independent():
    assert percentile([5, 1, 3, 2, 4], 0.5) == 3.0


def test_percentile_of_nothing_is_none():
    assert percentile([], 0.5) is None
    assert median([]) is None


def test_percentile_rejects_a_fraction_outside_zero_to_one():
    with pytest.raises(ValueError):
        percentile([1, 2, 3], 1.5)


def test_safe_pct_distinguishes_zero_from_no_denominator():
    """The distinction that stops 'nothing to review' reading as '0% reviewed'."""
    assert safe_pct(0, 10) == 0.0
    assert safe_pct(10, 0) is None
    assert safe_pct(1, 3) == 33.3
    assert safe_pct(1, 3, digits=2) == 33.33


def test_safe_ratio():
    assert safe_ratio(10, 4) == 2.5
    assert safe_ratio(1, 0) is None


def test_mean_and_stdev():
    assert mean([2, 4, 6]) == 4.0
    assert mean([]) is None
    assert stdev([2, 4, 6]) == pytest.approx(1.632993, abs=1e-5)
    assert stdev([5]) is None, "a single observation has no spread"


def test_gini_measures_concentration():
    assert gini([10, 10, 10, 10]) == pytest.approx(0.0, abs=0.01)
    uneven = gini([100, 1, 1, 1])
    assert uneven is not None and uneven > 0.6
    assert gini([5]) is None
    assert gini([]) is None


@pytest.mark.parametrize(
    "values,expected",
    [
        ([100], 1),                     # one person holds everything
        ([50, 50], 2),                  # neither alone exceeds half
        ([60, 20, 20], 1),              # one person is over half
        ([30, 30, 20, 20], 2),
        ([1, 1, 1, 1, 1, 1], 4),        # evenly spread: need four of six to pass half
        ([], 0),
        ([0, 0], 0),
    ],
)
def test_smallest_prefix_over_is_the_bus_factor(values, expected):
    assert smallest_prefix_over(values, 0.5) == expected


def test_smallest_prefix_ignores_zero_contributors():
    assert smallest_prefix_over([100, 0, 0, 0], 0.5) == 1
