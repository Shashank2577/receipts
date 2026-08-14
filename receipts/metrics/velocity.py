"""Output and activity metrics: volume, cadence, and the composition of work."""

from __future__ import annotations

from collections import Counter

from ..evidence import Metric, Sample
from .builder import MetricContext, commit_sample
from .stats import median, safe_pct, safe_ratio


def compute(ctx: MetricContext) -> list[Metric]:
    commits = list(ctx.dataset.non_merge_commits)
    return [
        _commits_total(ctx, commits),
        _lines(ctx, commits, added=True),
        _lines(ctx, commits, added=False),
        _net_lines(ctx, commits),
        _active_days(ctx, commits),
        _commit_size(ctx, commits),
        _lines_per_active_day(ctx, commits),
        _feature_share(ctx, commits),
        _trivial_share(ctx, commits),
    ]


def _commits_total(ctx: MetricContext, commits) -> Metric:
    biggest = sorted(commits, key=lambda c: c.churn, reverse=True)[:5]
    return ctx.build(
        "velocity.commits_total",
        len(commits),
        inputs={"n": len(commits), "all_commits": len(ctx.dataset.commits)},
        sample=commit_sample(ctx.dataset, len(commits)),
        sources=tuple(ctx.commit_source(c, f"{c.churn:,} lines changed") for c in biggest)
        or (ctx.dataset_source("no commits in this scope"),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(c.churn),
                    ctx.commit_source(c, f"largest single commit: {c.churn:,} lines"),
                    f"{c.repo} {c.sha[:8]} “{_clip(c.subject)}” — {c.churn:,} lines in one commit",
                    "The single largest checkpoint in scope. It shows how coarse this team's "
                    "commits can get, which is the context needed before reading any per-commit average.",
                )
                for c in biggest[:3]
            ],
            weight_unit="lines changed",
        ),
    )


def _lines(ctx: MetricContext, commits, *, added: bool) -> Metric:
    metric_id = "velocity.lines_added" if added else "velocity.lines_removed"
    total = sum(c.added if added else c.removed for c in commits)
    file_count = sum(len(c.counted_files) for c in commits)
    excluded = ctx.dataset.excluded

    ranked = sorted(commits, key=lambda c: (c.added if added else c.removed), reverse=True)[:5]
    verb = "added" if added else "removed"
    return ctx.build(
        metric_id,
        total,
        inputs={"files": file_count, "commits": len(commits)},
        sample=Sample(
            n=file_count,
            population=file_count + sum(excluded.by_reason.values()),
            unit="file changes",
            excluded=dict(excluded.by_reason),
        ),
        sources=tuple(
            ctx.commit_source(c, f"{(c.added if added else c.removed):,} lines {verb}")
            for c in ranked
        )
        or (ctx.dataset_source("no counted file changes in this scope"),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(c.added if added else c.removed),
                    ctx.commit_source(c, f"{(c.added if added else c.removed):,} lines {verb}"),
                    f"{c.repo} {c.sha[:8]} “{_clip(c.subject)}” {verb} "
                    f"{(c.added if added else c.removed):,} lines",
                    f"The largest single contribution to this total — {safe_pct(c.added if added else c.removed, total) or 0:.1f}% "
                    "of it in one commit. Worth confirming it is real work rather than an import "
                    "the exclusion rules missed.",
                )
                for c in ranked[:3]
            ],
            weight_unit=f"lines {verb}",
            total=float(total) if total else None,
        ),
        extra_caveats=(
            _exclusion_note(ctx) if excluded.total_lines else "",
        ),
    )


def _net_lines(ctx: MetricContext, commits) -> Metric:
    added = sum(c.added for c in commits)
    removed = sum(c.removed for c in commits)
    return ctx.build(
        "velocity.net_lines",
        added - removed,
        inputs={"added": added, "removed": removed},
        sample=commit_sample(ctx.dataset, len(commits)),
        sources=(ctx.dataset_source(
            f"{added:,} lines added and {removed:,} removed across {len(commits):,} commits",
            added=added,
            removed=removed,
        ),),
        no_sources_reason=None,
    )


def _active_days(ctx: MetricContext, commits) -> Metric:
    days = {c.day for c in commits}
    weeks = ctx.dataset.span_weeks()
    value = safe_ratio(len(days), weeks)
    counts = Counter(c.day for c in commits)
    busiest = counts.most_common(3)
    return ctx.build(
        "velocity.active_days_per_week",
        value,
        inputs={"active_days": len(days), "weeks": round(weeks, 1)},
        sample=commit_sample(ctx.dataset, len(commits)),
        sources=(ctx.dataset_source(
            f"{len(days):,} distinct active days across a {weeks:.1f}-week window",
            active_days=len(days),
            weeks=round(weeks, 1),
        ),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(count),
                    ctx.dataset_source(f"{count} commits on {day}", day=day, commits=count),
                    f"{day}: {count} commits — the busiest single day in scope",
                    "Shows the team's peak daily throughput, which is the ceiling the average is "
                    "measured against.",
                )
                for day, count in busiest
            ],
            weight_unit="commits",
        ),
    )


