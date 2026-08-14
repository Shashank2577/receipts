"""
Report assembly: turning one `Dataset` into the full drill-down hierarchy.

This is where the requirement "every level, down to an individual, must be
reviewable and exportable" is actually satisfied. The output is a tree of scopes —
org, each project, each repository, each person — where every node carries its own
complete, independently computed `MetricSet`. Nothing is a summary of a summary.

It also produces the two things a leadership audience needs but no metric can
provide on its own:

  * `headlines` — the handful of findings that actually warrant attention,
    selected by rule rather than by taste, each pointing at the metric and
    exemplar that justify it.
  * `data_quality` — an honest statement of what the collection could and could
    not see, so a reader knows the boundaries of every number in the report.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .config import Config
from .evidence import Metric, MetricSet, Scope
from .glossary import glossary_payload
from .metrics import build_series, compute_all, hour_weekday_heatmap
from .metrics.rework import ReworkResult
from .model import Dataset
from .pipeline import CollectionReport


@dataclass(slots=True)
class ScopeReport:
    """One node in the drill-down tree, complete in itself."""

    scope: Scope
    metrics: MetricSet
    series: list[Any] = field(default_factory=list)
    heatmap: dict[str, Any] = field(default_factory=dict)
    facts: dict[str, Any] = field(default_factory=dict)
    comparison: dict[str, Any] | None = None
    children: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "scope": self.scope.to_dict(),
            "facts": self.facts,
            "metrics": self.metrics.to_list(),
            "series": [s.to_dict() for s in self.series],
            "heatmap": self.heatmap,
            "comparison": self.comparison,
            "children": list(self.children),
        }


@dataclass(slots=True)
class Headline:
    """A finding worth a leader's attention, with its proof attached."""

    severity: str
    title: str
    detail: str
    action: str
    metric_id: str
    scope_key: str
    value_display: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "title": self.title,
            "detail": self.detail,
            "action": self.action,
            "metric_id": self.metric_id,
            "scope_key": self.scope_key,
            "value_display": self.value_display,
        }


def build_report(
    dataset: Dataset,
    config: Config,
    collection: CollectionReport,
    *,
    org_label: str = "All repositories",
    split_at=None,
) -> dict[str, Any]:
    """Build the complete analysis payload the dashboard and exports consume."""
    scopes: dict[str, ScopeReport] = {}

    org_scope = _scope("org", "org:all", org_label, dataset)
    org_report = _analyse(dataset, org_scope, config, split_at=split_at)
    scopes[org_scope.key] = org_report

    for project in dataset.projects:
        subset = dataset.for_project(project)
        key = f"project:{project.name}"
        scope = _scope("project", key, project.name, subset, repos=project.repos)
        report = _analyse(subset, scope, config, split_at=split_at)
        report.facts["description"] = project.description
        report.facts["repo_count"] = len(project.repos)
        scopes[key] = report
        org_report.children.append(key)

        for repo_name in project.repos:
            repo_subset = subset.for_repo(repo_name)
            repo_key = f"repo:{repo_name}"
            if repo_key in scopes:
                report.children.append(repo_key)
                continue
            repo_scope = _scope("repo", repo_key, repo_name, repo_subset, repos=(repo_name,))
            repo_report = _analyse(repo_subset, repo_scope, config, split_at=split_at)
            meta = dataset.repo_meta(repo_name)
            if meta is not None:
                repo_report.facts.update(
                    {
                        "url": meta.url,
                        "description": meta.description,
                        "default_branch": meta.default_branch,
                        "primary_language": meta.primary_language,
                        "created_at": meta.created_at.isoformat() if meta.created_at else None,
                        "pushed_at": meta.pushed_at.isoformat() if meta.pushed_at else None,
                        "ai_config_files": list(meta.ai_config_files),
                        "collection_notes": list(meta.collection_notes),
                        "pr_truncated": meta.pr_truncated,
                        "structure_files_scanned": meta.structure.files_scanned,
                    }
                )
            scopes[repo_key] = repo_report
            report.children.append(repo_key)

    for person in dataset.active_people():
        subset = dataset.for_person(person.key)
        key = f"person:{person.key}"
        scope = _scope("person", key, person.display_name, subset)
        report = _analyse(
            subset, scope, config, include_series=True, include_comparison=False
        )
        report.facts.update(
            {
                "emails": list(person.emails),
                "names": list(person.names),
                "github_login": person.github_login,
                "repos_touched": sorted({c.repo for c in subset.non_merge_commits}),
            }
        )
        scopes[key] = report

    headlines = derive_headlines(scopes, dataset)

    return {
        "schema_version": "1.0",
        "generated_at": dataset.collected_at.isoformat(),
        "org_label": org_label,
        "root_scope": org_scope.key,
        "scopes": {key: report.to_dict() for key, report in scopes.items()},
        "navigation": _navigation(dataset, scopes),
        "headlines": [h.to_dict() for h in headlines],
        "glossary": glossary_payload(),
        "collection": collection.to_dict(),
        "data_quality": data_quality(dataset, collection),
        "exclusions": {
            "by_reason": dict(dataset.excluded.by_reason),
            "lines_by_reason": dict(dataset.excluded.lines_by_reason),
            "total_lines_excluded": dataset.excluded.total_lines,
            "top_paths": [
                {"path": path, "lines": lines} for path, lines in dataset.excluded.top_paths
            ],
        },
        "thresholds": config.thresholds.to_dict(),
    }


