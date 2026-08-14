"""Code-health metrics: rework, tests, structure, duplication, hotspots."""

from __future__ import annotations

from collections import Counter, defaultdict

from ..evidence import Metric, Sample
from .builder import MetricContext, commit_sample, pr_sample
from .rework import ReworkResult, compute_rework
from .stats import percentile, safe_pct


def compute(ctx: MetricContext, rework: ReworkResult | None = None) -> list[Metric]:
    commits = list(ctx.dataset.non_merge_commits)
    rework = rework if rework is not None else compute_rework(
        commits, window_days=ctx.config.thresholds.rework_window_days
    )
    return [
        _rework_rate(ctx, rework),
        _test_line_ratio(ctx, commits),
        _test_coupling(ctx, commits),
        _hotspots(ctx, commits),
        _large_changes(ctx),
        _long_functions(ctx),
        _nesting(ctx),
        _duplication(ctx),
        _comment_density(ctx),
    ]


def _rework_rate(ctx: MetricContext, rework: ReworkResult) -> Metric:
    events = rework.top_events(limit=5)
    exemplars = ctx.rank_exemplars(
        [
            (
                float(event.lines),
                ctx.file_source(
                    event.repo,
                    event.path,
                    f"{event.lines:,} lines rewritten {event.days_between:.0f} days after being written",
                    original_commit=event.original.sha[:10],
                    original_author=event.original.author_name,
                    original_date=event.original.authored_at.strftime("%Y-%m-%d"),
                    rewriting_commit=event.rewriter.sha[:10],
                    rewriting_author=event.rewriter.author_name,
                    rewriting_date=event.rewriter.authored_at.strftime("%Y-%m-%d"),
                    original_subject=event.original.subject[:120],
                    rewriting_subject=event.rewriter.subject[:120],
                    ai_traced_origin=event.original.ai_traced,
                ),
                (
                    f"{event.path.split('/')[-1]}: {event.lines:,} lines written on "
                    f"{event.original.authored_at.strftime('%d %b %Y')} were rewritten "
                    f"{event.days_between:.0f} days later"
                ),
                (
                    f"Both commits are named and linkable: “{_clip(event.original.subject)}” "
                    f"({event.original.sha[:8]}, {event.original.author_name}) put the lines in, and "
                    f"“{_clip(event.rewriter.subject)}” ({event.rewriter.sha[:8]}, "
                    f"{event.rewriter.author_name}) took them out again. This single event is "
                    f"{safe_pct(event.lines, rework.reworked_lines) or 0:.1f}% of all rework in scope, "
                    "which makes it the strongest available proof that the rate is real rather than "
                    "an artefact of the calculation."
                ),
            )
            for event in events
        ],
        weight_unit="lines rewritten",
        total=float(rework.reworked_lines) if rework.reworked_lines else None,
    )

    top_files = rework.top_files(limit=12)
    sources = tuple(
        ctx.file_source(repo, path, f"{lines:,} lines of rework attributed to this file",
                        reworked_lines=lines)
        for repo, path, lines in top_files
    ) or (ctx.dataset_source(
        f"{rework.files_considered:,} files examined; no additions were reworked inside the "
        f"{rework.window_days}-day window",
        files=rework.files_considered,
    ),)

    return ctx.build(
        "quality.rework_rate",
        rework.rate,
        inputs={
            "reworked_lines": rework.reworked_lines,
            "added_lines": rework.added_lines,
            "window_days": rework.window_days,
            "files": rework.files_considered,
        },
        sample=Sample(
            n=rework.files_considered,
            population=rework.files_considered,
            unit="files with tracked history",
        ),
        sources=sources,
        exemplars=exemplars,
    )


