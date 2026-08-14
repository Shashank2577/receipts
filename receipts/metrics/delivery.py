"""Delivery-flow metrics: how fast work ships, and how reliably it stays shipped."""

from __future__ import annotations

from datetime import timedelta

from ..evidence import Metric, Sample
from ..model import Commit
from .builder import MetricContext, pr_sample
from .stats import median, percentile, safe_pct


def compute(ctx: MetricContext) -> list[Metric]:
    dataset = ctx.dataset
    metrics: list[Metric] = []
    merged = dataset.merged_prs

    metrics.extend(_lead_time(ctx, merged))
    metrics.append(_time_to_first_review(ctx, merged))
    metrics.append(_deploy_frequency(ctx))
    metrics.append(_change_failure_rate(ctx))
    metrics.append(_mttr(ctx))
    metrics.append(_wip(ctx))
    metrics.append(_stale_prs(ctx))
    return metrics


def _lead_time(ctx: MetricContext, merged) -> list[Metric]:
    pairs = [(pr, hours) for pr in merged if (hours := pr.hours_to_merge()) is not None]
    hours = [h for _, h in pairs]
    sample = pr_sample(
        ctx.dataset,
        len(pairs),
        extra_excluded={
            "open pull requests (not yet merged, so no lead time exists)": len(ctx.dataset.open_prs),
        },
    )

    out: list[Metric] = []
    for metric_id, fraction, label_word in (
        ("delivery.lead_time_p50", 0.5, "typical"),
        ("delivery.lead_time_p90", 0.9, "slowest tenth of"),
    ):
        value = percentile(hours, fraction) if hours else None
        value = round(value, 1) if value is not None else None
        exemplars = ()
        sources = ()
        if pairs:
            slowest = sorted(pairs, key=lambda entry: entry[1], reverse=True)
            exemplars = ctx.rank_exemplars(
                [
                    (
                        h,
                        ctx.pr_source(
                            pr,
                            f"open {_fmt_hours(h)} before merging",
                            hours_to_merge=round(h, 1),
                            reviews=len(pr.reviews),
                        ),
                        f"{pr.repo} #{pr.number} “{_clip(pr.title)}” waited {_fmt_hours(h)} to merge",
                        (
                            f"This is the {_ordinal(rank)} slowest merge in scope. It is what the "
                            f"{label_word} figure is built from, and removing it would move the "
                            "number — so it is the concrete case to examine first."
                        ),
                    )
                    for rank, (pr, h) in enumerate(slowest[:5], start=1)
                ],
                weight_unit="hours open",
            )
            sources = tuple(ctx.pr_source(pr, f"merged after {_fmt_hours(h)}") for pr, h in slowest[:12])
        out.append(
            ctx.build(
                metric_id,
                value,
                inputs={"n": len(pairs), "merged": len(merged)},
                sample=sample,
                sources=sources,
                exemplars=exemplars,
                no_sources_reason=None if pairs else "no merged pull requests in this scope",
            )
        )
    return out


def _time_to_first_review(ctx: MetricContext, merged) -> Metric:
    reviewed = [
        (pr, hours)
        for pr in ctx.dataset.pull_requests
        if pr.has_review and (hours := pr.hours_to_first_review()) is not None
    ]
    hours = [h for _, h in reviewed]
    value = round(median(hours), 1) if hours else None
    unreviewed = len(merged) - sum(1 for pr in merged if pr.has_review)

    extra_caveats: list[str] = []
    if merged and not reviewed:
        extra_caveats.append(
            f"None of the {len(merged):,} merged pull requests in this scope carry a recorded "
            "review, so there is no review wait to measure. That absence is the finding: read "
            "review coverage before drawing any conclusion from the delivery speed above."
        )

    sources = tuple(
        ctx.pr_source(pr, f"first review after {_fmt_hours(h)}", hours_to_first_review=round(h, 1))
        for pr, h in sorted(reviewed, key=lambda e: e[1], reverse=True)[:12]
    )
    exemplars = ()
    if reviewed:
        slowest = sorted(reviewed, key=lambda e: e[1], reverse=True)
        exemplars = ctx.rank_exemplars(
            [
                (
                    h,
                    ctx.pr_source(pr, f"waited {_fmt_hours(h)} for a first review"),
                    f"{pr.repo} #{pr.number} sat {_fmt_hours(h)} before anyone reviewed it",
                    "Pure queue time: the work was finished and idle for this long, which is the "
                    "cheapest delay in the whole pipeline to remove.",
                )
                for pr, h in slowest[:5]
            ],
            weight_unit="hours waiting",
        )
    elif merged:
        worst = sorted(merged, key=lambda pr: pr.size, reverse=True)[:5]
        exemplars = ctx.rank_exemplars(
            [
                (
                    float(pr.size),
                    ctx.pr_source(pr, "merged with no recorded review", reviews=0),
                    f"{pr.repo} #{pr.number} “{_clip(pr.title)}” merged {pr.size:,} lines with no review",
                    "The largest unreviewed change in scope. It demonstrates that the missing "
                    "review wait is caused by review not happening, not by review being instant.",
                )
                for pr in worst
            ],
            weight_unit="lines merged unreviewed",
        )

    return ctx.build(
        "delivery.time_to_first_review_p50",
        value,
        inputs={"n": len(reviewed), "merged": len(merged), "unreviewed": max(0, unreviewed)},
        sample=pr_sample(
            ctx.dataset,
            len(reviewed),
            extra_excluded={"merged pull requests with no recorded review": max(0, unreviewed)},
        ),
        sources=sources or (ctx.dataset_source(
            f"{len(merged):,} merged pull requests examined; none carried a review record",
            merged=len(merged),
        ),),
        exemplars=exemplars,
        extra_caveats=extra_caveats,
    )


