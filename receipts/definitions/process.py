"""Review and process definitions — the safety net, and whether it is used."""

from __future__ import annotations

from .base import CAVEAT_GENERATED, CAVEAT_PR_WINDOW, Definition

DEFS: tuple[Definition, ...] = (
    Definition(
        id="process.review_coverage",
        label="Share of merged changes with a recorded review",
        unit="percent",
        family="process",
        tier="measured",
        direction="higher_is_better",
        confidence="high",
        plain_english=(
            "Of the changes that went into the product through a pull request, how many had at least "
            "one colleague formally look at them and record an opinion."
        ),
        why_it_matters=(
            "Review is the main defect-catching and knowledge-sharing mechanism most teams have. If "
            "coverage is low then a fast delivery time is not efficiency — it is an unguarded path to "
            "production, and every other process number here should be read in that light."
        ),
        how_to_read=(
            "Above 90% is the expectation for shared code. Near zero means the pull request process "
            "exists on paper only. This is the metric to check before believing any good news in the "
            "delivery family."
        ),
        formula="{reviewed} merged pull requests with a review / {merged} merged = {value}%",
        assumptions=(
            "Only GitHub review records count. Approval given in a plain comment, over chat, or in "
            "person is invisible, so a team with a different review habit will score unfairly low — "
            "verify against the listed examples before treating a low number as a finding.",
        ),
        caveats=(CAVEAT_PR_WINDOW,),
    ),
    Definition(
        id="process.self_merge_share",
        label="Share of changes merged by their own author",
        unit="percent",
        family="process",
        tier="measured",
        direction="lower_is_better",
        confidence="high",
        plain_english=(
            "How often the person who wrote a change was also the person who pressed the button to put "
            "it into the product, with nobody else involved in between."
        ),
        why_it_matters=(
            "Self-merging is the specific mechanism by which a review policy quietly stops applying. It "
            "is also the first control weakness an auditor asks about in regulated work, and the easiest "
            "to fix — it is a branch-protection setting."
        ),
        how_to_read=(
            "Some self-merging is fine on small internal tools. Consistently high values on a "
            "customer-facing codebase is a governance finding, not a style preference."
        ),
        formula="{self_merged} pull requests merged by their author / {merged} merged = {value}%",
        caveats=(
            CAVEAT_PR_WINDOW,
            "A change properly reviewed and approved by a colleague and then merged by its author "
            "still counts here. Read this next to review coverage rather than alone.",
        ),
    ),
    Definition(
        id="process.pr_size_p50",
        label="Median change size",
        unit="lines",
        family="process",
        tier="measured",
        direction="lower_is_better",
        confidence="high",
        plain_english="The size of a typical proposed change, counting lines added and removed together.",
        why_it_matters=(
            "Size is the strongest single predictor of whether a review will find anything. Small "
            "changes get real scrutiny; large ones get approved."
        ),
        how_to_read="Under 200 lines is reviewable. Over 500 means review quality is compromised.",
        formula="median(additions + deletions) over {n} pull requests = {value} lines",
        caveats=(CAVEAT_PR_WINDOW, CAVEAT_GENERATED),
    ),
    Definition(
        id="process.reviewer_load_top_share",
        label="Share of reviews done by one person",
        unit="percent",
        family="process",
        tier="measured",
        direction="lower_is_better",
        confidence="high",
        also_known_as=("reviewer load imbalance", "review bottleneck"),
        plain_english=(
            "Of all the reviews recorded, this share was done by a single person — the one doing the "
            "most reviewing."
        ),
        why_it_matters=(
            "A single overloaded reviewer is both a delivery bottleneck and a burnout risk, and the "
            "cost is invisible in every other metric because their own output looks low while they "
            "unblock everyone else. This is the number that makes that work visible."
        ),
        how_to_read=(
            "On a team of five, anything above 50% means one person is carrying review. Combine with "
            "the review-wait metric: if both are high, that one person is the constraint on the whole "
            "team's delivery."
        ),
        formula="{top_reviews} reviews by {top_reviewer} / {total_reviews} reviews = {value}%",
        caveats=(
            CAVEAT_PR_WINDOW,
            "Counts review events, not review effort. A one-word approval and a detailed critique "
            "count the same.",
        ),
    ),
    Definition(
        id="process.direct_push_share",
        label="Share of work that bypassed pull requests",
        unit="percent",
        family="process",
        tier="proxy",
        direction="lower_is_better",
        confidence="medium",
        plain_english=(
            "How much work reached the main branch without going through the pull request process at "
            "all — pushed straight onto the branch the product is built from."
        ),
        why_it_matters=(
            "Work that bypasses pull requests is invisible to every review, approval and audit control "
            "the organisation believes it has. This metric measures the size of that blind spot, which "
            "means it also bounds how much the review metrics above can be trusted."
        ),
        how_to_read=(
            "Near zero is the goal, and branch protection is what achieves it. A high value means the "
            "review numbers describe only part of what is actually shipping."
        ),
        formula="{direct} landings on {branch} not traceable to a pull request / {landings} = {value}%",
        assumptions=(
            "A landing is credited to a pull request when its commit appears in that pull request's "
            "commit list, or when a merge commit references the pull request number.",
        ),
        caveats=(
            CAVEAT_PR_WINDOW,
            "Squash merges rewrite commit hashes, which can make properly reviewed work look like a "
            "direct push. Check the named examples before acting on a high figure.",
        ),
    ),
    Definition(
        id="process.stale_branch_share",
        label="Share of branches abandoned over 90 days",
        unit="percent",
        family="process",
        tier="measured",
        direction="lower_is_better",
        confidence="high",
        plain_english=(
            "How many of the parallel lines of work in this repository have had no activity for more "
            "than three months. In practice: work that was started and neither finished nor cleaned up."
        ),
        why_it_matters=(
            "Each stale branch is unfinished work somebody was paid for that delivered nothing. In "
            "volume it is also a security concern, because old branches keep old vulnerable "
            "dependencies — and occasionally old credentials — alive and reachable."
        ),
        how_to_read=(
            "Under 20% is tidy. Over half means nobody is cleaning up, and the total branch count stops "
            "being a useful signal of how much parallel work is happening."
        ),
        formula="{stale} branches idle over 90 days / {total} branches = {value}%",
        caveats=(
            "Long-lived release and environment branches are legitimately old and count as stale unless "
            "excluded in configuration. Check the named list before reporting this.",
        ),
    ),
    Definition(
        id="process.branch_count",
        label="Branches",
        unit="count",
        family="process",
        tier="measured",
        direction="neutral",
        confidence="high",
        plain_english=(
            "A branch is a parallel copy of the code where somebody works without disturbing everyone "
            "else. This is how many exist right now."
        ),
        why_it_matters=(
            "Branch count is a rough measure of how much work is in flight simultaneously, and of how "
            "much housekeeping is being neglected. Both matter for merge pain."
        ),
        how_to_read=(
            "Read it together with the stale share. Fifty branches of which forty are stale is a "
            "cleanup problem; fifty active branches on a ten-person team is a coordination problem."
        ),
        formula="count(branches on the remote at collection time) = {value}",
    ),
)