def _test_line_ratio(ctx: MetricContext, commits) -> Metric:
    test_lines = sum(c.test_added for c in commits)
    total = sum(c.added for c in commits)
    value = safe_pct(test_lines, total)

    by_repo: dict[str, tuple[int, int]] = {}
    for commit in commits:
        tests, added = by_repo.get(commit.repo, (0, 0))
        by_repo[commit.repo] = (tests + commit.test_added, added + commit.added)

    worst = sorted(
        ((repo, safe_pct(t, a) or 0.0, t, a) for repo, (t, a) in by_repo.items() if a > 500),
        key=lambda entry: entry[1],
    )[:5]

    exemplars = ctx.rank_exemplars(
        [
            (
                float(added - tests),
                ctx.dataset_source(
                    f"{repo}: {tests:,} test lines out of {added:,} total",
                    repo=repo,
                    test_lines=tests,
                    total_lines=added,
                    ratio_pct=ratio,
                ),
                f"{repo}: only {ratio:.1f}% of {added:,} new lines are tests",
                (
                    f"The weakest-tested repository in scope. {added - tests:,} lines of "
                    "product code arrived here with no matching test volume, which is where "
                    "the aggregate figure is coming from."
                ),
            )
            for repo, ratio, tests, added in worst
        ],
        weight_unit="untested lines",
        descending=True,
    )

    untested_commits = [
        c for c in commits if c.source_added >= 200 and c.test_added == 0
    ]
    untested_commits.sort(key=lambda c: c.source_added, reverse=True)

    return ctx.build(
        "quality.test_line_ratio",
        value,
        inputs={"test_lines": test_lines, "total_lines": total},
        sample=commit_sample(ctx.dataset, len(commits)),
        sources=(
            tuple(
                ctx.commit_source(
                    c,
                    f"{c.source_added:,} lines of product code with no test changes",
                    source_lines=c.source_added,
                    test_lines=0,
                )
                for c in untested_commits[:10]
            )
            or (ctx.dataset_source(
                f"{test_lines:,} test lines of {total:,} total across {len(commits):,} commits",
                test_lines=test_lines,
                total_lines=total,
            ),)
        ),
        exemplars=exemplars,
    )


def _test_coupling(ctx: MetricContext, commits) -> Metric:
    code_commits = [c for c in commits if c.source_added > 0 or _source_removed(c) > 0]
    coupled = [c for c in code_commits if c.test_added > 0 or _test_removed(c) > 0]
    value = safe_pct(len(coupled), len(code_commits))

    uncoupled = sorted(
        (c for c in code_commits if c not in coupled),
        key=lambda c: c.source_added,
        reverse=True,
    )[:5]

    return ctx.build(
        "quality.test_coupling_rate",
        value,
        inputs={"coupled": len(coupled), "code_commits": len(code_commits)},
        sample=commit_sample(
            ctx.dataset,
            len(code_commits),
            extra_excluded={
                "commits that touched no product code (docs, config, tests only)":
                    len(commits) - len(code_commits)
            },
        ),
        sources=tuple(
            ctx.commit_source(c, "product code changed, no test touched", source_lines=c.source_added)
            for c in uncoupled
        )
        or (ctx.dataset_source("no product-code commits in this scope"),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(c.source_added),
                    ctx.commit_source(c, f"{c.source_added:,} lines of product code, zero test lines"),
                    f"{c.repo} {c.sha[:8]} “{_clip(c.subject)}” — {c.source_added:,} lines of "
                    "product code, no test touched",
                    "The largest change in scope that altered behaviour without touching a single "
                    "test. This is the concrete case behind the coupling gap.",
                )
                for c in uncoupled[:3]
            ],
            weight_unit="untested product lines",
        ),
    )


