"""
AI-assisted-development definitions.

Every metric in this family is deliberately labelled ``tier="inferred"`` and
worded as a floor. The distinction matters more here than anywhere else in the
report, because "AI wrote 35% of our code" is the sentence a leadership audience
will remember and repeat, and it is not a sentence this data can support. What
the data supports is "at least 35% of commits carry a trace left by an AI tool",
which is a different and much weaker claim.

The wording in ``plain_english`` and ``label`` is chosen so that quoting the
metric out of context still produces a defensible sentence.
"""

from __future__ import annotations

from .base import (
    CAVEAT_AI_LOWER_BOUND,
    CAVEAT_AI_NOT_RETRO,
    CAVEAT_GENERATED,
    Definition,
)

DEFS: tuple[Definition, ...] = (
    Definition(
        id="ai.detected_commit_share",
        label="Commits carrying an AI-tool trace (floor)",
        unit="percent",
        family="ai",
        tier="inferred",
        direction="neutral",
        confidence="medium",
        also_known_as=("AI adoption", "AI-assisted commit share", "AI %"),
        plain_english=(
            "Some AI coding tools leave a small signature in the record of a change, rather like a "
            "photocopier leaving a faint mark. This is the share of changes carrying such a signature. "
            "It can only count the ones that left a mark, so the real figure is higher — how much "
            "higher is genuinely unknown."
        ),
        why_it_matters=(
            "It is the only retrospective evidence of AI adoption that exists across full history, and "
            "the floor alone is often decisive for a licensing conversation: if the floor is already "
            "high, the tools are clearly in use whatever the true number is."
        ),
        how_to_read=(
            "Read it aloud as 'at least this much', never as 'this much'. A rising floor over time is "
            "meaningful. The absolute level is not comparable between teams, because it depends on "
            "which tools they chose and whether they left the default settings alone."
        ),
        formula="{detected} commits with an AI trace / {n} commits = {value}%",
        assumptions=(
            "Detection patterns live in config/ai_signatures.yaml and cover commit trailers and "
            "message fingerprints from Claude Code, GitHub Copilot, Cursor, Aider, Windsurf, Devin and "
            "any custom 'AI-Assisted:' trailer the organisation chooses to mandate.",
        ),
        caveats=(
            CAVEAT_AI_LOWER_BOUND,
            "Nothing here says AI wrote the code. It says an AI tool was involved in producing the "
            "change. A developer who accepted a single suggestion and one who generated an entire file "
            "are indistinguishable in this data.",
            CAVEAT_AI_NOT_RETRO,
        ),
    ),
    Definition(
        id="ai.detected_line_share",
        label="Lines arriving in AI-traced commits (floor)",
        unit="percent",
        family="ai",
        tier="inferred",
        direction="neutral",
        confidence="low",
        plain_english=(
            "The share of all code lines that arrived inside a change carrying an AI signature. Note "
            "the careful wording: lines that came in alongside an AI trace, not lines an AI wrote."
        ),
        why_it_matters=(
            "It converts adoption into something closer to volume, which is what people actually mean "
            "when they ask 'how much of our code is AI'. Giving them this number with its wording "
            "intact is more useful than refusing to answer."
        ),
        how_to_read=(
            "Always higher than nothing and always lower than the truth. Use it to compare periods "
            "within one team. Do not use it to compare teams, and do not let it be quoted as 'the "
            "percentage of our code that is AI'."
        ),
        formula="{detected_lines} lines in AI-traced commits / {total_lines} lines = {value}%",
        caveats=(
            CAVEAT_AI_LOWER_BOUND,
            "A commit mixing hand-written and AI-assisted code attributes all of its lines to the AI "
            "side. That overstates within the commits it catches, while the overall figure understates. "
            "The two errors do not reliably cancel out.",
            CAVEAT_GENERATED,
        ),
    ),
    Definition(
        id="ai.adopter_share",
        label="Contributors with any AI-traced commit",
        unit="percent",
        family="ai",
        tier="inferred",
        direction="neutral",
        confidence="medium",
        plain_english=(
            "The share of people contributing to this code who have at least one change carrying an AI "
            "signature. It measures how widely the tools have spread, not how heavily they are used."
        ),
        why_it_matters=(
            "Breadth and depth of adoption call for completely different responses. A few power users "
            "means the opportunity is training and enablement. Broad shallow use means the opportunity "
            "is workflow and integration."
        ),
        how_to_read=(
            "Compare it against how many licences were issued. A large gap between seats paid for and "
            "people showing any trace is the single most actionable number in this family, because it "
            "converts directly into either a training plan or a cancelled renewal."
        ),
        formula="{adopters} contributors with an AI trace / {n} contributors = {value}%",
        caveats=(
            CAVEAT_AI_LOWER_BOUND,
            "Anyone who disabled their tool's commit trailer appears here as a non-adopter, so this "
            "understates adoption in exactly the population most comfortable changing settings.",
        ),
    ),
    Definition(
        id="ai.tool_concentration",
        label="Share of AI traces from the single most-used tool",
        unit="percent",
        family="ai",
        tier="inferred",
        direction="neutral",
        confidence="medium",
        plain_english=(
            "Of all the AI signatures found, this share came from one tool. It shows whether the "
            "organisation has settled on a standard or has several tools in parallel use."
        ),
        why_it_matters=(
            "Tool sprawl costs money in duplicate licences and costs more in fragmented practice — "
            "prompts, conventions and lessons do not transfer between tools. It also tells you which "
            "vendor relationship actually matters at renewal time."
        ),
        how_to_read=(
            "Near 100% means one tool dominates, which simplifies both purchasing and enablement. A "
            "spread across three or more suggests adoption happened bottom-up without a decision."
        ),
        formula="{top_tool_commits} traces from {top_tool} / {total_traces} traces = {value}%",
        caveats=(
            CAVEAT_AI_LOWER_BOUND,
            "Tools differ enormously in how readily they leave a trace, so this reflects trace-leaving "
            "behaviour at least as much as actual usage. A quiet tool looks unused.",
        ),
    ),
    Definition(
        id="ai.rework_delta",
        label="Rework gap between AI-traced and untraced work",
        unit="percent",
        family="ai",
        tier="inferred",
        direction="lower_is_better",
        confidence="low",
        plain_english=(
            "Whether code arriving with an AI signature gets rewritten more or less often than the "
            "rest. A positive number means AI-traced work needed more revisiting than other work."
        ),
        why_it_matters=(
            "It is the most direct available answer to 'is AI-assisted code holding up?'. If speed "
            "arrives with a rework penalty, the net productivity gain is smaller than the velocity "
            "chart implies, and that is exactly the arithmetic a leadership team needs."
        ),
        how_to_read=(
            "Treat anything within a few percentage points as noise. Look for a consistent gap that "
            "persists across several quarters, then confirm it on one specific repository with named "
            "examples before acting on it."
        ),
        formula="rework in AI-traced ({ai_rate}%) - rework in untraced ({human_rate}%) = {value} points",
        caveats=(
            "This is a correlation between two rough proxies, not a causal finding. The people using "
            "AI tools most heavily are often also working on the least familiar code, which on its own "
            "would produce this gap.",
            CAVEAT_AI_LOWER_BOUND,
        ),
    ),
    Definition(
        id="ai.test_ratio_delta",
        label="Test-ratio gap between AI-traced and untraced work",
        unit="percent",
        family="ai",
        tier="inferred",
        direction="higher_is_better",
        confidence="low",
        plain_english=(
            "Whether changes carrying an AI signature include proportionally more or fewer tests than "
            "other changes. A negative number means AI-traced work came with fewer tests."
        ),
        why_it_matters=(
            "AI tools are demonstrably good at writing tests when asked. If this gap is negative, the "
            "problem is workflow rather than capability — people are not asking — and that is a cheap "
            "fix with a large payoff."
        ),
        how_to_read=(
            "A positive gap is a genuinely good sign worth publicising internally. A strongly negative "
            "gap alongside high AI adoption is the clearest 'act now' combination in this report."
        ),
        formula="test ratio in AI-traced ({ai_rate}%) - in untraced ({human_rate}%) = {value} points",
        caveats=(
            CAVEAT_AI_LOWER_BOUND,
            "Confounded by the kind of work people choose AI for. Exploratory work legitimately "
            "carries fewer tests regardless of how it was written.",
        ),
    ),
    Definition(
        id="ai.commit_size_delta",
        label="Size gap between AI-traced and untraced commits",
        unit="percent",
        family="ai",
        tier="inferred",
        direction="neutral",
        confidence="low",
        plain_english=(
            "Whether changes carrying an AI signature tend to be bigger or smaller than other changes, "
            "expressed as a percentage difference in typical size."
        ),
        why_it_matters=(
            "Larger changes are harder to review, so if AI-assisted work is systematically bigger then "
            "AI adoption quietly increases review burden. That cost usually lands on senior engineers "
            "and is rarely accounted for in the productivity case."
        ),
        how_to_read=(
            "A large positive number means review capacity needs to grow alongside AI adoption. Combine "
            "with review coverage to see whether it already failed to."
        ),
        formula="median AI-traced size ({ai_size}) vs untraced ({human_size}) = {value}% difference",
        caveats=(
            CAVEAT_AI_LOWER_BOUND,
            CAVEAT_GENERATED,
        ),
    ),
    Definition(
        id="ai.config_artifact_count",
        label="AI tool configuration files present",
        unit="files",
        family="ai",
        tier="measured",
        direction="neutral",
        confidence="high",
        plain_english=(
            "AI coding tools often keep a settings or instructions file in the repository — files named "
            "CLAUDE.md, .cursorrules, copilot-instructions.md and similar. This counts how many are "
            "present."
        ),
        why_it_matters=(
            "Unlike commit traces, these files cannot be switched off without deleting them, so they "
            "are an independent corroborating signal. A repository with a tool config file and a zero "
            "commit-trace rate is strong evidence that traces are being suppressed rather than that "
            "the tool is unused."
        ),
        how_to_read=(
            "Presence proves a tool was deliberately set up for this repository. Absence proves "
            "nothing, since most usage needs no configuration file at all."
        ),
        formula="count(files matching known AI tool config patterns) = {value}",
        assumptions=(
            "Patterns are listed in config/ai_signatures.yaml under artifact_files and are matched "
            "against the current checkout of the default branch only.",
        ),
    ),
)


