"""Review and process metrics: whether the safety net around changes is used."""

from __future__ import annotations

from collections import Counter
from datetime import timedelta

from ..evidence import Metric, Sample
from .builder import MetricContext, pr_sample
from .stats import median, safe_pct


def compute(ctx: MetricContext) -> list[Metric]:
    return [
        _review_coverage(ctx),
        _self_merge(ctx),
        _pr_size(ctx),
        _reviewer_load(ctx),
        _direct_push(ctx),
        _stale_branches(ctx),
        _branch_count(ctx),
    ]


def _review_coverage(ctx: MetricContext) -> Metric:
    merged = ctx.dataset.merged_prs
    reviewed = [pr for pr in merged if pr.has_review]
    unreviewed = [pr for pr in merged if not pr.has_review]
    value = safe_pct(len(reviewed), len(merged))

    biggest_unreviewed = sorted(unreviewed, key=lambda pr: pr.size, reverse=True)

    exemplars = ctx.rank_exemplars(
        [
            (
                float(pr.size),
                ctx.pr_source(
                    pr,
                    f"merged {pr.size:,} lines with no review recorded",
                    reviews=0,
                    merged_by=pr.merged_by,
                    self_merged=pr.self_merged,
                ),
                f"{pr.repo} #{pr.number} “{_clip(pr.title)}” — {pr.size:,} lines merged with no review",
                (
                    f"Opened and merged by {pr.author}"
                    + (" with nobody else involved at any point" if pr.self_merged else "")
                    + f". {pr.size:,} lines entered the product with no second pair of eyes, which is "
                    "the single clearest demonstration of what a low coverage figure means in practice."
                ),
            )
            for pr in biggest_unreviewed[:5]
        ],
        weight_unit="lines merged unreviewed",
    )

    return ctx.build(
        "process.review_coverage",
        value,
        inputs={"reviewed": len(reviewed), "merged": len(merged)},
        sample=pr_sample(
            ctx.dataset,
            len(merged),
            extra_excluded={"pull requests not merged (open or closed unmerged)":
                            len(ctx.dataset.pull_requests) - len(merged)},
        ),
        sources=tuple(
            ctx.pr_source(pr, "merged with no recorded review") for pr in biggest_unreviewed[:12]
        )
        or (ctx.dataset_source(
            f"all {len(merged):,} merged pull requests in this scope carry a review record"
            if merged else "no merged pull requests in this scope"
        ),),
        exemplars=exemplars,
        extra_caveats=(
            f"{len(unreviewed):,} of {len(merged):,} merged pull requests carry no review record. "
            "If this team approves changes verbally or in chat, that practice is invisible here — "
            "check two or three of the named examples before treating this as a control failure."
            if unreviewed else "",
        ),
    )


def _self_merge(ctx: MetricContext) -> Metric:
    merged = [pr for pr in ctx.dataset.merged_prs if pr.merged_by]
    self_merged = [pr for pr in merged if pr.self_merged]
    value = safe_pct(len(self_merged), len(merged))
    unknown = len(ctx.dataset.merged_prs) - len(merged)

    risky = sorted(
        (pr for pr in self_merged if not pr.has_review), key=lambda pr: pr.size, reverse=True
    )
    return ctx.build(
        "process.self_merge_share",
        value,
        inputs={"self_merged": len(self_merged), "merged": len(merged)},
        sample=pr_sample(
            ctx.dataset,
            len(merged),
            extra_excluded={"merged pull requests with no recorded merger": unknown},
        ),
        sources=tuple(
            ctx.pr_source(pr, f"author {pr.author} merged their own change", merged_by=pr.merged_by)
            for pr in sorted(self_merged, key=lambda pr: pr.size, reverse=True)[:12]
        )
        or (ctx.dataset_source("no self-merged pull requests in this scope"),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(pr.size),
                    ctx.pr_source(pr, f"{pr.size:,} lines, self-merged, no review"),
                    f"{pr.repo} #{pr.number} — {pr.size:,} lines, written and merged by "
                    f"{pr.author}, no review",
                    "Author, approver and merger are the same person. This is the exact mechanism "
                    "by which a review policy stops applying, and it is fixed with a branch "
                    "protection setting rather than a process document.",
                )
                for pr in risky[:5]
            ],
            weight_unit="lines self-merged unreviewed",
        ),
    )


