"""
AI-assisted-development metrics.

The hard part here is not the arithmetic, it is refusing to overclaim. Every
metric is a floor derived from traces that tools optionally leave in commit
metadata, and the exemplars are chosen to make that visible: they show the actual
trailer text found in a real commit, so a reader can see exactly what "detected"
means rather than trusting a percentage.

Where a repository has an AI tool configuration file checked in but a near-zero
trace rate, that contradiction is surfaced as a caveat on the headline metric,
because it is the single most likely reason the floor understates reality.
"""

from __future__ import annotations

from collections import Counter

from ..evidence import Metric, Sample
from .builder import MetricContext, commit_sample
from .rework import ReworkResult, compute_rework
from .stats import median, safe_pct


def compute(ctx: MetricContext, rework: ReworkResult | None = None) -> list[Metric]:
    commits = list(ctx.dataset.non_merge_commits)
    rework = rework if rework is not None else compute_rework(
        commits, window_days=ctx.config.thresholds.rework_window_days
    )
    return [
        _commit_share(ctx, commits),
        _line_share(ctx, commits),
        _adopter_share(ctx, commits),
        _tool_concentration(ctx, commits),
        _rework_delta(ctx, rework),
        _test_ratio_delta(ctx, commits),
        _size_delta(ctx, commits),
        _artifacts(ctx),
        *_native(ctx, commits),
    ]


def _traced(commits) -> list:
    return [c for c in commits if c.ai_traced]


def _commit_share(ctx: MetricContext, commits) -> Metric:
    traced = _traced(commits)
    value = safe_pct(len(traced), len(commits))
    tools = Counter(tool for c in traced for tool in c.ai_tools)

    # Repositories where a tool is configured but almost nothing is traced are the
    # clearest evidence that this floor understates reality.
    suppressed = []
    for repo in ctx.dataset.repos:
        if not repo.ai_config_files:
            continue
        repo_commits = [c for c in commits if c.repo == repo.name]
        if not repo_commits:
            continue
        rate = safe_pct(sum(1 for c in repo_commits if c.ai_traced), len(repo_commits)) or 0.0
        if rate < 5.0:
            suppressed.append((repo.name, rate, repo.ai_config_files))

    exemplars = ctx.rank_exemplars(
        [
            (
                float(count),
                ctx.dataset_source(
                    f"{count:,} commits carry the {ctx.config.tool_label(tool)} signature",
                    tool=tool,
                    commits=count,
                ),
                f"{ctx.config.tool_label(tool)}: {count:,} commits "
                f"({safe_pct(count, len(commits)) or 0:.1f}% of all commits)",
                "Each of these commits contains a literal tool signature in its metadata, which is "
                "why this is evidence rather than estimation — the trailer text can be read directly "
                "in the linked commits below.",
            )
            for tool, count in tools.most_common(5)
        ],
        weight_unit="commits",
        total=float(len(traced)) if traced else None,
    )

    sources = tuple(
        ctx.commit_source(
            c,
            f"signature found: {', '.join(ctx.config.tool_label(t) for t in c.ai_tools)}",
            detected_tools=[ctx.config.tool_label(t) for t in c.ai_tools],
        )
        for c in sorted(traced, key=lambda c: c.authored_at, reverse=True)[:12]
    ) or (ctx.dataset_source(
        f"{len(commits):,} commit messages scanned against "
        f"{len(ctx.config.ai_signatures)} tool signature patterns; none matched",
        patterns=len(ctx.config.ai_signatures),
    ),)

    extra_caveats = []
    if suppressed:
        names = ", ".join(f"{name} ({rate:.1f}%)" for name, rate, _ in suppressed[:3])
        extra_caveats.append(
            f"{len(suppressed)} repository/-ies in this scope have an AI tool configuration file "
            f"checked in but a trace rate below 5% ({names}). That combination means traces are "
            "being suppressed rather than that the tools are unused, so the floor here is "
            "materially below actual usage."
        )

    return ctx.build(
        "ai.detected_commit_share",
        value,
        inputs={"detected": len(traced), "n": len(commits)},
        sample=commit_sample(ctx.dataset, len(commits)),
        sources=sources,
        exemplars=exemplars,
        extra_caveats=extra_caveats,
    )


