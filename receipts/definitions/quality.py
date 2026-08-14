"""Code-health definitions — rework, tests, structure, duplication, hotspots."""

from __future__ import annotations

from .base import (
    CAVEAT_GENERATED,
    CAVEAT_NO_AST,
    CAVEAT_PR_WINDOW,
    Definition,
)

DEFS: tuple[Definition, ...] = (
    Definition(
        id="quality.rework_rate",
        label="Rework rate: new code rewritten within 21 days",
        unit="percent",
        family="quality",
        tier="proxy",
        direction="lower_is_better",
        confidence="medium",
        also_known_as=("churn rate", "code churn", "rework", "thrash"),
        plain_english=(
            "Of all the code written in this period, this share was changed again or deleted within "
            "three weeks of being written. Put plainly: work that did not stay put. Getting a "
            "requirement wrong and then correcting it lands here."
        ),
        why_it_matters=(
            "This is the closest thing available to a measure of wasted effort. Every point of rework "
            "is engineering time spent twice on the same outcome. It is also usually caused upstream — "
            "unclear requirements, missing review, changing minds — rather than by careless coding, "
            "which makes it a management lever rather than a developer scorecard."
        ),
        how_to_read=(
            "Under 15% is normal and healthy; some rework always happens and a codebase with none is "
            "probably not being maintained. Sustained above roughly 25% signals that work is starting "
            "before it is properly understood. A step up immediately after a tool rollout or a team "
            "change is the specific pattern worth investigating."
        ),
        formula=(
            "{reworked_lines} lines rewritten within {window_days} days / {added_lines} lines added "
            "= {value}%"
        ),
        assumptions=(
            "A file touched again within 21 days is treated as rework in proportion to the lines "
            "changed on the second visit. This is file-level attribution, not line-level blame, which "
            "is the practical trade-off that keeps this affordable over years of history.",
            "The 21-day window follows the convention used in the published code-churn research. It "
            "is a considered judgement, not a law of nature, and is configurable.",
        ),
        caveats=(
            "Legitimate iteration also lands here. A feature built across several days of successive "
            "commits looks like rework even though it is ordinary progress.",
            CAVEAT_GENERATED,
        ),
    ),
    Definition(
        id="quality.test_line_ratio",
        label="Share of new code that is tests",
        unit="percent",
        family="quality",
        tier="proxy",
        direction="higher_is_better",
        confidence="medium",
        also_known_as=("test-to-code ratio", "test coverage proxy"),
        plain_english=(
            "Of every hundred lines of code written, how many were automated tests — code whose only "
            "job is to check that the rest of the code still works."
        ),
        why_it_matters=(
            "Tests are how a team keeps moving quickly without breaking what already works. If output "
            "rises while this ratio falls, the team is borrowing speed from future stability, and that "
            "debt is repaid as production incidents at the least convenient moment."
        ),
        how_to_read=(
            "Twenty to forty percent is typical for a well-tested service. Near zero on a codebase "
            "that is actively changing is the strongest early warning signal in this whole report."
        ),
        formula="{test_lines} lines in test files / {total_lines} total lines added = {value}%",
        assumptions=(
            "A file counts as a test when its path matches a test directory or a test/spec naming "
            "convention. Language-specific layouts are configured in config/path_rules.yaml.",
        ),
        caveats=(
            "This counts the volume of test code, not whether the tests are any good or what they "
            "actually exercise. A thousand lines of shallow tests score better than a hundred "
            "excellent ones.",
            CAVEAT_GENERATED,
        ),
    ),
    Definition(
        id="quality.test_coupling_rate",
        label="Share of code changes that updated tests too",
        unit="percent",
        family="quality",
        tier="proxy",
        direction="higher_is_better",
        confidence="medium",
        plain_english=(
            "When a developer changed real product code, how often did they change a test in the same "
            "checkpoint. It measures whether testing happens alongside the work or gets deferred."
        ),
        why_it_matters=(
            "A team can have a healthy overall test ratio while still shipping most individual changes "
            "untested, if tests arrive in occasional big batches. This catches that pattern, which the "
            "overall ratio hides."
        ),
        how_to_read=(
            "Above 40% is a strong habit. Below 15% means tests are an afterthought, regardless of "
            "what the total test ratio says."
        ),
        formula="{coupled} commits touching both code and tests / {code_commits} code commits = {value}%",
        caveats=(
            "Not every code change needs a test change — a rename or a config tweak legitimately does "
            "not. This will therefore never reach 100%, and should not.",
            CAVEAT_GENERATED,
        ),
    ),
    Definition(
        id="quality.hotspot_concentration",
        label="Share of all changes landing in the busiest 10 files",
        unit="percent",
        family="quality",
        tier="measured",
        direction="lower_is_better",
        confidence="high",
        also_known_as=("hotspots", "change concentration"),
        plain_english=(
            "Out of all the editing that happened, this share happened inside just ten files. It shows "
            "whether work is spread across the codebase or piling up in a few crowded places."
        ),
        why_it_matters=(
            "Files that every change touches are where merge conflicts, regressions and onboarding "
            "pain concentrate. They are also the highest-return refactoring targets in the codebase, "
            "because one well-chosen split relieves pressure on every future change."
        ),
        how_to_read=(
            "Under 20% means change is well distributed. Over 40% means a handful of files are acting "
            "as a bottleneck for the whole team. The named files are listed underneath as evidence, so "
            "this metric comes with its own to-do list."
        ),
        formula="changes in top {top_n} files ({top_changes}) / all file changes ({all_changes}) = {value}%",
        caveats=(CAVEAT_GENERATED,),
    ),
    Definition(
        id="quality.large_change_share",
        label="Share of changes too large to review properly",
        unit="percent",
        family="quality",
        tier="proxy",
        direction="lower_is_better",
        confidence="medium",
        plain_english=(
            "The share of proposed changes bigger than 400 lines — the size past which review research "
            "consistently shows reviewers stop finding defects and start skimming."
        ),
        why_it_matters=(
            "A large change that gets approved has not really been reviewed. This measures how much of "
            "the review process is ceremony, which matters most precisely when delivery is fastest."
        ),
        how_to_read=(
            "Under 20% is healthy. A high value combined with a very fast median merge time is strong "
            "evidence that changes are being waved through rather than examined."
        ),
        formula="{large} pull requests over {threshold} lines / {n} pull requests = {value}%",
        assumptions=(
            "The 400-line threshold comes from published code-review research; it is a convention "
            "rather than a property of your codebase.",
        ),
        caveats=(CAVEAT_PR_WINDOW, CAVEAT_GENERATED),
    ),
    Definition(
        id="quality.long_function_share",
        label="Share of functions long enough to be hard to follow",
        unit="percent",
        family="quality",
        tier="proxy",
        direction="lower_is_better",
        confidence="medium",
        also_known_as=("function length", "complexity proxy"),
        plain_english=(
            "Code is organised into functions — named blocks that each do one job. This is the share of "
            "them longer than 60 lines, which is roughly the point where a reader can no longer hold "
            "the whole thing in their head at once."
        ),
        why_it_matters=(
            "Long functions are where bugs hide and where new joiners stall. They are also the most "
            "commonly reported side effect of generated code, since a tool asked for a working solution "
            "will happily produce one long block rather than several well-named small ones."
        ),
        how_to_read=(
            "Under 10% is tidy. Over 25% means the codebase is structurally difficult to work in, and "
            "onboarding time will reflect that. Watch the trend more than the level."
        ),
        formula="{long} functions over {threshold} lines / {n} functions found = {value}%",
        caveats=(
            CAVEAT_NO_AST,
            "Some languages and frameworks legitimately produce long declarative blocks — "
            "configuration, schema definitions, generated builders — which inflate this.",
        ),
    ),
    Definition(
        id="quality.max_nesting_p90",
        label="Deepest nesting in the worst tenth of functions",
        unit="count",
        family="quality",
        tier="proxy",
        direction="lower_is_better",
        confidence="medium",
        also_known_as=("nesting depth", "cyclomatic complexity proxy"),
        plain_english=(
            "How deeply conditions and loops sit inside one another — an 'if' inside a loop inside "
            "another 'if' is depth three. Deeper means more paths through the code and more ways for it "
            "to go wrong."
        ),
        why_it_matters=(
            "Nesting depth predicts defect rates better than raw size does, and it is the property that "
            "makes code genuinely hard to reason about rather than merely long."
        ),
        how_to_read=(
            "Three or four is ordinary. Six or more in the worst tenth means there are functions in "
            "this codebase that nobody can safely change without tests."
        ),
        formula="90th percentile(max nesting depth per function) over {n} functions = {value}",
        caveats=(CAVEAT_NO_AST,),
    ),
    Definition(
        id="quality.duplication_rate",
        label="Share of code that is copy-pasted",
        unit="percent",
        family="quality",
        tier="proxy",
        direction="lower_is_better",
        confidence="medium",
        also_known_as=("code duplication", "clone rate", "copy-paste detection"),
        plain_english=(
            "The share of lines that appear as part of a repeated block found somewhere else in the "
            "codebase — the same six or more lines written twice."
        ),
        why_it_matters=(
            "Duplication multiplies the cost of every future fix: a bug in a copied block has to be "
            "found and fixed in each copy, and the copies drift apart over time. It is also the most "
            "frequently observed consequence of generating code rather than reusing it."
        ),
        how_to_read=(
            "Under 5% is normal. Over 15% means fixes are systematically incomplete, and the trend "
            "matters more than the level. Test files legitimately repeat setup code, so check whether "
            "the duplication is in tests or in product code."
        ),
        formula="{duplicated_lines} lines inside repeated {window}-line blocks / {scanned_lines} scanned = {value}%",
        assumptions=(
            "Blocks are compared after normalising whitespace and stripping comments, using a "
            "sliding window of 6 lines. Exact-match detection only — near-duplicates with renamed "
            "variables are not caught, so this is a floor.",
        ),
        caveats=(
            CAVEAT_GENERATED,
            "Detects identical blocks only. Real-world duplication with renamed variables is invisible "
            "here, so the true figure is higher than reported.",
        ),
    ),
    Definition(
        id="quality.comment_density",
        label="Share of lines that are comments",
        unit="percent",
        family="quality",
        tier="proxy",
        direction="neutral",
        confidence="medium",
        plain_english=(
            "How much of the code is explanatory notes written for humans rather than instructions for "
            "the computer."
        ),
        why_it_matters=(
            "Comments carry the reasoning that code cannot express — why a decision was made, what was "
            "tried and rejected. That reasoning is what a new joiner or a future maintainer actually "
            "needs, and it is the first thing lost when code is generated rather than written."
        ),
        how_to_read=(
            "Ten to twenty percent is typical. Very low means intent lives only in people's heads. Very "
            "high can mean boilerplate documentation headers that say nothing. Read the trend, not the "
            "level."
        ),
        formula="{comment_lines} comment lines / {scanned_lines} scanned lines = {value}%",
        caveats=(
            CAVEAT_NO_AST,
            "Comment volume is not comment quality. Generated documentation headers count the same as "
            "a hard-won explanation of a subtle bug.",
        ),
    ),
)
