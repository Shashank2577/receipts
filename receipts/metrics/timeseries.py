"""
Monthly trend series, each point carrying the numbers it was computed from.

Charts are where evidence is most often lost. A line at 24% tells a reader
nothing about whether it rests on three commits or three thousand, and a chart
that silently omits empty months compresses the timeline and invents a trend.

So every point here carries its own numerator, denominator and sample size, the
dashboard shows them on hover, and months with no activity are emitted with a
null value rather than skipped.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from ..model import Dataset, iter_months
from .rework import ReworkResult
from .stats import median, safe_pct


@dataclass(frozen=True, slots=True)
class Point:
    month: str
    value: float | None
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"month": self.month, "value": self.value, "detail": dict(self.detail)}


@dataclass(frozen=True, slots=True)
class Series:
    id: str
    label: str
    unit: str
    points: tuple[Point, ...]
    metric_id: str | None = None
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "unit": self.unit,
            "metric_id": self.metric_id,
            "note": self.note,
            "points": [p.to_dict() for p in self.points],
        }


def build_series(dataset: Dataset, rework: ReworkResult) -> list[Series]:
    """Every trend the dashboard plots, for one scope."""
    commits = list(dataset.non_merge_commits)
    first, last = dataset.date_range()
    if first is None or last is None:
        return []
    months = list(iter_months(first, last))

    per_month: dict[str, list] = defaultdict(list)
    for commit in commits:
        per_month[commit.month].append(commit)

    prs_by_month: dict[str, list] = defaultdict(list)
    for pr in dataset.pull_requests:
        if pr.merged_at is not None:
            prs_by_month[pr.merged_at.strftime("%Y-%m")].append(pr)

    series: list[Series] = []

    series.append(
        Series(
            id="commits",
            label="Commits per month",
            unit="commits",
            metric_id="velocity.commits_total",
            points=tuple(
                Point(
                    month,
                    float(len(per_month.get(month, []))),
                    {
                        "commits": len(per_month.get(month, [])),
                        "contributors": len({c.author_key for c in per_month.get(month, [])}),
                    },
                )
                for month in months
            ),
        )
    )

    series.append(
        Series(
            id="lines",
            label="Lines added and removed per month",
            unit="lines",
            metric_id="velocity.lines_added",
            points=tuple(
                Point(
                    month,
                    float(sum(c.added for c in per_month.get(month, []))),
                    {
                        "added": sum(c.added for c in per_month.get(month, [])),
                        "removed": sum(c.removed for c in per_month.get(month, [])),
                        "commits": len(per_month.get(month, [])),
                    },
                )
                for month in months
            ),
        )
    )

    series.append(
        Series(
            id="ai_share",
            label="Commits with an AI trace (floor)",
            unit="percent",
            metric_id="ai.detected_commit_share",
            note="A floor: only tools that left a trace are counted.",
            points=tuple(
                Point(
                    month,
                    safe_pct(
                        sum(1 for c in per_month.get(month, []) if c.ai_traced),
                        len(per_month.get(month, [])),
                    ),
                    {
                        "traced": sum(1 for c in per_month.get(month, []) if c.ai_traced),
                        "commits": len(per_month.get(month, [])),
                        "tools": sorted(
                            {t for c in per_month.get(month, []) for t in c.ai_tools}
                        ),
                    },
                )
                for month in months
            ),
        )
    )

    series.append(
        Series(
            id="test_ratio",
            label="Share of new lines that are tests",
            unit="percent",
            metric_id="quality.test_line_ratio",
            points=tuple(
                Point(
                    month,
                    safe_pct(
                        sum(c.test_added for c in per_month.get(month, [])),
                        sum(c.added for c in per_month.get(month, [])),
                    ),
                    {
                        "test_lines": sum(c.test_added for c in per_month.get(month, [])),
                        "total_lines": sum(c.added for c in per_month.get(month, [])),
                    },
                )
                for month in months
            ),
        )
    )

    series.append(
        Series(
            id="rework",
            label="Rework rate",
            unit="percent",
            metric_id="quality.rework_rate",
            note=(
                f"Lines added in each month that were rewritten within {rework.window_days} days."
            ),
            points=tuple(
                Point(
                    month,
                    rework.by_month[month].rate if month in rework.by_month else None,
                    {
                        "reworked_lines": rework.by_month[month].reworked if month in rework.by_month else 0,
                        "added_lines": rework.by_month[month].added if month in rework.by_month else 0,
                    },
                )
                for month in months
            ),
        )
    )

    series.append(
        Series(
            id="lead_time",
            label="Median lead time to merge",
            unit="hours",
            metric_id="delivery.lead_time_p50",
            points=tuple(
                Point(
                    month,
                    _median_lead(prs_by_month.get(month, [])),
                    {
                        "merged": len(prs_by_month.get(month, [])),
                        "reviewed": sum(1 for pr in prs_by_month.get(month, []) if pr.has_review),
                    },
                )
                for month in months
            ),
        )
    )

    series.append(
        Series(
            id="review_coverage",
            label="Share of merges with a review",
            unit="percent",
            metric_id="process.review_coverage",
            points=tuple(
                Point(
                    month,
                    safe_pct(
                        sum(1 for pr in prs_by_month.get(month, []) if pr.has_review),
                        len(prs_by_month.get(month, [])),
                    ),
                    {
                        "reviewed": sum(1 for pr in prs_by_month.get(month, []) if pr.has_review),
                        "merged": len(prs_by_month.get(month, [])),
                    },
                )
                for month in months
            ),
        )
    )

    series.append(
        Series(
            id="contributors",
            label="Active contributors per month",
            unit="people",
            metric_id="people.active_contributors",
            points=tuple(
                Point(
                    month,
                    float(len({c.author_key for c in per_month.get(month, [])})),
                    {
                        "contributors": len({c.author_key for c in per_month.get(month, [])}),
                        "names": sorted(
                            {dataset.person_name(c.author_key) for c in per_month.get(month, [])}
                        )[:20],
                    },
                )
                for month in months
            ),
        )
    )

    series.append(
        Series(
            id="after_hours",
            label="Share of commits outside working hours",
            unit="percent",
            metric_id="temporal.after_hours_share",
            points=tuple(
                Point(
                    month,
                    safe_pct(
                        sum(1 for c in per_month.get(month, []) if c.local_hour < 8 or c.local_hour >= 19),
                        len(per_month.get(month, [])),
                    ),
                    {
                        "after_hours": sum(
                            1 for c in per_month.get(month, []) if c.local_hour < 8 or c.local_hour >= 19
                        ),
                        "weekend": sum(1 for c in per_month.get(month, []) if c.local_weekday >= 5),
                        "commits": len(per_month.get(month, [])),
                    },
                )
                for month in months
            ),
        )
    )

    return series


def _median_lead(prs) -> float | None:
    hours = [h for pr in prs if (h := pr.hours_to_merge()) is not None]
    value = median(hours) if hours else None
    return round(value, 1) if value is not None else None


def hour_weekday_heatmap(dataset: Dataset) -> dict[str, Any]:
    """When work happens, as a 7x24 grid with the counts kept.

    Included because a working-pattern shift is far more legible as a grid than
    as a percentage, and because the grid carries its own evidence: each cell is
    a commit count a reader can check.
    """
    grid = [[0] * 24 for _ in range(7)]
    for commit in dataset.non_merge_commits:
        grid[commit.local_weekday][commit.local_hour] += 1
    total = sum(sum(row) for row in grid)
    return {
        "grid": grid,
        "total": total,
        "weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        "note": (
            "Local time as recorded by each author's own machine. Commit time is when work was "
            "saved, not necessarily when it was done."
        ),
    }