def _line_share(ctx: MetricContext, commits) -> Metric:
    traced = _traced(commits)
    traced_lines = sum(c.added for c in traced)
    total = sum(c.added for c in commits)
    value = safe_pct(traced_lines, total)
    ranked = sorted(traced, key=lambda c: c.added, reverse=True)

    return ctx.build(
        "ai.detected_line_share",
        value,
        inputs={"detected_lines": traced_lines, "total_lines": total},
        sample=commit_sample(ctx.dataset, len(commits)),
        sources=tuple(
            ctx.commit_source(c, f"{c.added:,} lines arrived in an AI-traced commit")
            for c in ranked[:12]
        )
        or (ctx.dataset_source("no AI-traced commits in this scope"),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(c.added),
                    ctx.commit_source(c, f"{c.added:,} added lines, AI signature present"),
                    f"{c.repo} {c.sha[:8]} “{_clip(c.subject)}” — {c.added:,} lines with an "
                    f"{', '.join(ctx.config.tool_label(t) for t in c.ai_tools)} signature",
                    f"{safe_pct(c.added, traced_lines) or 0:.1f}% of all AI-traced lines in scope "
                    "arrived in this one commit. Open it to see how much of the content is really "
                    "tool-authored — this is exactly where the 'lines alongside a trace, not lines "
                    "written by AI' distinction bites.",
                )
                for c in ranked[:5]
            ],
            weight_unit="lines added",
            total=float(traced_lines) if traced_lines else None,
        ),
    )


def _adopter_share(ctx: MetricContext, commits) -> Metric:
    by_person: dict[str, tuple[int, int]] = {}
    for commit in commits:
        traced, total = by_person.get(commit.author_key, (0, 0))
        by_person[commit.author_key] = (traced + (1 if commit.ai_traced else 0), total + 1)

    adopters = {key for key, (traced, _) in by_person.items() if traced > 0}
    value = safe_pct(len(adopters), len(by_person))

    ranked = sorted(
        ((key, traced, total) for key, (traced, total) in by_person.items() if traced),
        key=lambda entry: entry[1],
        reverse=True,
    )
    non_adopters = [
        (key, total) for key, (traced, total) in by_person.items() if traced == 0 and total >= 10
    ]
    non_adopters.sort(key=lambda entry: entry[1], reverse=True)

    return ctx.build(
        "ai.adopter_share",
        value,
        inputs={"adopters": len(adopters), "n": len(by_person)},
        sample=Sample(
            n=len(by_person),
            population=len(by_person),
            unit="contributors",
        ),
        sources=tuple(
            ctx.dataset_source(
                f"{ctx.dataset.person_name(key)}: {traced} of {total} commits carry a trace",
                person=ctx.dataset.person_name(key),
                traced_commits=traced,
                total_commits=total,
                share_pct=safe_pct(traced, total),
            )
            for key, traced, total in ranked[:15]
        )
        or (ctx.dataset_source("no contributors with an AI trace in this scope"),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(safe_pct(traced, total) or 0),
                    ctx.dataset_source(
                        f"{ctx.dataset.person_name(key)} shows a trace on "
                        f"{safe_pct(traced, total) or 0:.0f}% of their commits",
                        person=ctx.dataset.person_name(key),
                        traced_commits=traced,
                        total_commits=total,
                    ),
                    f"{ctx.dataset.person_name(key)}: {safe_pct(traced, total) or 0:.0f}% of "
                    f"{total} commits carry a trace",
                    "The heaviest observable adoption in scope. Useful as an enablement example "
                    "for colleagues — not as a ranking, since a suppressed trailer is "
                    "indistinguishable from non-use.",
                )
                for key, traced, total in ranked[:5]
            ],
            weight_unit="% of own commits traced",
        ),
        extra_caveats=(
            f"{len(non_adopters)} contributor(s) with 10 or more commits show no trace at all. "
            "Compare that list against issued licences: the gap is either an enablement "
            "opportunity or a renewal to cancel."
            if non_adopters else "",
        ),
    )


