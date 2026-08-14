"""
Working-pattern metrics.

These answer the question the velocity family cannot: if output rose, did the work
get easier, or did people start working evenings and weekends? Those two
explanations look identical on a commit chart and have opposite implications.

Exemplars here deliberately name *periods*, not people. Per-person after-hours
data is a wellbeing signal that turns into a surveillance signal the moment it is
used to compare colleagues, so the evidence points at weeks and months.
"""

from __future__ import annotations

from collections import Counter

from ..evidence import Metric, Sample
from .builder import MetricContext, commit_sample
from .stats import mean, safe_pct, safe_ratio, stdev


def compute(ctx: MetricContext) -> list[Metric]:
    commits = list(ctx.dataset.non_merge_commits)
    return [
        _after_hours(ctx, commits),
        _weekend(ctx, commits),
        _peak_hour(ctx, commits),
        _burstiness(ctx, commits),
    ]


def _after_hours(ctx: MetricContext, commits) -> Metric:
    start = ctx.config.thresholds.work_day_start_hour
    end = ctx.config.thresholds.work_day_end_hour
    after = [c for c in commits if c.local_hour < start or c.local_hour >= end]
    value = safe_pct(len(after), len(commits))

    by_month: Counter[str] = Counter()
    totals: Counter[str] = Counter()
    for commit in commits:
        totals[commit.month] += 1
        if commit.local_hour < start or commit.local_hour >= end:
            by_month[commit.month] += 1

    worst = sorted(
        (
            (month, safe_pct(count, totals[month]) or 0.0, count, totals[month])
            for month, count in by_month.items()
            if totals[month] >= 20
        ),
        key=lambda entry: entry[1],
        reverse=True,
    )

    return ctx.build(
        "temporal.after_hours_share",
        value,
        inputs={"after_hours": len(after), "n": len(commits), "start": start, "end": end},
        sample=commit_sample(ctx.dataset, len(commits)),
        sources=tuple(
            ctx.dataset_source(
                f"{month}: {count} of {total} commits outside {start}:00-{end}:00 local time",
                month=month,
                after_hours=count,
                total=total,
                share_pct=safe_pct(count, total),
            )
            for month, _, count, total in worst[:12]
        )
        or (ctx.dataset_source("no commits in this scope"),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    share,
                    ctx.dataset_source(
                        f"{month}: {share:.0f}% of commits outside working hours",
                        month=month,
                        after_hours=count,
                        total=total,
                    ),
                    f"{month}: {share:.0f}% of {total} commits landed outside "
                    f"{start}:00-{end}:00 local time",
                    "The most out-of-hours month in scope. Cross-check it against the release "
                    "calendar: if it lines up with a deadline, the schedule was the cause, not the "
                    "team's habits.",
                )
                for month, share, count, total in worst[:5]
            ],
            weight_unit="% of commits after hours",
        ),
    )


def _weekend(ctx: MetricContext, commits) -> Metric:
    weekend = [c for c in commits if c.local_weekday >= 5]
    value = safe_pct(len(weekend), len(commits))

    by_month: Counter[str] = Counter()
    totals: Counter[str] = Counter()
    for commit in commits:
        totals[commit.month] += 1
        if commit.local_weekday >= 5:
            by_month[commit.month] += 1

    worst = sorted(
        (
            (month, safe_pct(count, totals[month]) or 0.0, count, totals[month])
            for month, count in by_month.items()
            if totals[month] >= 20
        ),
        key=lambda entry: entry[1],
        reverse=True,
    )

    return ctx.build(
        "temporal.weekend_share",
        value,
        inputs={"weekend": len(weekend), "n": len(commits)},
        sample=commit_sample(ctx.dataset, len(commits)),
        sources=tuple(
            ctx.dataset_source(
                f"{month}: {count} of {total} commits at the weekend",
                month=month,
                weekend=count,
                total=total,
            )
            for month, _, count, total in worst[:12]
        )
        or (ctx.dataset_source("no commits in this scope"),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    share,
                    ctx.dataset_source(
                        f"{month}: {share:.0f}% weekend commits", month=month, weekend=count
                    ),
                    f"{month}: {share:.0f}% of {total} commits happened on a Saturday or Sunday",
                    "Weekend work rarely happens by preference. A month like this usually means the "
                    "plan for that period depended on it.",
                )
                for month, share, count, total in worst[:5]
            ],
            weight_unit="% weekend commits",
        ),
    )


def _peak_hour(ctx: MetricContext, commits) -> Metric:
    hours = Counter(c.local_hour for c in commits)
    if not hours:
        return ctx.build(
            "temporal.peak_hour",
            None,
            inputs={"n": 0},
            sample=commit_sample(ctx.dataset, 0),
            sources=(ctx.dataset_source("no commits in this scope"),),
        )
    hour, count = hours.most_common(1)[0]
    label = f"{hour:02d}:00–{(hour + 1) % 24:02d}:00 local"
    return ctx.build(
        "temporal.peak_hour",
        label,
        inputs={"n": len(commits), "hour": hour, "commits_in_hour": count},
        sample=commit_sample(ctx.dataset, len(commits)),
        sources=tuple(
            ctx.dataset_source(f"{h:02d}:00 local — {c:,} commits", hour=h, commits=c)
            for h, c in sorted(hours.items())
        ),
        display=label,
    )


def _burstiness(ctx: MetricContext, commits) -> Metric:
    ordered = sorted(commits, key=lambda c: c.authored_at)
    gaps = [
        (ordered[i].authored_at - ordered[i - 1].authored_at).total_seconds() / 3600.0
        for i in range(1, len(ordered))
    ]
    gaps = [g for g in gaps if g >= 0]
    average = mean(gaps)
    deviation = stdev(gaps)
    value = safe_ratio(deviation, average) if average and deviation is not None else None
    return ctx.build(
        "temporal.burstiness",
        value,
        inputs={
            "n": len(gaps),
            "mean_gap_hours": round(average, 2) if average else "not available",
            "stdev_gap_hours": round(deviation, 2) if deviation is not None else "not available",
        },
        sample=Sample(n=len(gaps), population=max(0, len(commits) - 1), unit="gaps between commits"),
        sources=(ctx.dataset_source(
            f"{len(gaps):,} intervals between consecutive commits measured",
            gaps=len(gaps),
            mean_gap_hours=round(average, 2) if average else None,
        ),),
    )
