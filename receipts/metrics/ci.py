"""Build and pipeline metrics, from GitHub Actions run history."""

from __future__ import annotations

from collections import Counter

from ..evidence import Metric, Sample, Source
from .builder import MetricContext
from .stats import median, safe_pct, safe_ratio


def compute(ctx: MetricContext) -> list[Metric]:
    runs = [r for r in ctx.dataset.workflow_runs if r.completed]
    return [
        _failure_rate(ctx, runs),
        _duration(ctx, runs),
        _runs_per_week(ctx, runs),
    ]


def _run_source(ctx: MetricContext, run, detail: str) -> Source:
    return Source(
        kind="release",
        ref=str(run.run_id),
        detail=detail,
        repo=run.repo,
        url=run.url or None,
        values={
            "workflow": run.name,
            "conclusion": run.conclusion,
            "started": run.created_at.strftime("%Y-%m-%d %H:%M"),
            "duration_minutes": round(run.duration_seconds / 60, 1) if run.duration_seconds else None,
        },
        occurred_at=run.created_at.isoformat(),
    )


def _no_runs_source(ctx: MetricContext) -> Source:
    return ctx.dataset_source(
        "no completed GitHub Actions runs were collected for the repositories in this scope, so "
        "pipeline metrics are reported as not available rather than as a perfect record"
    )


def _failure_rate(ctx: MetricContext, runs) -> Metric:
    failed = [r for r in runs if r.failed]
    value = safe_pct(len(failed), len(runs))
    by_workflow = Counter(r.name for r in failed)
    totals = Counter(r.name for r in runs)

    worst = sorted(
        (
            (name, safe_pct(count, totals[name]) or 0.0, count, totals[name])
            for name, count in by_workflow.items()
            if totals[name] >= 5
        ),
        key=lambda entry: entry[1],
        reverse=True,
    )

    return ctx.build(
        "ci.failure_rate",
        value,
        inputs={"failed": len(failed), "n": len(runs)},
        sample=Sample(
            n=len(runs),
            population=len(ctx.dataset.workflow_runs),
            unit="workflow runs",
            excluded={"runs still in progress or cancelled":
                      len(ctx.dataset.workflow_runs) - len(runs)},
        ),
        sources=tuple(_run_source(ctx, r, f"{r.name} failed") for r in failed[:12])
        or (_no_runs_source(ctx) if not runs else ctx.dataset_source(
            f"all {len(runs):,} completed runs in scope succeeded", runs=len(runs)
        ),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    share,
                    ctx.dataset_source(
                        f"workflow “{name}” failed {count} of {total} runs",
                        workflow=name,
                        failed=count,
                        total=total,
                    ),
                    f"“{name}” fails {share:.0f}% of the time ({count} of {total} runs)",
                    "A check that fails this often stops being believed. Either it is catching a "
                    "real recurring problem worth fixing, or it is flaky and should be stabilised — "
                    "both are concrete actions on a named workflow.",
                )
                for name, share, count, total in worst[:5]
            ],
            weight_unit="% of runs failing",
        ),
    )


def _duration(ctx: MetricContext, runs) -> Metric:
    timed = [r for r in runs if r.duration_seconds and r.duration_seconds > 0]
    minutes = [r.duration_seconds / 60.0 for r in timed]
    value = round(median(minutes), 1) if minutes else None
    slowest = sorted(timed, key=lambda r: r.duration_seconds or 0, reverse=True)

    return ctx.build(
        "ci.duration_p50_minutes",
        value,
        inputs={"n": len(timed)},
        sample=Sample(
            n=len(timed),
            population=len(runs),
            unit="workflow runs",
            excluded={"runs with no measurable duration": len(runs) - len(timed)},
        ),
        sources=tuple(
            _run_source(ctx, r, f"{r.name} took {(r.duration_seconds or 0) / 60:.1f} minutes")
            for r in slowest[:12]
        )
        or (_no_runs_source(ctx),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    (r.duration_seconds or 0) / 60.0,
                    _run_source(ctx, r, f"{(r.duration_seconds or 0) / 60:.1f} minutes"),
                    f"“{r.name}” run took {(r.duration_seconds or 0) / 60:.0f} minutes",
                    "Every developer waiting on this pays that time on every change. It is the "
                    "highest-leverage number in this report to cut, because the saving compounds "
                    "across every future change.",
                )
                for r in slowest[:3]
            ],
            weight_unit="minutes",
        ),
    )


def _runs_per_week(ctx: MetricContext, runs) -> Metric:
    weeks = ctx.dataset.span_weeks()
    value = safe_ratio(len(runs), weeks) if runs else None
    return ctx.build(
        "ci.runs_per_week",
        value,
        inputs={"n": len(runs), "weeks": round(weeks, 1)},
        sample=Sample(n=len(runs), population=len(ctx.dataset.workflow_runs), unit="workflow runs"),
        sources=(ctx.dataset_source(
            f"{len(runs):,} completed runs across a {weeks:.1f}-week window",
            runs=len(runs),
            weeks=round(weeks, 1),
        ) if runs else _no_runs_source(ctx),),
    )
