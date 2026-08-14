"""Output and activity definitions — volume, cadence, and the kind of work done."""

from __future__ import annotations

from .base import (
    CAVEAT_GENERATED,
    CAVEAT_HISTORY_REWRITE,
    CAVEAT_LOC_NOT_VALUE,
    CAVEAT_SQUASH,
    Definition,
)

DEFS: tuple[Definition, ...] = (
    Definition(
        id="velocity.commits_total",
        label="Commits",
        unit="commits",
        family="velocity",
        tier="measured",
        direction="neutral",
        confidence="high",
        plain_english=(
            "A commit is one saved checkpoint of work, like a numbered draft of a document. This is "
            "how many such checkpoints were recorded in the period."
        ),
        why_it_matters=(
            "It is the raw pulse of activity and the denominator for most percentages on this page. "
            "On its own it says nothing at all about value delivered."
        ),
        how_to_read=(
            "Use it for shape and trend, never as a target. Teams differ tenfold in how finely they "
            "slice their work, and both extremes can be perfectly healthy."
        ),
        formula="count(commits in scope, merge commits excluded) = {value}",
        assumptions=(
            "Merge commits are excluded, because they restate the line changes of the commits they "
            "bring in and would double-count every line.",
        ),
        caveats=(CAVEAT_SQUASH, CAVEAT_HISTORY_REWRITE),
    ),
    Definition(
        id="velocity.lines_added",
        label="Lines of code added",
        unit="lines",
        family="velocity",
        tier="measured",
        direction="neutral",
        confidence="high",
        also_known_as=("LOC added", "additions"),
        plain_english=(
            "How many individual lines of code were written in the period, after removing "
            "machine-generated and third-party files that nobody actually typed."
        ),
        why_it_matters=(
            "It gives a sense of scale — a thousand-line month and a hundred-thousand-line month are "
            "very different situations — and it is the denominator for the test ratio and the AI "
            "line share."
        ),
        how_to_read=(
            "Treat large spikes as questions rather than achievements. The usual explanations are an "
            "initial code import, a dependency upgrade, or a file type the exclusion rules missed."
        ),
        formula="sum(added lines over {files} counted files) = {value}",
        caveats=(CAVEAT_GENERATED, CAVEAT_LOC_NOT_VALUE),
    ),
    Definition(
        id="velocity.lines_removed",
        label="Lines of code removed",
        unit="lines",
        family="velocity",
        tier="measured",
        direction="neutral",
        confidence="high",
        plain_english=(
            "How many lines of code were deleted during the period. Deleting code is a normal and "
            "usually welcome part of the work: it happens when something is replaced by a simpler "
            "version, when a feature is retired, or when a mistake is undone."
        ),
        why_it_matters=(
            "Deletion is usually a good sign: it means simplification and cleanup are happening "
            "rather than only accumulation. A codebase that only ever grows steadily gets harder and "
            "more expensive to change."
        ),
        how_to_read=(
            "Compare against lines added. Roughly balanced means the team is reworking what exists; "
            "heavily additive means new construction."
        ),
        formula="sum(removed lines over {files} counted files) = {value}",
        caveats=(CAVEAT_GENERATED, CAVEAT_LOC_NOT_VALUE),
    ),
    Definition(
        id="velocity.net_lines",
        label="Net change in codebase size",
        unit="lines",
        family="velocity",
        tier="measured",
        direction="neutral",
        confidence="high",
        plain_english=(
            "Lines added minus lines removed — how much bigger or smaller the codebase got overall."
        ),
        why_it_matters=(
            "Size is the main driver of long-term maintenance cost. Watching net growth against "
            "delivered features tells you whether the team is building capability or accumulating bulk."
        ),
        how_to_read=(
            "Steady modest growth is normal for an active product. A negative figure during an active "
            "period is usually a successful cleanup and worth celebrating rather than questioning."
        ),
        formula="{added} added - {removed} removed = {value} net lines",
        caveats=(CAVEAT_GENERATED, CAVEAT_LOC_NOT_VALUE),
    ),
    Definition(
        id="velocity.active_days_per_week",
        label="Days per week with any activity",
        unit="count",
        family="velocity",
        tier="measured",
        direction="neutral",
        confidence="high",
        plain_english=(
            "On how many days in a typical week does anyone save work to this codebase. It separates "
            "steady daily progress from occasional bursts."
        ),
        why_it_matters=(
            "A steady cadence usually indicates well-understood work flowing smoothly. Long silences "
            "followed by bursts normally mean work is blocked elsewhere, or being done privately on a "
            "branch and landed in one go."
        ),
        how_to_read=(
            "Four to five is normal for an actively staffed team. One or two means the project is in "
            "maintenance, or a single person is carrying it."
        ),
        formula="{active_days} distinct active days / {weeks} weeks = {value} days per week",
        caveats=(CAVEAT_HISTORY_REWRITE,),
    ),
    Definition(
        id="velocity.commit_size_p50",
        label="Median commit size",
        unit="lines",
        family="velocity",
        tier="measured",
        direction="neutral",
        confidence="high",
        plain_english=(
            "The size of a typical saved checkpoint, counting lines added and removed together."
        ),
        why_it_matters=(
            "Small commits are easier to review, easier to undo, and far easier to understand a year "
            "later when something breaks. Very large commits cannot be reviewed meaningfully at all."
        ),
        how_to_read=(
            "Tens of lines is comfortable. Hundreds means changes are hard to review. A sudden rise "
            "alongside rising AI adoption is worth investigating rather than celebrating."
        ),
        formula="median(added + removed per commit) over {n} commits = {value} lines",
        caveats=(CAVEAT_GENERATED, CAVEAT_SQUASH),
    ),
    Definition(
        id="velocity.lines_per_active_day",
        label="Lines changed per active day",
        unit="lines",
        family="velocity",
        tier="measured",
        direction="neutral",
        confidence="high",
        plain_english=(
            "On the days when work actually happened, how many lines of code changed on average."
        ),
        why_it_matters=(
            "It normalises output for how many days the team was actually engaged, which makes two "
            "periods comparable even when one contains holidays or a hiring gap."
        ),
        how_to_read=(
            "Only meaningful compared against the same codebase's own history. A step change that "
            "coincides with a tool rollout is the pattern worth examining."
        ),
        formula="{lines} lines changed / {active_days} active days = {value} lines per active day",
        caveats=(CAVEAT_GENERATED, CAVEAT_LOC_NOT_VALUE),
    ),
    Definition(
        id="velocity.feature_work_share",
        label="Share of work that is new capability",
        unit="percent",
        family="velocity",
        tier="proxy",
        direction="neutral",
        confidence="medium",
        also_known_as=("work composition", "investment mix", "feature vs maintenance"),
        plain_english=(
            "Developers usually label what a change is for — new capability, a bug fix, a cleanup, or "
            "routine maintenance. This is the share of work labelled as new capability."
        ),
        why_it_matters=(
            "This is the closest available answer to 'what are we actually spending engineering on?'. "
            "A quarter where most effort went to fixes and cleanup rather than new capability explains "
            "a missed roadmap far better than any velocity chart."
        ),
        how_to_read=(
            "There is no correct number. Around half on new capability is common for a growing "
            "product; much lower means the team is absorbed by maintenance. Look for the trend, and "
            "check the coverage figure — this only works where teams label their commits."
        ),
        formula="{feature} feature commits / {classified} classified commits = {value}%",
        assumptions=(
            "Classification reads conventional-commit prefixes (feat, fix, refactor, chore, docs, "
            "test, perf, ci, build, style) and falls back to keyword matching on the subject line.",
        ),
        caveats=(
            "Only commits that follow a recognisable convention can be classified. The coverage "
            "figure on this metric states what share of commits it could read at all — if that is "
            "low, the percentage describes a minority of the work.",
            "Labels are self-reported. A change labelled 'refactor' that adds a feature is counted "
            "as a refactor.",
        ),
    ),
    Definition(
        id="velocity.trivial_commit_share",
        label="Share of commits that are trivial",
        unit="percent",
        family="velocity",
        tier="proxy",
        direction="neutral",
        confidence="medium",
        plain_english=(
            "The share of saved checkpoints that changed almost nothing — fewer than five lines, or "
            "only configuration and formatting."
        ),
        why_it_matters=(
            "It stops commit counts being read as productivity. If a large share of a team's commits "
            "are one-line tweaks, then a rising commit count is a change in habit, not in output."
        ),
        how_to_read=(
            "Twenty to thirty percent is normal, since real work includes small corrections. Much "
            "higher means commit counts are not a usable measure of anything for this team."
        ),
        formula="{trivial} commits under {threshold} lines / {n} commits = {value}%",
        caveats=(
            "A one-line change can be the most important fix of the quarter. This measures size, "
            "which is not the same as significance.",
            CAVEAT_GENERATED,
        ),
    ),
)