def _commit_size(ctx: MetricContext, commits) -> Metric:
    sizes = [float(c.churn) for c in commits if c.churn > 0]
    value = round(median(sizes), 1) if sizes else None
    empty = len(commits) - len(sizes)
    ranked = sorted(commits, key=lambda c: c.churn, reverse=True)[:5]
    return ctx.build(
        "velocity.commit_size_p50",
        value,
        inputs={"n": len(sizes)},
        sample=commit_sample(
            ctx.dataset,
            len(sizes),
            extra_excluded={"commits touching no counted files (docs-only, binary, or excluded paths)": empty},
        ),
        sources=tuple(ctx.commit_source(c, f"{c.churn:,} lines") for c in ranked)
        or (ctx.dataset_source("no commits with counted line changes in this scope"),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(c.churn),
                    ctx.commit_source(c, f"{c.churn:,} lines in one commit"),
                    f"{c.repo} {c.sha[:8]} — {c.churn:,} lines, "
                    f"{safe_ratio(c.churn, value or 1) or 0:.0f}x the median",
                    "An outlier this far above the median is the reason to read the median rather "
                    "than the average, and a change this size cannot have been meaningfully reviewed.",
                )
                for c in ranked[:3]
            ],
            weight_unit="lines",
        ),
    )


def _lines_per_active_day(ctx: MetricContext, commits) -> Metric:
    days = {c.day for c in commits}
    total = sum(c.churn for c in commits)
    value = safe_ratio(total, len(days), digits=0) if days else None
    return ctx.build(
        "velocity.lines_per_active_day",
        value,
        inputs={"lines": total, "active_days": len(days)},
        sample=commit_sample(ctx.dataset, len(commits)),
        sources=(ctx.dataset_source(
            f"{total:,} lines changed across {len(days):,} active days",
            lines=total,
            active_days=len(days),
        ),),
    )


def _feature_share(ctx: MetricContext, commits) -> Metric:
    classified = [c for c in commits if c.archetype]
    counts = Counter(c.archetype for c in classified)
    feature = counts.get("feature", 0)
    value = safe_pct(feature, len(classified))
    unclassified = len(commits) - len(classified)

    mix = ", ".join(f"{name} {safe_pct(count, len(classified)) or 0:.0f}%"
                    for name, count in counts.most_common())
    examples = [c for c in classified if c.archetype == "feature"]
    examples.sort(key=lambda c: c.churn, reverse=True)

    return ctx.build(
        "velocity.feature_work_share",
        value,
        inputs={
            "feature": feature,
            "classified": len(classified),
            "unclassified": unclassified,
            "mix": mix or "none",
        },
        sample=commit_sample(
            ctx.dataset,
            len(classified),
            extra_excluded={
                "commits whose subject matched no recognised convention or keyword": unclassified
            },
        ),
        sources=tuple(
            ctx.commit_source(c, f"classified as {c.archetype}", archetype=c.archetype)
            for c in examples[:10]
        )
        or (ctx.dataset_source(
            f"{len(commits):,} commits examined; {len(classified):,} could be classified",
            classified=len(classified),
        ),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(count),
                    ctx.dataset_source(
                        f"{count:,} commits classified as {name}", archetype=name, commits=count
                    ),
                    f"{name}: {count:,} commits ({safe_pct(count, len(classified)) or 0:.0f}% of classified work)",
                    "The full composition is the finding, not the feature share alone — this is "
                    "where engineering effort actually went.",
                )
                for name, count in counts.most_common(6)
            ],
            weight_unit="commits",
            total=float(len(classified)) if classified else None,
        ),
        extra_caveats=(
            f"Only {safe_pct(len(classified), len(commits)) or 0:.0f}% of commits in this scope "
            "could be classified at all. The percentage therefore describes that subset, not all work."
            if commits and unclassified else "",
        ),
    )


def _trivial_share(ctx: MetricContext, commits) -> Metric:
    threshold = ctx.config.thresholds.trivial_commit_lines
    trivial = [c for c in commits if 0 < c.churn <= threshold or c.churn == 0]
    value = safe_pct(len(trivial), len(commits))
    return ctx.build(
        "velocity.trivial_commit_share",
        value,
        inputs={"trivial": len(trivial), "n": len(commits), "threshold": threshold},
        sample=commit_sample(ctx.dataset, len(commits)),
        sources=tuple(
            ctx.commit_source(c, f"{c.churn} lines changed")
            for c in sorted(trivial, key=lambda c: c.authored_at, reverse=True)[:10]
        )
        or (ctx.dataset_source("no commits in this scope"),),
    )


def _exclusion_note(ctx: MetricContext) -> str:
    excluded = ctx.dataset.excluded
    top = sorted(excluded.lines_by_reason.items(), key=lambda kv: kv[1], reverse=True)[:2]
    detail = "; ".join(f"{lines:,} lines from {reason}" for reason, lines in top)
    return (
        f"{excluded.total_lines:,} lines were excluded from this total as machine-generated, "
        f"vendored or binary content ({detail}). The full exclusion list is on the Evidence tab."
    )


def _clip(text: str, limit: int = 60) -> str:
    text = text.strip().replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"