#: Metrics available only when a tool's own analytics have been imported with
#: --native-analytics. These are the ones that are genuinely *measured* rather
#: than inferred, because the tool recorded what actually happened. They are kept
#: separate from the floor metrics above so nobody confuses the two.
NATIVE_DEFS: tuple[Definition, ...] = (
    Definition(
        id="ai.native_acceptance_rate",
        label="Share of AI suggestions actually accepted",
        unit="percent",
        family="ai",
        tier="measured",
        direction="neutral",
        confidence="high",
        also_known_as=("acceptance rate", "suggestion acceptance"),
        plain_english=(
            "When an AI tool offers a suggestion, the developer either takes it or ignores it. "
            "This is the share that was taken, recorded by the tool itself rather than guessed "
            "from the change history."
        ),
        why_it_matters=(
            "It is the clearest measure of whether the tools are actually useful to the people "
            "holding the licences. A low rate means suggestions are not good enough to accept, "
            "which is a training or configuration problem rather than a reason to cancel."
        ),
        how_to_read=(
            "Twenty to thirty percent is the commonly reported band. Very low means the tool is "
            "interrupting more than helping. Very high can mean people are accepting without "
            "reading, which shows up later as rework."
        ),
        formula="{accepted} lines accepted / {suggested} lines suggested = {value}%",
        assumptions=(
            "Counted from the export you supplied, over the dates that export covers.",
        ),
        caveats=(
            "Covers only the window the tool's telemetry was switched on for. Everything before "
            "that date was never recorded and cannot be recovered.",
        ),
    ),
    Definition(
        id="ai.native_lines_accepted",
        label="Lines accepted from AI suggestions (measured)",
        unit="lines",
        family="ai",
        tier="measured",
        direction="neutral",
        confidence="high",
        plain_english=(
            "How many lines of code developers took from AI suggestions, as counted by the tool "
            "that made them. Unlike everything else in this section, this is a measurement rather "
            "than an inference."
        ),
        why_it_matters=(
            "This is the number people think they are asking for when they ask how much code is "
            "AI-written. It is the only figure in the report that can answer it directly, and it "
            "only exists for the period the tool was recording."
        ),
        how_to_read=(
            "Compare it against total lines added over the same window to get a real share. Note "
            "that accepted does not mean survived — read it next to the rework rate."
        ),
        formula="sum(accepted lines across {days} days of recorded telemetry) = {value}",
        caveats=(
            "Accepted at the moment of typing. A line accepted and then deleted an hour later "
            "still counts here, so this is an upper bound on AI-authored code that survived.",
            "Only covers the dates present in the export.",
        ),
    ),
    Definition(
        id="ai.floor_understatement",
        label="How far the commit-trace floor understates measured AI use",
        unit="ratio",
        family="ai",
        tier="measured",
        direction="neutral",
        confidence="medium",
        plain_english=(
            "This report's main AI figures are a floor, built from signatures that tools "
            "optionally leave behind. Where a tool's own records are available for the same "
            "period, this compares the two and shows how many times larger the recorded figure is."
        ),
        why_it_matters=(
            "It puts a number on the report's biggest known weakness. If the floor understates "
            "real usage threefold, then every historical AI figure in here should be read with "
            "that multiplier in mind — and that is a far more useful thing to tell leadership than "
            "either figure alone."
        ),
        how_to_read=(
            "A value of 1.0 means the floor was about right; 3.0 means recorded usage was three times the "
            "floor. Anything well above 1 is evidence that commit signatures are being suppressed "
            "or never emitted, and that the historical trend is understated rather than wrong."
        ),
        formula=(
            "measured share over the covered window ({measured}%) / trace-based floor "
            "({floor}%) = {value}x"
        ),
        assumptions=(
            "Both figures are restricted to the dates the export covers, so they describe the "
            "same period.",
        ),
        caveats=(
            "The two sides count different things: one counts lines accepted at typing time, the "
            "other counts lines arriving in commits that carried a signature. The ratio is an "
            "indication of scale, not a precise correction factor.",
            "Only computable for the window the tool's telemetry covers.",
        ),
    ),
)