def _tool_concentration(ctx: MetricContext, commits) -> Metric:
    tools = Counter(tool for c in commits if c.ai_traced for tool in c.ai_tools)
    total = sum(tools.values())
    if not total:
        return ctx.build(
            "ai.tool_concentration",
            None,
            inputs={"top_tool": "none", "top_tool_commits": 0, "total_traces": 0},
            sample=commit_sample(ctx.dataset, len(commits)),
            sources=(ctx.dataset_source("no AI traces found, so no tool mix exists"),),
        )
    top_tool, top_count = tools.most_common(1)[0]
    value = safe_pct(top_count, total)
    return ctx.build(
        "ai.tool_concentration",
        value,
        inputs={
            "top_tool": ctx.config.tool_label(top_tool),
            "top_tool_commits": top_count,
            "total_traces": total,
        },
        sample=commit_sample(ctx.dataset, len(commits)),
        sources=tuple(
            ctx.dataset_source(
                f"{ctx.config.tool_label(tool)}: {count:,} traces", tool=tool, traces=count
            )
            for tool, count in tools.most_common()
        ),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(count),
                    ctx.dataset_source(
                        f"{ctx.config.tool_label(tool)} accounts for {count:,} traces",
                        tool=tool,
                        traces=count,
                    ),
                    f"{ctx.config.tool_label(tool)}: {count:,} traces "
                    f"({safe_pct(count, total) or 0:.0f}% of all traces)",
                    "The tool mix is what a licence renewal conversation actually turns on, and "
                    "each figure is a count of literal signatures rather than an estimate.",
                )
                for tool, count in tools.most_common(5)
            ],
            weight_unit="traces",
            total=float(total),
        ),
    )


def _rework_delta(ctx: MetricContext, rework: ReworkResult) -> Metric:
    ai = rework.cohort("ai")
    human = rework.cohort("human")
    value = None
    if ai.rate is not None and human.rate is not None:
        value = round(ai.rate - human.rate, 1)

    ai_events = [e for e in rework.events if e.cohort == "ai"]
    return ctx.build(
        "ai.rework_delta",
        value,
        inputs={
            "ai_rate": ai.rate if ai.rate is not None else "not available",
            "human_rate": human.rate if human.rate is not None else "not available",
            "ai_added": ai.added,
            "human_added": human.added,
        },
        sample=Sample(
            n=ai.added + human.added,
            population=rework.added_lines,
            unit="added lines with a cohort",
        ),
        sources=tuple(
            ctx.file_source(
                e.repo,
                e.path,
                f"{e.lines:,} lines from an AI-traced commit rewritten {e.days_between:.0f} days later",
                original_commit=e.original.sha[:10],
                rewriting_commit=e.rewriter.sha[:10],
            )
            for e in ai_events[:10]
        )
        or (ctx.dataset_source(
            "no rework events could be attributed to an AI-traced origin commit in this scope"
        ),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(e.lines),
                    ctx.file_source(
                        e.repo, e.path,
                        f"AI-traced origin {e.original.sha[:8]} rewritten by {e.rewriter.sha[:8]}",
                        days_between=e.days_between,
                    ),
                    f"{e.path.split('/')[-1]}: {e.lines:,} AI-traced lines rewritten after "
                    f"{e.days_between:.0f} days",
                    "A named, checkable instance of AI-traced work being redone. Several of these "
                    "in the same area is what turns a statistical gap into an actionable finding.",
                )
                for e in ai_events[:5]
            ],
            weight_unit="lines rewritten",
        ),
        extra_caveats=(
            "Both cohorts need enough volume for this comparison to mean anything. Here the "
            f"AI-traced cohort contributed {ai.added:,} lines and the untraced cohort "
            f"{human.added:,}."
            if ai.added and human.added else
            "One of the two cohorts has no volume in this scope, so no comparison is possible.",
        ),
    )