def _pr_size(ctx: MetricContext) -> Metric:
    sizes = [float(pr.size) for pr in ctx.dataset.pull_requests if pr.size > 0]
    value = round(median(sizes), 1) if sizes else None
    ranked = sorted(ctx.dataset.pull_requests, key=lambda pr: pr.size, reverse=True)
    return ctx.build(
        "process.pr_size_p50",
        value,
        inputs={"n": len(sizes)},
        sample=pr_sample(ctx.dataset, len(sizes)),
        sources=tuple(ctx.pr_source(pr, f"{pr.size:,} lines") for pr in ranked[:12])
        or (ctx.dataset_source("no pull requests with line changes in this scope"),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(pr.size),
                    ctx.pr_source(pr, f"{pr.size:,} lines — {pr.size / (value or 1):.0f}x the median"),
                    f"{pr.repo} #{pr.number} “{_clip(pr.title)}” — {pr.size:,} lines",
                    f"{pr.size / (value or 1):.0f} times the median size. Reviewing this properly "
                    "would take hours, which is why very large changes tend to be approved rather "
                    "than examined.",
                )
                for pr in ranked[:3]
            ],
            weight_unit="lines",
        ),
    )


def _reviewer_load(ctx: MetricContext) -> Metric:
    reviews = [r for r in ctx.dataset.reviews if r.reviewer and r.reviewer != "unknown"]
    counts = Counter(r.reviewer for r in reviews)
    total = sum(counts.values())
    if not total:
        return ctx.build(
            "process.reviewer_load_top_share",
            None,
            inputs={"top_reviews": 0, "total_reviews": 0, "top_reviewer": "none"},
            sample=Sample(n=0, population=len(ctx.dataset.pull_requests), unit="reviews"),
            sources=(ctx.dataset_source(
                f"no reviews recorded across {len(ctx.dataset.pull_requests):,} pull requests in scope"
            ),),
        )
    top_reviewer, top_count = counts.most_common(1)[0]
    value = safe_pct(top_count, total)
    return ctx.build(
        "process.reviewer_load_top_share",
        value,
        inputs={
            "top_reviews": top_count,
            "total_reviews": total,
            "top_reviewer": top_reviewer,
            "reviewers": len(counts),
        },
        sample=Sample(n=total, population=total, unit="review events"),
        sources=tuple(
            ctx.dataset_source(f"{reviewer}: {count:,} reviews", reviewer=reviewer, reviews=count)
            for reviewer, count in counts.most_common(15)
        ),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(count),
                    ctx.dataset_source(
                        f"{reviewer} performed {count:,} of {total:,} reviews",
                        reviewer=reviewer,
                        reviews=count,
                        share_pct=safe_pct(count, total),
                    ),
                    f"{reviewer}: {count:,} reviews ({safe_pct(count, total) or 0:.0f}% of all reviews)",
                    "This person's throughput is the team's review capacity. Their own delivery "
                    "numbers will look low precisely because they are unblocking everyone else — "
                    "which is invisible in every other metric in this report.",
                )
                for reviewer, count in counts.most_common(5)
            ],
            weight_unit="reviews performed",
            total=float(total),
        ),
    )


def _direct_push(ctx: MetricContext) -> Metric:
    landings = [c for c in ctx.dataset.commits if c.is_landing]
    pr_shas = {sha for pr in ctx.dataset.pull_requests for sha in pr.commit_shas}
    pr_numbers = {pr.number for pr in ctx.dataset.pull_requests}

    def traceable(commit) -> bool:
        if commit.sha in pr_shas:
            return True
        from ..collect.gitlog import pr_number_from_subject

        number = pr_number_from_subject(commit.subject)
        return number is not None and number in pr_numbers

    direct = [c for c in landings if not traceable(c)]
    value = safe_pct(len(direct), len(landings))
    branches = sorted({
        (ctx.dataset.repo_meta(c.repo).default_branch if ctx.dataset.repo_meta(c.repo) else "?")
        for c in landings
    })
    branch_label = ", ".join(branches[:3]) or "the default branch"

    ranked = sorted(direct, key=lambda c: c.churn, reverse=True)
    return ctx.build(
        "process.direct_push_share",
        value,
        inputs={"direct": len(direct), "landings": len(landings), "branch": branch_label},
        sample=Sample(
            n=len(landings),
            population=len(ctx.dataset.commits),
            unit="default-branch landings",
            excluded={"commits that never landed on the default branch":
                      max(0, len(ctx.dataset.commits) - len(landings))},
        ),
        sources=tuple(
            ctx.commit_source(c, f"landed on {branch_label} with no traceable pull request")
            for c in ranked[:12]
        )
        or (ctx.dataset_source(
            f"every one of {len(landings):,} landings could be traced to a pull request"
            if landings else "no default-branch landings in this scope"
        ),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(c.churn),
                    ctx.commit_source(c, f"{c.churn:,} lines pushed straight to {branch_label}"),
                    f"{c.repo} {c.sha[:8]} “{_clip(c.subject)}” — {c.churn:,} lines with no pull request",
                    f"{c.churn:,} lines by {c.author_name} reached the release branch without "
                    "passing through review, approval or any audit trail. Verify against the repo "
                    "first: squash merges can also produce this pattern.",
                )
                for c in ranked[:5]
            ],
            weight_unit="lines pushed directly",
        ),
    )