def _landings(ctx: MetricContext) -> list[Commit]:
    return [c for c in ctx.dataset.commits if c.is_landing]


def _deploy_frequency(ctx: MetricContext) -> Metric:
    landings = _landings(ctx)
    weeks = ctx.dataset.span_weeks()
    value = round(len(landings) / weeks, 2) if landings else None
    branches = sorted({(ctx.dataset.repo_meta(c.repo).default_branch if ctx.dataset.repo_meta(c.repo) else "?") for c in landings})
    branch_label = ", ".join(branches[:3]) or "the default branch"

    exemplars = ()
    if landings:
        by_month: dict[str, int] = {}
        for commit in landings:
            by_month[commit.month] = by_month.get(commit.month, 0) + 1
        busiest = sorted(by_month.items(), key=lambda kv: kv[1], reverse=True)[:3]
        exemplars = ctx.rank_exemplars(
            [
                (
                    float(count),
                    ctx.dataset_source(
                        f"{count} landings on {branch_label} during {month}", month=month, landings=count
                    ),
                    f"{month}: {count} separate arrivals of work on {branch_label}",
                    "The busiest month in scope, and the strongest single demonstration of the "
                    "cadence this team is capable of when nothing is blocking it.",
                )
                for month, count in busiest
            ],
            weight_unit="landings",
            total=float(len(landings)),
        )

    return ctx.build(
        "delivery.deploy_frequency_per_week",
        value,
        inputs={"landings": len(landings), "weeks": round(weeks, 1), "branch": branch_label},
        sample=Sample(
            n=len(landings),
            population=len(ctx.dataset.commits),
            unit="commits",
            excluded={"commits not on the default branch's first-parent line": max(
                0, len(ctx.dataset.commits) - len(landings)
            )},
        ),
        sources=tuple(
            ctx.commit_source(c, f"landed on {branch_label}")
            for c in sorted(landings, key=lambda c: c.authored_at, reverse=True)[:10]
        ) or (ctx.dataset_source("no default-branch landings identified in this scope"),),
        exemplars=exemplars,
    )


def _change_failure_rate(ctx: MetricContext) -> Metric:
    landings = _landings(ctx)
    remediations = [c for c in landings if c.is_revert]
    value = safe_pct(len(remediations), len(landings))

    exemplars = ctx.rank_exemplars(
        [
            (
                float(c.churn or 1),
                ctx.commit_source(
                    c,
                    "revert or hotfix landed on the default branch",
                    reverts=c.reverts_sha,
                ),
                f"{c.repo} {c.sha[:8]} “{_clip(c.subject)}”",
                (
                    "Git recorded this as a revert of an earlier commit, which is direct evidence "
                    "of a change that did not hold."
                    if c.reverts_sha
                    else "The subject line marks this as a fix or hotfix landing directly on the "
                    "default branch, which is how remediation is identified here."
                ),
            )
            for c in sorted(remediations, key=lambda c: c.authored_at, reverse=True)[:5]
        ],
        weight_unit="lines changed",
    )

    return ctx.build(
        "delivery.change_failure_rate",
        value,
        inputs={"failures": len(remediations), "landings": len(landings)},
        sample=Sample(
            n=len(landings),
            population=len(ctx.dataset.commits),
            unit="default-branch landings",
            excluded={"commits that did not land on the default branch": max(
                0, len(ctx.dataset.commits) - len(landings)
            )},
        ),
        sources=tuple(
            ctx.commit_source(c, "counted as remediation") for c in remediations[:12]
        ) or (ctx.dataset_source(
            f"{len(landings):,} landings examined; none matched a revert or hotfix pattern",
            landings=len(landings),
        ),),
        exemplars=exemplars,
    )