def _hotspots(ctx: MetricContext, commits) -> Metric:
    top_n = ctx.config.thresholds.hotspot_top_n
    churn_by_file: Counter[tuple[str, str]] = Counter()
    commits_by_file: Counter[tuple[str, str]] = Counter()
    authors_by_file: dict[tuple[str, str], set[str]] = defaultdict(set)

    for commit in commits:
        for change in commit.counted_files:
            key = (commit.repo, change.path)
            churn_by_file[key] += change.churn
            commits_by_file[key] += 1
            authors_by_file[key].add(commit.author_key)

    total_churn = sum(churn_by_file.values())
    top = churn_by_file.most_common(top_n)
    top_churn = sum(lines for _, lines in top)
    value = safe_pct(top_churn, total_churn)

    exemplars = ctx.rank_exemplars(
        [
            (
                float(lines),
                ctx.file_source(
                    repo,
                    path,
                    f"{lines:,} lines changed across {commits_by_file[(repo, path)]} commits "
                    f"by {len(authors_by_file[(repo, path)])} people",
                    lines_changed=lines,
                    commits=commits_by_file[(repo, path)],
                    distinct_authors=len(authors_by_file[(repo, path)]),
                    share_of_all_changes_pct=safe_pct(lines, total_churn),
                ),
                f"{path}: {lines:,} lines changed over {commits_by_file[(repo, path)]} separate commits",
                (
                    f"{safe_pct(lines, total_churn) or 0:.1f}% of every line changed in this scope "
                    f"landed in this one file, touched by {len(authors_by_file[(repo, path)])} "
                    "different people. It is both the most likely source of merge conflicts and the "
                    "highest-return refactoring target available."
                ),
            )
            for (repo, path), lines in top[:5]
        ],
        weight_unit="lines changed",
        total=float(total_churn) if total_churn else None,
    )

    return ctx.build(
        "quality.hotspot_concentration",
        value,
        inputs={
            "top_n": top_n,
            "top_changes": top_churn,
            "all_changes": total_churn,
        },
        sample=Sample(
            n=len(churn_by_file),
            population=len(churn_by_file),
            unit="files touched",
        ),
        sources=tuple(
            ctx.file_source(repo, path, f"{lines:,} lines changed", lines_changed=lines)
            for (repo, path), lines in top
        )
        or (ctx.dataset_source("no counted file changes in this scope"),),
        exemplars=exemplars,
    )


def _large_changes(ctx: MetricContext) -> Metric:
    threshold = ctx.config.thresholds.large_pr_lines
    prs = list(ctx.dataset.pull_requests)
    large = [pr for pr in prs if pr.size > threshold]
    value = safe_pct(len(large), len(prs))

    unreviewed_large = [pr for pr in large if pr.is_merged and not pr.has_review]
    ranked = sorted(large, key=lambda pr: pr.size, reverse=True)

    exemplars = ctx.rank_exemplars(
        [
            (
                float(pr.size),
                ctx.pr_source(
                    pr,
                    f"{pr.size:,} lines, {len(pr.reviews)} review(s)",
                    reviewed=pr.has_review,
                ),
                f"{pr.repo} #{pr.number} “{_clip(pr.title)}” — {pr.size:,} lines"
                + ("" if pr.has_review else ", merged with no review"),
                (
                    f"{pr.size / threshold:.0f}x the {threshold}-line reviewability threshold."
                    + (
                        " No review was recorded, so this volume of change entered the product "
                        "unexamined."
                        if pr.is_merged and not pr.has_review
                        else " Large enough that any review it received was necessarily a skim."
                    )
                ),
            )
            for pr in ranked[:5]
        ],
        weight_unit="lines",
    )

    return ctx.build(
        "quality.large_change_share",
        value,
        inputs={"large": len(large), "n": len(prs), "threshold": threshold},
        sample=pr_sample(ctx.dataset, len(prs)),
        sources=tuple(ctx.pr_source(pr, f"{pr.size:,} lines") for pr in ranked[:12])
        or (ctx.dataset_source("no pull requests in this scope"),),
        exemplars=exemplars,
        extra_caveats=(
            f"{len(unreviewed_large)} of these large changes were merged with no recorded review."
            if unreviewed_large else "",
        ),
    )


def _structure_totals(ctx: MetricContext):
    repos = [r for r in ctx.dataset.repos if r.structure.files_scanned]
    return repos


def _long_functions(ctx: MetricContext) -> Metric:
    repos = _structure_totals(ctx)
    functions = sum(r.structure.functions for r in repos)
    long_count = sum(r.structure.long_functions for r in repos)
    threshold = ctx.config.thresholds.long_function_lines
    value = safe_pct(long_count, functions)

    examples: list[tuple[str, str, str, int]] = []
    for repo in repos:
        for path, name, length in repo.structure.long_function_examples:
            examples.append((repo.name, path, name, length))
    examples.sort(key=lambda entry: entry[3], reverse=True)

    return ctx.build(
        "quality.long_function_share",
        value,
        inputs={"long": long_count, "n": functions, "threshold": threshold},
        sample=Sample(
            n=functions,
            population=functions,
            unit="functions found",
            excluded={"repositories where the structure scan did not run":
                      len(ctx.dataset.repos) - len(repos)},
        ),
        sources=tuple(
            ctx.file_source(repo, path, f"{name}() spans {length} lines", function=name, lines=length)
            for repo, path, name, length in examples[:12]
        )
        or (ctx.dataset_source(
            "no source files were scanned in this scope, so structure metrics are unavailable"
        ),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(length),
                    ctx.file_source(repo, path, f"{name}() is {length} lines long",
                                    function=name, lines=length),
                    f"{name}() in {path.split('/')[-1]} is {length} lines long",
                    f"{length // threshold}x the {threshold}-line readability threshold. Nobody can "
                    "hold this much logic in their head at once, which is why changes here are "
                    "slow and risky.",
                )
                for repo, path, name, length in examples[:5]
            ],
            weight_unit="lines in one function",
        ),
    )


