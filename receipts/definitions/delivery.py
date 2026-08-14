"""Delivery-flow definitions — the DORA family, plus the honest proxies."""

from __future__ import annotations

from .base import (
    CAVEAT_DEPLOY_PROXY,
    CAVEAT_PR_WINDOW,
    Definition,
)

DEFS: tuple[Definition, ...] = (
    Definition(
        id="delivery.lead_time_p50",
        label="Median time from ready to shipped",
        unit="hours",
        family="delivery",
        tier="measured",
        direction="lower_is_better",
        confidence="high",
        also_known_as=("lead time for changes", "cycle time", "DORA lead time"),
        plain_english=(
            "Once a developer says 'my change is ready', this is how long it typically waits before "
            "it becomes part of the product. Half of all changes are faster than this, half slower."
        ),
        why_it_matters=(
            "This is the clearest single measure of how responsive engineering is to a request. A "
            "commitment made to a customer on Monday can only ship as fast as this number allows, "
            "and a long wait almost always means people are blocked on each other rather than working."
        ),
        how_to_read=(
            "Under a day is strong. Several days means review has become a bottleneck. But a figure "
            "measured in minutes is also a warning, not a win: it usually means nobody is reviewing. "
            "Always read this next to review coverage."
        ),
        formula="median(merged_at - created_at) over {n} merged pull requests = {value} hours",
        assumptions=(
            "A pull request counts as 'ready' the moment it is opened. Teams that open drafts early "
            "to share progress will look slower here than they really are.",
        ),
        caveats=(CAVEAT_PR_WINDOW,),
    ),
    Definition(
        id="delivery.lead_time_p90",
        label="Slowest tenth of changes take at least",
        unit="hours",
        family="delivery",
        tier="measured",
        direction="lower_is_better",
        confidence="high",
        also_known_as=("p90 lead time", "tail latency"),
        plain_english=(
            "Nine out of ten changes reach the product faster than this. The remaining one in ten "
            "takes at least this long. It describes the bad weeks rather than the typical day."
        ),
        why_it_matters=(
            "Teams get judged on their worst delivery, not their median. This is the number a "
            "stakeholder remembers when something 'took forever', and it is where unclear ownership "
            "and stalled reviews actually show up."
        ),
        how_to_read=(
            "Compare it against the median. If the slowest tenth takes ten times the median, the "
            "process is unpredictable even when the average looks healthy — and unpredictability is "
            "harder to plan around than slowness."
        ),
        formula="90th percentile(merged_at - created_at) over {n} merged pull requests = {value} hours",
        caveats=(CAVEAT_PR_WINDOW,),
    ),
    Definition(
        id="delivery.time_to_first_review_p50",
        label="Median wait for the first human review",
        unit="hours",
        family="delivery",
        tier="measured",
        direction="lower_is_better",
        confidence="high",
        also_known_as=("review latency", "pickup time"),
        plain_english=(
            "How long a finished change sits untouched before a colleague looks at it. This is pure "
            "waiting: the work is complete, and nothing is happening to it."
        ),
        why_it_matters=(
            "This is usually the largest single removable delay in software delivery, and fixing it "
            "costs nothing but attention. It is also the part of the wait developers find most "
            "demoralising, precisely because the work is finished and idle."
        ),
        how_to_read=(
            "Under four working hours is healthy. Over a day means reviewing is nobody's priority. "
            "'Not available' means no reviews were recorded at all — which is itself the finding, "
            "and a more serious one than a slow number."
        ),
        formula="median(first_review_at - created_at) over {n} reviewed pull requests = {value} hours",
        assumptions=(
            "Only reviews recorded through GitHub's review feature count. Approval given in a plain "
            "comment, over chat, or in person is invisible to this metric.",
        ),
        caveats=(CAVEAT_PR_WINDOW,),
    ),
    Definition(
        id="delivery.deploy_frequency_per_week",
        label="Releases to the main branch per week",
        unit="count",
        family="delivery",
        tier="proxy",
        direction="higher_is_better",
        confidence="medium",
        also_known_as=("deployment frequency", "release cadence"),
        plain_english=(
            "How many separate times each week finished work lands on the branch the product is "
            "built from. Roughly: how often this team ships."
        ),
        why_it_matters=(
            "Shipping in small, frequent pieces is the most consistently reproduced predictor of "
            "both speed and stability in the research literature. Rare large releases concentrate "
            "risk into stressful events that people learn to fear and therefore delay further."
        ),
        how_to_read=(
            "Daily or better is elite. Weekly is solid. Less than monthly usually means releasing is "
            "a manual event rather than a routine one."
        ),
        formula="{landings} landings on {branch} over {weeks} weeks = {value} per week",
        assumptions=(
            "Each merge or direct push to the default branch counts as one landing, because no "
            "deployment system is connected to this tool.",
        ),
        caveats=(CAVEAT_DEPLOY_PROXY,),
    ),
    Definition(
        id="delivery.change_failure_rate",
        label="Share of changes that needed a fix or revert",
        unit="percent",
        family="delivery",
        tier="proxy",
        direction="lower_is_better",
        confidence="low",
        also_known_as=("change failure rate", "CFR"),
        plain_english=(
            "Out of every hundred changes that shipped, roughly how many had to be undone or "
            "urgently patched afterwards."
        ),
        why_it_matters=(
            "Speed only counts if the work stays shipped. A rising value means the team is paying "
            "for its velocity in rework, and that bill usually lands on whoever is on call."
        ),
        how_to_read=(
            "Under 15% is the industry's 'good' band. Treat the exact figure with real caution: it "
            "is inferred from how people word their commits, so a team that never writes 'fix' will "
            "look artificially healthy and a disciplined team will look worse than it is."
        ),
        formula="{failures} remediation commits / {landings} landings = {value}%",
        assumptions=(
            "A commit counts as remediation when git records it as a revert, or when its subject "
            "line opens with a hotfix or revert marker.",
        ),
        caveats=(
            "This reads commit messages, not incidents. It is a conversation starter, not a "
            "reliability measurement. Connecting an incident tracker is what turns it into one.",
            "A team that writes 'fix:' on ordinary small corrections scores worse than a team that "
            "writes nothing at all, which is the opposite of the truth.",
        ),
    ),
    Definition(
        id="delivery.mttr_hours",
        label="Median time to repair a reverted change",
        unit="hours",
        family="delivery",
        tier="proxy",
        direction="lower_is_better",
        confidence="low",
        also_known_as=("MTTR", "time to restore service"),
        plain_english=(
            "When something had to be undone, this is how long the broken version stayed in place "
            "before the correction landed."
        ),
        why_it_matters=(
            "Everything breaks eventually; what separates teams is how fast they recover. Short "
            "recovery means problems get contained before customers accumulate."
        ),
        how_to_read=(
            "Under an hour is elite. Over a day suggests either detection or the release path is "
            "slow. Check the sample size first — most repositories have only a handful of events, "
            "so one outlier moves this a long way."
        ),
        formula="median(revert_time - original_commit_time) over {n} revert pairs = {value} hours",
        assumptions=(
            "Only reverts where git recorded the original commit hash can be paired and timed.",
        ),
        caveats=(
            "Measures time to revert in source control, not time to restore service for customers. "
            "Those two differ by however long the release path takes.",
            "Usually computed over very few events, so read it as an anecdote with a number attached.",
        ),
    ),
    Definition(
        id="delivery.wip_open_prs",
        label="Changes currently waiting",
        unit="pull_requests",
        family="delivery",
        tier="measured",
        direction="lower_is_better",
        confidence="high",
        also_known_as=("work in progress", "WIP", "open PR queue"),
        plain_english=(
            "How many finished-but-not-yet-shipped changes are sitting open right now, waiting for "
            "review or a decision."
        ),
        why_it_matters=(
            "This is inventory. Every open change is effort already spent that has not yet produced "
            "any value, and it decays: the longer it waits, the more it conflicts with other work "
            "and the more expensive it becomes to finish."
        ),
        how_to_read=(
            "Roughly one open change per active developer is normal. Several times that means the "
            "team is starting faster than it can finish, and adding more work will not help."
        ),
        formula="count(pull requests open at collection time) = {value}",
        caveats=(CAVEAT_PR_WINDOW,),
    ),
    Definition(
        id="delivery.stale_pr_share",
        label="Share of open changes stalled over 30 days",
        unit="percent",
        family="delivery",
        tier="measured",
        direction="lower_is_better",
        confidence="high",
        plain_english=(
            "Of the changes currently waiting, how many have had no activity at all for more than a "
            "month. In practice, work that was finished and then quietly forgotten."
        ),
        why_it_matters=(
            "Each one is fully paid-for engineering effort delivering nothing. They also mislead "
            "planning, because the work looks 'in progress' when it is actually abandoned."
        ),
        how_to_read=(
            "Under 10% is normal churn. Above a third means the review queue is not being worked, "
            "and the honest move is to close them rather than let them imply progress."
        ),
        formula="{stale} open pull requests idle over 30 days / {open} open = {value}%",
        caveats=(CAVEAT_PR_WINDOW,),
    ),
)