def _test_ratio_delta(ctx: MetricContext, commits) -> Metric:
    traced = _traced(commits)
    untraced = [c for c in commits if not c.ai_traced]
    ai_rate = safe_pct(sum(c.test_added for c in traced), sum(c.added for c in traced))
    human_rate = safe_pct(sum(c.test_added for c in untraced), sum(c.added for c in untraced))
    value = round(ai_rate - human_rate, 1) if ai_rate is not None and human_rate is not None else None

    worst = sorted(
        (c for c in traced if c.source_added >= 100 and c.test_added == 0),
        key=lambda c: c.source_added,
        reverse=True,
    )

    return ctx.build(
        "ai.test_ratio_delta",
        value,
        inputs={
            "ai_rate": ai_rate if ai_rate is not None else "not available",
            "human_rate": human_rate if human_rate is not None else "not available",
        },
        sample=commit_sample(ctx.dataset, len(commits)),
        sources=tuple(
            ctx.commit_source(
                c, f"AI-traced, {c.source_added:,} product lines, no tests", source_lines=c.source_added
            )
            for c in worst[:10]
        )
        or (ctx.dataset_source(
            f"{len(traced):,} AI-traced and {len(untraced):,} untraced commits compared",
            ai_commits=len(traced),
            untraced_commits=len(untraced),
        ),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(c.source_added),
                    ctx.commit_source(c, f"{c.source_added:,} product lines, zero test lines"),
                    f"{c.repo} {c.sha[:8]} — {c.source_added:,} AI-traced product lines, no tests",
                    "AI tools write tests well when asked. A commit like this is evidence the "
                    "asking is not happening, which is a workflow fix rather than a tooling limit.",
                )
                for c in worst[:5]
            ],
            weight_unit="untested product lines",
        ),
    )


def _size_delta(ctx: MetricContext, commits) -> Metric:
    traced = [float(c.churn) for c in _traced(commits) if c.churn > 0]
    untraced = [float(c.churn) for c in commits if not c.ai_traced and c.churn > 0]
    ai_size = median(traced)
    human_size = median(untraced)
    value = None
    if ai_size is not None and human_size:
        value = round(100.0 * (ai_size - human_size) / human_size, 1)
    return ctx.build(
        "ai.commit_size_delta",
        value,
        inputs={
            "ai_size": round(ai_size, 1) if ai_size is not None else "not available",
            "human_size": round(human_size, 1) if human_size is not None else "not available",
            "ai_n": len(traced),
            "human_n": len(untraced),
        },
        sample=commit_sample(ctx.dataset, len(traced) + len(untraced)),
        sources=(ctx.dataset_source(
            f"median size compared across {len(traced):,} AI-traced and {len(untraced):,} "
            "untraced commits",
            ai_commits=len(traced),
            untraced_commits=len(untraced),
        ),),
    )


def _artifacts(ctx: MetricContext) -> Metric:
    found: list[tuple[str, str]] = [
        (repo.name, path) for repo in ctx.dataset.repos for path in repo.ai_config_files
    ]
    return ctx.build(
        "ai.config_artifact_count",
        len(found),
        inputs={"repos_scanned": len(ctx.dataset.repos), "found": len(found)},
        sample=Sample(n=len(ctx.dataset.repos), population=len(ctx.dataset.repos), unit="repositories"),
        sources=tuple(
            ctx.file_source(repo, path, "AI tool configuration file present on the default branch")
            for repo, path in found
        )
        or (ctx.dataset_source(
            f"{len(ctx.dataset.repos)} repositories scanned for "
            f"{len(ctx.config.ai_artifact_files)} known configuration file patterns; none present",
            patterns=len(ctx.config.ai_artifact_files),
        ),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    1.0,
                    ctx.file_source(repo, path, "AI tool configuration file committed to the repository"),
                    f"{repo} contains {path}",
                    "This file was deliberately committed, and unlike a commit trailer it cannot be "
                    "switched off in a setting. It is independent proof the tool was set up here.",
                )
                for repo, path in found[:5]
            ],
            weight_unit="file",
        ),
    )


def _clip(text: str, limit: int = 60) -> str:
    text = text.strip().replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