#: Metrics worth comparing across two periods. Chosen because each one changes the
#: interpretation of the others: velocity without rework and test ratio is a
#: half-truth, and that is exactly the half-truth an AI-productivity case usually
#: rests on.
COMPARISON_METRICS: tuple[str, ...] = (
    "ai.detected_commit_share",
    "velocity.commits_total",
    "velocity.lines_added",
    "velocity.commit_size_p50",
    "quality.rework_rate",
    "quality.test_line_ratio",
    "quality.test_coupling_rate",
    "delivery.lead_time_p50",
    "delivery.deploy_frequency_per_week",
    "delivery.change_failure_rate",
    "process.review_coverage",
    "process.pr_size_p50",
    "temporal.after_hours_share",
    "people.active_contributors",
)


def _median_commit_date(dataset: Dataset):
    """The date with equal commit volume either side.

    Used as the default split point instead of the calendar midpoint, because a
    project that ramped up late would otherwise be compared against a nearly empty
    first half and every metric would look like it changed.
    """
    stamps = sorted(c.authored_at for c in dataset.non_merge_commits)
    if len(stamps) < 20:
        return None
    return stamps[len(stamps) // 2]


def _build_comparison(
    dataset: Dataset, scope: Scope, config: Config, split_at=None
) -> dict[str, Any] | None:
    """Compare the same metrics before and after a split point.

    Both halves are computed by the same code over filtered raw records, so the
    comparison is arithmetically sound rather than a difference of differently
    derived summaries.
    """
    split = split_at or _median_commit_date(dataset)
    if split is None:
        return None

    before = dataset.filter(until=split)
    after = dataset.filter(since=split)
    if len(before.non_merge_commits) < 10 or len(after.non_merge_commits) < 10:
        return None

    before_metrics, _ = compute_all(before, replace_scope(scope, "before"), config)
    after_metrics, _ = compute_all(after, replace_scope(scope, "after"), config)

    rows: list[dict[str, Any]] = []
    for metric_id in COMPARISON_METRICS:
        first = before_metrics.get(metric_id)
        second = after_metrics.get(metric_id)
        if first is None or second is None:
            continue
        change_pct = None
        change_points = None
        comparable = isinstance(first.value, (int, float)) and isinstance(
            second.value, (int, float)
        )
        if comparable:
            # A metric that is already a percentage must be compared in percentage
            # points. Reporting 0.2% -> 27.6% as "+13,700%" is arithmetically true
            # and completely useless to a reader; "+27.4 points" is the fact.
            if first.unit == "percent":
                change_points = round(second.value - first.value, 1)
            elif first.value:
                change_pct = round(100.0 * (second.value - first.value) / abs(first.value), 1)
        rows.append(
            {
                "metric_id": metric_id,
                "label": first.label,
                "direction": first.direction,
                "unit": first.unit,
                "before": first.value,
                "before_display": first.display,
                "after": second.value,
                "after_display": second.display,
                "change_pct": change_pct,
                "change_points": change_points,
                "confidence": first.confidence,
            }
        )

    return {
        "split_at": split.isoformat(),
        "split_reason": (
            "Split at the median commit date, so each half contains a similar amount of work. "
            "Pass --split-at to compare against a specific tool rollout date instead."
            if split_at is None
            else "Split at the date supplied on the command line."
        ),
        "before_label": f"Before {split.strftime('%d %b %Y')}",
        "after_label": f"From {split.strftime('%d %b %Y')}",
        "before_commits": len(before.non_merge_commits),
        "after_commits": len(after.non_merge_commits),
        "rows": rows,
        "caveat": (
            "A change here is a correlation across two time periods, not a cause. Team size, the "
            "kind of work, and the codebase itself all changed too. Treat this as the place to "
            "start asking, not as an answer."
        ),
    }


def replace_scope(scope: Scope, suffix: str) -> Scope:
    from dataclasses import replace as _replace

    return _replace(scope, key=f"{scope.key}#{suffix}")


def _scope(level: str, key: str, label: str, dataset: Dataset, repos: tuple[str, ...] = ()) -> Scope:
    first, last = dataset.date_range()
    return Scope(
        level=level,  # type: ignore[arg-type]
        key=key,
        label=label,
        since=first.isoformat() if first else None,
        until=last.isoformat() if last else None,
        repos=repos or tuple(sorted({c.repo for c in dataset.commits})),
    )


def _analyse(
    dataset: Dataset,
    scope: Scope,
    config: Config,
    include_series: bool = True,
    include_comparison: bool = True,
    split_at=None,
) -> ScopeReport:
    metrics, rework = compute_all(dataset, scope, config)
    report = ScopeReport(scope=scope, metrics=metrics)
    if include_series:
        report.series = build_series(dataset, rework)
        report.heatmap = hour_weekday_heatmap(dataset)
    if include_comparison:
        report.comparison = _build_comparison(dataset, scope, config, split_at)
    report.facts.update(_facts(dataset, rework))
    return report


def _facts(dataset: Dataset, rework: ReworkResult) -> dict[str, Any]:
    """Raw counts that sit above the metrics as context, not as findings."""
    commits = dataset.non_merge_commits
    first, last = dataset.date_range()
    return {
        "commits": len(commits),
        "merge_commits": len(dataset.commits) - len(commits),
        "pull_requests": len(dataset.pull_requests),
        "merged_pull_requests": len(dataset.merged_prs),
        "open_pull_requests": len(dataset.open_prs),
        "reviews": len(dataset.reviews),
        "branches": len(dataset.branches),
        "workflow_runs": len(dataset.workflow_runs),
        "contributors": len(dataset.active_people()),
        "repos": sorted({c.repo for c in commits}),
        "lines_added": sum(c.added for c in commits),
        "lines_removed": sum(c.removed for c in commits),
        "first_commit": first.isoformat() if first else None,
        "last_commit": last.isoformat() if last else None,
        "span_weeks": round(dataset.span_weeks(), 1),
        "rework_window_days": rework.window_days,
        "top_contributors": [
            {
                "key": key,
                "name": dataset.person_name(key),
                "commits": count,
                "lines": lines,
            }
            for key, count, lines in _contributor_table(dataset)[:25]
        ],
    }


def _contributor_table(dataset: Dataset) -> list[tuple[str, int, int]]:
    totals: dict[str, tuple[int, int]] = {}
    for commit in dataset.non_merge_commits:
        count, lines = totals.get(commit.author_key, (0, 0))
        totals[commit.author_key] = (count + 1, lines + commit.churn)
    rows = [(key, count, lines) for key, (count, lines) in totals.items()]
    rows.sort(key=lambda row: row[2], reverse=True)
    return rows


def _navigation(dataset: Dataset, scopes: dict[str, ScopeReport]) -> dict[str, Any]:
    return {
        "projects": [
            {
                "key": f"project:{project.name}",
                "label": project.name,
                "repos": [
                    {"key": f"repo:{name}", "label": name}
                    for name in project.repos
                    if f"repo:{name}" in scopes
                ],
            }
            for project in dataset.projects
        ],
        "people": [
            {
                "key": f"person:{person.key}",
                "label": person.display_name,
                "commits": scopes[f"person:{person.key}"].facts.get("commits", 0),
            }
            for person in dataset.active_people()
            if f"person:{person.key}" in scopes
        ],
    }


# --------------------------------------------------------------------------- #
# Headline selection
# --------------------------------------------------------------------------- #

#: Rules for turning metric values into findings. Each entry is
#: (metric_id, comparison, threshold, severity, title, action).
#: Encoded as data so the thresholds are inspectable and arguable, rather than
#: buried in prose the reader has to trust.
_RULES: tuple[tuple[str, str, float, str, str, str], ...] = (
    ("process.review_coverage", "<", 50.0, "critical",
     "Most changes reach production without a review",
     "Turn on branch protection requiring one approving review on the affected repositories. "
     "This is a settings change, not a process programme."),
    ("process.self_merge_share", ">", 60.0, "critical",
     "Authors are merging their own changes",
     "Require a non-author approval before merge. Until then, treat the review metrics in this "
     "report as describing intent rather than practice."),
    ("quality.test_line_ratio", "<", 8.0, "critical",
     "New code is arriving with almost no tests",
     "Agree a minimum test expectation for new work and make it visible in review. Start with the "
     "repositories named in the evidence rather than org-wide."),
    ("quality.rework_rate", ">", 25.0, "warning",
     "A quarter of new code is being rewritten within three weeks",
     "Look upstream at how work is specified before it starts. The named files show where the "
     "thrash is concentrated."),
    ("people.bus_factor", "<", 2.0, "warning",
     "Half the code sits with one person",
     "Pair a second engineer onto the files named in the evidence. This is a finite list, not an "
     "open-ended documentation project."),
    ("process.direct_push_share", ">", 25.0, "warning",
     "A quarter of releases bypassed pull requests entirely",
     "Enable branch protection on the default branch. Verify the named commits first — squash "
     "merges can produce this pattern legitimately."),
    ("delivery.stale_pr_share", ">", 40.0, "warning",
     "Most open changes have been abandoned",
     "Close what is not going to ship, so the queue reflects real work in progress."),
    ("quality.large_change_share", ">", 35.0, "warning",
     "A third of changes are too large to review properly",
     "Set an expectation for change size. Large changes are the mechanism by which review "
     "quietly stops working."),
    ("process.stale_branch_share", ">", 60.0, "info",
     "Most branches are abandoned",
     "Delete merged and dead branches. They keep old dependency versions reachable."),
    ("temporal.weekend_share", ">", 15.0, "warning",
     "Weekend work is a routine part of delivery",
     "Check this against the release calendar. If it aligns with deadlines, the schedule is the "
     "cause and the schedule is what should change."),
    ("ci.failure_rate", ">", 40.0, "warning",
     "Automated checks fail more often than they pass cleanly",
     "Stabilise or delete the flakiest workflows named in the evidence. A check nobody believes "
     "provides no protection."),
    ("ai.test_ratio_delta", "<", -8.0, "warning",
     "AI-assisted work is arriving with fewer tests than the rest",
     "This is a workflow gap rather than a tooling limit — these tools write tests well when "
     "asked. Add it to the team's prompt conventions."),
    ("quality.duplication_rate", ">", 15.0, "info",
     "A significant share of the codebase is copy-pasted",
     "Address the largest repeated blocks named in the evidence; every future fix currently has "
     "to be applied several times."),
)


def derive_headlines(scopes: dict[str, ScopeReport], dataset: Dataset) -> list[Headline]:
    """Select findings by rule, so the same data always yields the same headlines.

    Rules are applied at repository level, then at org level for anything not
    already reported, so a finding points at the narrowest scope where it is true
    and therefore at something someone can actually act on.
    """
    headlines: list[Headline] = []
    seen: set[tuple[str, str]] = set()

    ordered_keys = [k for k in scopes if k.startswith("repo:")] + [
        k for k in scopes if k.startswith("project:")
    ] + ["org:all"]

    for key in ordered_keys:
        report = scopes.get(key)
        if report is None:
            continue
        if report.facts.get("commits", 0) < 20:
            continue
        for metric_id, comparison, threshold, severity, title, action in _RULES:
            metric = report.metrics.get(metric_id)
            if metric is None or metric.value is None or not isinstance(metric.value, (int, float)):
                continue
            if metric_id in {m for m, _ in seen}:
                continue
            triggered = metric.value < threshold if comparison == "<" else metric.value > threshold
            if not triggered:
                continue
            seen.add((metric_id, key))
            headlines.append(
                Headline(
                    severity=severity,
                    title=title,
                    detail=_headline_detail(metric, report),
                    action=action,
                    metric_id=metric_id,
                    scope_key=key,
                    value_display=metric.display or str(metric.value),
                )
            )

    order = {"critical": 0, "warning": 1, "info": 2}
    headlines.sort(key=lambda h: (order.get(h.severity, 3), h.metric_id))
    return headlines[:10]


def _headline_detail(metric: Metric, report: ScopeReport) -> str:
    """One sentence a non-technical reader can act on, with the proof named.

    The scope is deliberately not repeated here — the dashboard already shows it
    as a chip next to the title, and repeating a long repository name at the
    start of every finding pushes the actual content off the first line.
    """
    first_sentence = metric.plain_english.split(". ")[0].rstrip(".")
    body = f"{first_sentence}. Here it is {metric.display}."
    if metric.exemplars:
        body += f" The strongest single piece of evidence: {metric.exemplars[0].headline}."
    return body


def data_quality(dataset: Dataset, collection: CollectionReport) -> dict[str, Any]:
    """What the collection could and could not see.

    Printed at the top of every export, because a reader who does not know the
    boundaries of the data cannot judge any number inside it.
    """
    truncated = [r.name for r in dataset.repos if r.pr_truncated]
    no_structure = [r.name for r in dataset.repos if not r.structure.files_scanned]
    no_ci = sorted({r.name for r in dataset.repos} - {r.repo for r in dataset.workflow_runs})
    no_reviews = [
        r.name
        for r in dataset.repos
        if dataset.for_repo(r.name).merged_prs
        and not any(pr.has_review for pr in dataset.for_repo(r.name).merged_prs)
    ]

    limits = [
        {
            "title": "AI involvement is a floor, never a measurement",
            "detail": (
                "Git records who committed a change, not who or what wrote each line. Every AI "
                "figure in this report counts only commits where a tool chose to leave a trace in "
                "the metadata, and every one of those traces can be switched off in a single "
                "setting. The true figure is higher by an unknown margin."
            ),
        },
        {
            "title": "Tool-native analytics cannot be backfilled",
            "detail": (
                "Cursor and Copilot report usage only from the date their telemetry was enabled. "
                "Usage before that point was never recorded anywhere and cannot be reconstructed. "
                "This is a hard limit of the data, not a gap in this tool."
            ),
        },
        {
            "title": "Lines of code measure volume, not value",
            "detail": (
                "A hard-won hundred-line fix and a thousand lines of boilerplate are "
                "indistinguishable here. Nothing in this report is a basis for comparing "
                "individuals' productivity, and the people metrics carry that warning explicitly."
            ),
        },
        {
            "title": "Several delivery metrics are proxies, and are labelled as such",
            "detail": (
                "With no deployment or incident system connected, release cadence is inferred from "
                "landings on the default branch, and change failure rate and recovery time are "
                "inferred from how commits are worded. Each of those metrics states this on its "
                "own evidence panel and carries reduced confidence."
            ),
        },
    ]

    return {
        "confidence_legend": {
            "high": "Directly counted from complete records. Recomputable by hand from the "
            "evidence shown.",
            "medium": "Counted from complete records, but resting on a defined convention — a "
            "threshold, a naming rule, or a time window — that is stated on the metric.",
            "low": "A proxy standing in for something this data cannot observe directly. Use for "
            "direction and conversation, not as a measurement.",
        },
        "tier_legend": {
            "measured": "Counted directly from git or GitHub records.",
            "proxy": "Derived from a stated convention that stands in for the real thing.",
            "inferred": "Read from optional signals that tools may or may not leave behind.",
        },
        "structural_limits": limits,
        "coverage": {
            "repos_collected": collection.repos_ok,
            "repos_failed": collection.repos_failed,
            "pull_requests_truncated_in": truncated,
            "structure_scan_missing_in": no_structure,
            "no_ci_data_in": no_ci,
            "no_review_records_in": no_reviews,
            "total_lines_excluded_as_generated": dataset.excluded.total_lines,
        },
        "native_analytics": (
            dataset.native.to_dict() if getattr(dataset, "native", None) is not None
            and not dataset.native.is_empty() else None
        ),
        "governance_note": (
            "This report breaks down to individual contributors. Published research and repeated "
            "industry experience both show that per-person delivery metrics change behaviour once "
            "people can see themselves ranked — including by suppressing the very AI traces this "
            "report depends on. Agree with HR and legal, before publishing, whether the audience "
            "is adoption tracking or performance management. The two need different access."
        ),
    }
