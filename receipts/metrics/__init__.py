"""
The metrics engine.

`compute_all` is the single entry point. It takes any `Dataset` — the whole org,
one project, one repository, one person, one quarter — and returns a validated
`MetricSet`. Because scopes are produced by filtering the raw record set rather
than by aggregating other scopes' results, the same code produces every level of
the hierarchy and a drilled-down number is arithmetically the same calculation as
the headline it sits under.

The rework model runs once per scope and is shared between the quality and AI
families, since both need it and it is the most expensive computation here.
"""

from __future__ import annotations

from ..config import Config
from ..evidence import MetricSet, Scope
from ..model import Dataset
from . import ai, ci, delivery, people, process, quality, temporal, velocity
from .builder import MetricContext
from .rework import ReworkResult, compute_rework
from .timeseries import Series, build_series, hour_weekday_heatmap

__all__ = [
    "MetricContext",
    "ReworkResult",
    "Series",
    "build_series",
    "compute_all",
    "compute_rework",
    "hour_weekday_heatmap",
]


def compute_all(dataset: Dataset, scope: Scope, config: Config) -> tuple[MetricSet, ReworkResult]:
    """Compute every metric for one scope, returning the shared rework model too."""
    ctx = MetricContext.create(dataset, scope, config)
    rework = compute_rework(
        dataset.non_merge_commits, window_days=config.thresholds.rework_window_days
    )

    metrics = MetricSet()
    metrics.extend(delivery.compute(ctx))
    metrics.extend(velocity.compute(ctx))
    metrics.extend(quality.compute(ctx, rework))
    metrics.extend(ai.compute(ctx, rework))
    metrics.extend(people.compute(ctx))
    metrics.extend(process.compute(ctx))
    metrics.extend(temporal.compute(ctx))
    metrics.extend(ci.compute(ctx))
    return metrics, rework
