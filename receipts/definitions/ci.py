"""Build and pipeline definitions — the team's fastest feedback loop."""

from __future__ import annotations

from .base import Definition

CAVEAT_CI_WINDOW = (
    "Workflow runs are fetched newest-first up to the configured page limit, so this describes recent "
    "pipeline behaviour rather than full history. The sample figures state exactly how many runs "
    "were read."
)

CAVEAT_CI_OPTIONAL = (
    "Only visible when the repository uses GitHub Actions. A team using Jenkins, GitLab CI, Azure "
    "Pipelines or CircleCI will show nothing here, which is a gap in this tool rather than a finding "
    "about the team."
)

DEFS: tuple[Definition, ...] = (
    Definition(
        id="ci.failure_rate",
        label="Share of automated checks that failed",
        unit="percent",
        family="ci",
        tier="measured",
        direction="lower_is_better",
        confidence="high",
        also_known_as=("build failure rate", "red build rate"),
        plain_english=(
            "Every time someone proposes a change, an automated set of checks runs against it. This is "
            "the share of those runs that failed."
        ),
        why_it_matters=(
            "A build that frequently fails stops being a signal. Teams learn to ignore it, re-run it, "
            "or merge past it — at which point the organisation is paying for a safety net that nobody "
            "trusts and that catches nothing."
        ),
        how_to_read=(
            "Ten to twenty percent is healthy: the checks are catching real problems. Above 40% "
            "usually means flaky tests rather than bad code, and the fix is to stabilise the tests. "
            "Near zero can mean the checks are too shallow to fail."
        ),
        formula="{failed} failed runs / {n} completed runs = {value}%",
        caveats=(CAVEAT_CI_WINDOW, CAVEAT_CI_OPTIONAL),
    ),
    Definition(
        id="ci.duration_p50_minutes",
        label="Median time for automated checks to finish",
        unit="minutes",
        family="ci",
        tier="measured",
        direction="lower_is_better",
        confidence="high",
        plain_english=(
            "How long a developer typically waits for the automated checks to finish before they know "
            "whether their change is safe."
        ),
        why_it_matters=(
            "This wait is paid on every single change, by every developer, several times a day. It is "
            "the highest-leverage number in this report for improving day-to-day productivity, because "
            "halving it compounds across every change the team will ever make."
        ),
        how_to_read=(
            "Under 10 minutes keeps people in flow. Beyond 30 minutes developers context-switch away "
            "and lose the thread, so the real cost is far higher than the clock time suggests."
        ),
        formula="median(run duration) over {n} completed runs = {value} minutes",
        caveats=(
            CAVEAT_CI_WINDOW,
            CAVEAT_CI_OPTIONAL,
            "Includes time spent queued waiting for a runner, which is what the developer actually "
            "experiences but is not the same as the pipeline's own execution time.",
        ),
    ),
    Definition(
        id="ci.runs_per_week",
        label="Automated check runs per week",
        unit="count",
        family="ci",
        tier="measured",
        direction="neutral",
        confidence="high",
        plain_english=(
            "How many times per week the automated checks were triggered. Each run is one occasion "
            "where the tests, build and quality gates were exercised against somebody's change."
        ),
        why_it_matters=(
            "It shows whether automation is actually in the team's path or bolted on the side. It is "
            "also the multiplier on pipeline duration and cost: a slow pipeline run twice a week is a "
            "nuisance, run two hundred times a week it is a budget line."
        ),
        how_to_read=(
            "Should be at least as high as the number of changes landing. Much lower means checks are "
            "not running on every change."
        ),
        formula="{n} runs over {weeks} weeks = {value} per week",
        caveats=(CAVEAT_CI_WINDOW, CAVEAT_CI_OPTIONAL),
    ),
)