def _nesting(ctx: MetricContext) -> Metric:
    repos = _structure_totals(ctx)
    depths = [float(d) for r in repos for d in r.structure.nesting_depths]
    value = round(percentile(depths, 0.9), 1) if depths else None
    return ctx.build(
        "quality.max_nesting_p90",
        value,
        inputs={"n": len(depths)},
        sample=Sample(n=len(depths), population=len(depths), unit="functions measured"),
        sources=(ctx.dataset_source(
            f"nesting depth measured for {len(depths):,} functions across {len(repos)} repositories",
            functions=len(depths),
            repos=len(repos),
        ),),
    )


def _duplication(ctx: MetricContext) -> Metric:
    repos = _structure_totals(ctx)
    duplicated = sum(r.structure.duplicated_lines for r in repos)
    scanned = sum(r.structure.lines_scanned for r in repos)
    window = ctx.config.thresholds.duplicate_window_lines
    value = safe_pct(duplicated, scanned)

    blocks: list[tuple[str, str, str, int]] = []
    for repo in repos:
        for first, second, count in repo.structure.duplicate_blocks:
            blocks.append((repo.name, first, second, count))
    blocks.sort(key=lambda entry: entry[3], reverse=True)

    return ctx.build(
        "quality.duplication_rate",
        value,
        inputs={"duplicated_lines": duplicated, "scanned_lines": scanned, "window": window},
        sample=Sample(
            n=sum(r.structure.files_scanned for r in repos),
            population=sum(r.structure.files_scanned for r in repos),
            unit="source files scanned",
        ),
        sources=tuple(
            ctx.file_source(
                repo,
                first.split(":")[0],
                f"identical {window}-line block also at {second}, {count} occurrences",
                first_location=first,
                second_location=second,
                occurrences=count,
            )
            for repo, first, second, count in blocks[:12]
        )
        or (ctx.dataset_source("no source files scanned in this scope"),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(count),
                    ctx.file_source(
                        repo, first.split(":")[0],
                        f"block repeated {count} times, first at {first} and again at {second}",
                        occurrences=count,
                    ),
                    f"A {window}-line block appears {count} times — {first} and {second}",
                    "Both locations are named, so the duplication can be confirmed by opening the "
                    "two files side by side. Every future fix to this logic has to be applied "
                    f"{count} times.",
                )
                for repo, first, second, count in blocks[:5]
            ],
            weight_unit="occurrences",
        ),
    )


def _comment_density(ctx: MetricContext) -> Metric:
    repos = _structure_totals(ctx)
    comments = sum(r.structure.comment_lines for r in repos)
    scanned = sum(r.structure.lines_scanned for r in repos)
    value = safe_pct(comments, scanned)
    return ctx.build(
        "quality.comment_density",
        value,
        inputs={"comment_lines": comments, "scanned_lines": scanned},
        sample=Sample(
            n=sum(r.structure.files_scanned for r in repos),
            population=sum(r.structure.files_scanned for r in repos),
            unit="source files scanned",
        ),
        sources=(ctx.dataset_source(
            f"{comments:,} comment lines out of {scanned:,} scanned across "
            f"{len(repos)} repositories",
            comment_lines=comments,
            scanned_lines=scanned,
        ),),
    )


def _source_removed(commit) -> int:
    return sum(f.removed for f in commit.counted_files if f.kind == "source")


def _test_removed(commit) -> int:
    return sum(f.removed for f in commit.counted_files if f.kind == "test")


def _clip(text: str, limit: int = 60) -> str:
    text = text.strip().replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"