# --------------------------------------------------------------------------- #
# Measured AI usage, from a tool's own analytics
# --------------------------------------------------------------------------- #

_NO_IMPORT = (
    "No tool analytics were imported. Export them and re-run with --native-analytics to turn "
    "the AI figures in this report from a floor into a measurement: "
    "`gh api /orgs/ORG/copilot/metrics > copilot.json` for Copilot, or the Cursor Admin API's "
    "daily usage endpoint. Neither export is retroactive — they cover only the dates telemetry "
    "was switched on."
)


def _native(ctx: MetricContext, commits) -> list[Metric]:
    """The three measured metrics, emitted whether or not an export was supplied.

    Reported as "not available" rather than omitted when nothing was imported, for
    the same reason zero is never substituted for missing data elsewhere: a reader
    should be able to see that this evidence exists and is simply absent here.
    """
    native = getattr(ctx.dataset, "native", None)
    have = native is not None and not native.is_empty()

    if not have:
        blank_sample = Sample(n=0, population=0, unit="days of recorded telemetry")
        return [
            ctx.build(metric_id, None,
                      inputs={"days": 0, "accepted": 0, "suggested": 0,
                              "measured": "not available", "floor": "not available"},
                      sample=blank_sample,
                      sources=(),
                      no_sources_reason=_NO_IMPORT)
            for metric_id in ("ai.native_acceptance_rate", "ai.native_lines_accepted",
                              "ai.floor_understatement")
        ]

    days = len({u.day for u in native.usage})
    accepted, suggested = native.lines_accepted, native.lines_suggested
    window = f"{native.covered_from} to {native.covered_to}"
    coverage_caveat = (
        f"The export covers {window} ({days} days). Anything outside that window is not "
        "included here, and was never recorded by the tool."
    )

    tool_sources = tuple(
        ctx.dataset_source(note)
        for note in native.files_read[:8]
    ) or (ctx.dataset_source(f"tool analytics imported for {window}"),)

    out: list[Metric] = [
        ctx.build(
            "ai.native_acceptance_rate",
            safe_pct(accepted, suggested),
            inputs={"accepted": accepted, "suggested": suggested, "days": days},
            sample=Sample(n=days, population=days, unit="days of recorded telemetry"),
            sources=tool_sources,
            extra_caveats=(coverage_caveat,),
        ),
        ctx.build(
            "ai.native_lines_accepted",
            accepted,
            inputs={"days": days, "accepted": accepted, "suggested": suggested},
            sample=Sample(n=days, population=days, unit="days of recorded telemetry"),
            sources=tool_sources,
            extra_caveats=(coverage_caveat,),
        ),
    ]

    # The comparison that matters: restrict both sides to the covered window.
    from datetime import datetime as _dt
    from datetime import time as _time
    from datetime import timezone as _tz

    start = _dt.combine(native.covered_from, _time.min, tzinfo=_tz.utc)
    end = _dt.combine(native.covered_to, _time.max, tzinfo=_tz.utc)
    in_window = [c for c in commits if start <= c.authored_at <= end]
    window_lines = sum(c.added for c in in_window)
    floor_lines = sum(c.added for c in in_window if c.ai_traced)
    floor_pct = safe_pct(floor_lines, window_lines)
    measured_pct = safe_pct(accepted, window_lines)

    ratio = None
    if floor_pct and measured_pct:
        ratio = round(measured_pct / floor_pct, 2)

    out.append(
        ctx.build(
            "ai.floor_understatement",
            ratio,
            inputs={
                "measured": measured_pct if measured_pct is not None else "not available",
                "floor": floor_pct if floor_pct is not None else "not available",
                "window_lines": window_lines,
                "accepted": accepted,
                "days": days,
            },
            sample=Sample(n=len(in_window), population=len(commits),
                          unit="commits inside the telemetry window"),
            sources=tool_sources,
            extra_caveats=(
                coverage_caveat,
                (f"Compared over {window} only: {window_lines:,} lines were added in that "
                 f"period, of which {floor_lines:,} arrived in commits carrying a signature."),
            ),
        )
    )
    return out