def _mttr(ctx: MetricContext) -> Metric:
    by_sha: dict[str, Commit] = {c.sha: c for c in ctx.dataset.commits}
    pairs: list[tuple[Commit, Commit, float]] = []
    for commit in ctx.dataset.commits:
        if not commit.reverts_sha:
            continue
        original = _find_prefix(by_sha, commit.reverts_sha)
        if original is None:
            continue
        hours = (commit.authored_at - original.authored_at).total_seconds() / 3600.0
        if hours >= 0:
            pairs.append((original, commit, hours))

    hours_list = [h for _, _, h in pairs]
    value = round(median(hours_list), 1) if hours_list else None

    exemplars = ctx.rank_exemplars(
        [
            (
                h,
                ctx.commit_source(revert, f"reverted {original.sha[:8]} after {_fmt_hours(h)}"),
                f"{revert.repo}: “{_clip(original.subject)}” stood for {_fmt_hours(h)} before being reverted",
                "Both commits are named, so the full repair window can be verified directly in git.",
            )
            for original, revert, h in sorted(pairs, key=lambda e: e[2], reverse=True)[:5]
        ],
        weight_unit="hours until reverted",
    )

    unpaired = sum(1 for c in ctx.dataset.commits if c.is_revert and not c.reverts_sha)
    return ctx.build(
        "delivery.mttr_hours",
        value,
        inputs={"n": len(pairs)},
        sample=Sample(
            n=len(pairs),
            population=len(pairs) + unpaired,
            unit="revert events",
            excluded={"reverts with no recorded original commit hash, so untimeable": unpaired},
        ),
        sources=tuple(
            ctx.commit_source(revert, f"revert paired to {original.sha[:8]}")
            for original, revert, _ in pairs[:12]
        ) or (ctx.dataset_source("no revert commits with a recoverable original hash in this scope"),),
        exemplars=exemplars,
    )


def _wip(ctx: MetricContext) -> Metric:
    open_prs = ctx.dataset.open_prs
    oldest = sorted(open_prs, key=lambda pr: pr.created_at)[:5]
    exemplars = ctx.rank_exemplars(
        [
            (
                (ctx.now - pr.created_at).total_seconds() / 86400.0,
                ctx.pr_source(pr, "still open at collection time"),
                f"{pr.repo} #{pr.number} “{_clip(pr.title)}” open for "
                f"{(ctx.now - pr.created_at).days} days",
                "The longest-waiting item in the queue. Effort already spent that has produced "
                "nothing yet, and the most likely to have become unmergeable.",
            )
            for pr in oldest
        ],
        weight_unit="days open",
    )
    return ctx.build(
        "delivery.wip_open_prs",
        len(open_prs),
        inputs={"open": len(open_prs), "total_seen": len(ctx.dataset.pull_requests)},
        sample=pr_sample(ctx.dataset, len(open_prs)),
        sources=tuple(ctx.pr_source(pr, "open") for pr in oldest)
        or (ctx.dataset_source("no open pull requests in this scope"),),
        exemplars=exemplars,
    )


def _stale_prs(ctx: MetricContext) -> Metric:
    threshold = ctx.config.thresholds.stale_pr_days
    cutoff = ctx.now - timedelta(days=threshold)
    open_prs = ctx.dataset.open_prs
    stale = [pr for pr in open_prs if (pr.updated_at or pr.created_at) < cutoff]
    value = safe_pct(len(stale), len(open_prs))

    exemplars = ctx.rank_exemplars(
        [
            (
                (ctx.now - (pr.updated_at or pr.created_at)).total_seconds() / 86400.0,
                ctx.pr_source(
                    pr,
                    f"no activity for {(ctx.now - (pr.updated_at or pr.created_at)).days} days",
                ),
                f"{pr.repo} #{pr.number} “{_clip(pr.title)}” — untouched for "
                f"{(ctx.now - (pr.updated_at or pr.created_at)).days} days",
                f"{pr.size:,} lines of finished work delivering nothing. Either it should be "
                "merged this week or closed honestly.",
            )
            for pr in sorted(stale, key=lambda pr: pr.updated_at or pr.created_at)[:5]
        ],
        weight_unit="days idle",
    )

    return ctx.build(
        "delivery.stale_pr_share",
        value,
        inputs={"stale": len(stale), "open": len(open_prs), "days": threshold},
        sample=pr_sample(ctx.dataset, len(open_prs)),
        sources=tuple(ctx.pr_source(pr, "stalled") for pr in stale[:12])
        or (ctx.dataset_source(
            f"{len(open_prs):,} open pull requests examined; none idle beyond {threshold} days"
        ),),
        exemplars=exemplars,
    )


def _find_prefix(by_sha: dict[str, Commit], prefix: str) -> Commit | None:
    direct = by_sha.get(prefix)
    if direct is not None:
        return direct
    for sha, commit in by_sha.items():
        if sha.startswith(prefix):
            return commit
    return None


def _fmt_hours(hours: float) -> str:
    if hours < 1:
        return f"{hours * 60:.0f} minutes"
    if hours < 48:
        return f"{hours:.1f} hours"
    return f"{hours / 24:.1f} days"


def _clip(text: str, limit: int = 60) -> str:
    text = text.strip().replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _ordinal(n: int) -> str:
    return {1: "single", 2: "second", 3: "third", 4: "fourth", 5: "fifth"}.get(n, f"{n}th")