def _stale_branches(ctx: MetricContext) -> Metric:
    threshold = ctx.config.thresholds.stale_branch_days
    branches = list(ctx.dataset.branches)
    dated = [b for b in branches if b.last_commit_at is not None]
    cutoff = ctx.now - timedelta(days=threshold)
    stale = [b for b in dated if b.last_commit_at < cutoff]  # type: ignore[operator]
    value = safe_pct(len(stale), len(dated))

    ranked = sorted(stale, key=lambda b: b.last_commit_at)  # type: ignore[arg-type,return-value]
    protected = set(ctx.config.protected_branches)

    return ctx.build(
        "process.stale_branch_share",
        value,
        inputs={"stale": len(stale), "total": len(dated), "days": threshold},
        sample=Sample(
            n=len(dated),
            population=len(branches),
            unit="branches",
            excluded={"branches with no readable last-commit date": len(branches) - len(dated)},
        ),
        sources=tuple(
            _branch_source(ctx, b) for b in ranked[:15]
        )
        or (ctx.dataset_source(
            f"none of {len(dated)} branches has been idle beyond {threshold} days"
            if dated else "no branches collected in this scope"
        ),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float((ctx.now - b.last_commit_at).days),  # type: ignore[operator]
                    _branch_source(ctx, b),
                    f"{b.repo} branch “{b.name}” — untouched for "
                    f"{(ctx.now - b.last_commit_at).days:,} days",  # type: ignore[operator]
                    "Unfinished work that was paid for and never delivered. It also keeps the "
                    "dependency versions of that date alive and reachable, which is why old "
                    "branches show up in vulnerability scans.",
                )
                for b in ranked[:5]
            ],
            weight_unit="days idle",
        ),
        extra_caveats=(
            f"Long-lived release and environment branches are counted as stale. "
            f"Branches named in config as protected ({', '.join(sorted(protected))}) are the usual "
            "exceptions — check the named list before reporting this figure."
            if stale else "",
        ),
    )


def _branch_count(ctx: MetricContext) -> Metric:
    branches = list(ctx.dataset.branches)
    per_repo = Counter(b.repo for b in branches)
    return ctx.build(
        "process.branch_count",
        len(branches),
        inputs={"n": len(branches), "repos": len(per_repo)},
        sample=Sample(n=len(branches), population=len(branches), unit="branches"),
        sources=tuple(
            ctx.dataset_source(f"{repo}: {count} branches", repo=repo, branches=count)
            for repo, count in per_repo.most_common()
        )
        or (ctx.dataset_source("no branches collected in this scope"),),
    )


def _branch_source(ctx: MetricContext, branch):
    """Citation for one branch, linking straight to it on GitHub."""
    from ..evidence import Source

    repo_url = ctx.dataset.repo_url(branch.repo)
    days = (ctx.now - branch.last_commit_at).days if branch.last_commit_at else None
    return Source(
        kind="branch",
        ref=branch.name,
        detail=f"last commit {str(branch.last_commit_at)[:10]}"
        + (f", {days:,} days ago" if days is not None else ""),
        repo=branch.repo,
        url=f"{repo_url}/tree/{branch.name}" if repo_url else None,
        values={"days_idle": days, "is_default": branch.is_default},
        occurred_at=branch.last_commit_at.isoformat() if branch.last_commit_at else None,
    )


def _clip(text: str, limit: int = 60) -> str:
    text = text.strip().replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"
