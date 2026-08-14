"""
The `Definition` type and the shared prose fragments every family reuses.

Why this file exists: the audience for this system is mixed. A VP of Delivery
and a staff engineer read the same screen, and "rework rate: 24%" means nothing
to one of them. So every metric carries four separate pieces of prose, and the
type system makes it impossible to add a metric without writing all four:

  * ``plain_english`` — what the number is, with no jargon whatsoever. Written
    for someone who has never opened a terminal.
  * ``why_it_matters`` — the business consequence. Why a leader should care.
  * ``how_to_read`` — what good, bad, and suspicious values look like, so the
    number is interpretable without an external benchmark deck.
  * ``formula`` — the arithmetic as a template, filled with the real inputs at
    metric-construction time so the rendered string shows actual numbers.

The shared ``CAVEAT_*`` constants keep the wording of a limitation identical
everywhere it applies, so correcting one sentence corrects it across the whole
report.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..evidence import Confidence, Direction, Tier

#: Metric families, in the order they should appear in navigation.
FAMILIES: dict[str, dict[str, str]] = {
    "delivery": {
        "label": "Delivery flow",
        "blurb": (
            "How quickly work moves from a developer's machine into the product, and how "
            "reliably it stays there. The industry shorthand for this family is DORA."
        ),
    },
    "velocity": {
        "label": "Output and activity",
        "blurb": (
            "How much change is being made, by how many people, at what cadence, and of what "
            "kind. Volume is not value, so read this family as context for the others."
        ),
    },
    "quality": {
        "label": "Code health",
        "blurb": (
            "Whether the codebase is getting easier or harder to work in: rework, test coverage "
            "of new code, structural complexity, duplication, and concentration of risk."
        ),
    },
    "ai": {
        "label": "AI-assisted development",
        "blurb": (
            "How much of the work carries a detectable trace of an AI coding tool, and whether "
            "that work behaves differently. Every number here is a floor, never a measurement."
        ),
    },
    "people": {
        "label": "People and knowledge",
        "blurb": (
            "Who is contributing, how concentrated the knowledge is, and where the organisation "
            "is exposed if a specific person becomes unavailable."
        ),
    },
    "process": {
        "label": "Review and process",
        "blurb": (
            "Whether the safety net around changes is actually being used: review coverage, "
            "change size, self-merges, reviewer load, and branch hygiene."
        ),
    },
    "temporal": {
        "label": "Working patterns",
        "blurb": (
            "When the work happens. Useful as a wellbeing signal and as a way to spot workflow "
            "shifts that coincide with a new tool rollout."
        ),
    },
    "ci": {
        "label": "Build and pipeline",
        "blurb": (
            "Whether automated checks are passing and how long they take. The fastest feedback "
            "loop a team has, and the first thing to degrade when volume rises."
        ),
    },
}


@dataclass(frozen=True, slots=True)
class Definition:
    """Static, human-authored explanation of one metric."""

    id: str
    label: str
    unit: str
    family: str
    tier: Tier
    direction: Direction
    confidence: Confidence
    plain_english: str
    why_it_matters: str
    how_to_read: str
    formula: str
    assumptions: tuple[str, ...] = ()
    caveats: tuple[str, ...] = ()
    also_known_as: tuple[str, ...] = ()

    def render_formula(self, inputs: dict[str, Any]) -> str:
        """Substitute real inputs into the formula template.

        A missing placeholder is a bug in the metric, not a reason to hide the
        arithmetic, so on failure we substitute what we can and leave the rest
        visible rather than dropping the formula entirely.
        """
        try:
            return self.formula.format(**{k: _fmt(v) for k, v in inputs.items()})
        except (KeyError, IndexError, ValueError):
            rendered = self.formula
            for key, value in inputs.items():
                rendered = rendered.replace("{" + key + "}", _fmt(value))
            return rendered

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "unit": self.unit,
            "family": self.family,
            "family_label": FAMILIES[self.family]["label"],
            "tier": self.tier,
            "direction": self.direction,
            "confidence": self.confidence,
            "plain_english": self.plain_english,
            "why_it_matters": self.why_it_matters,
            "how_to_read": self.how_to_read,
            "formula": self.formula,
            "assumptions": list(self.assumptions),
            "caveats": list(self.caveats),
            "also_known_as": list(self.also_known_as),
        }


def _fmt(value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    if isinstance(value, int):
        return f"{value:,}"
    return str(value)


# --------------------------------------------------------------------------- #
# Shared caveats. One wording, reused wherever the limitation applies.
# --------------------------------------------------------------------------- #

CAVEAT_SQUASH = (
    "If the team squash-merges pull requests, many individual commits collapse into one. "
    "Per-commit counts are then lower than the work actually done, and individual authorship "
    "inside a squashed change is lost entirely."
)

CAVEAT_GENERATED = (
    "Generated, vendored, minified and dependency-lock files are excluded from line counts by "
    "the rules in config/path_rules.yaml. Anything those rules miss will inflate line totals, "
    "so check the excluded-file report before quoting a large number."
)

CAVEAT_HISTORY_REWRITE = (
    "Rebases, force-pushes and history rewrites change commit hashes and dates. Older history "
    "can therefore appear tidier, or more recent, than it actually was."
)

CAVEAT_AI_LOWER_BOUND = (
    "This is a floor, not a measurement. It counts only work where a tool chose to leave a trace "
    "in commit metadata, and every one of those traces can be switched off in a single setting."
)

CAVEAT_AI_NOT_RETRO = (
    "Tool-native analytics (Cursor, Copilot) only report from the day telemetry was enabled. "
    "History before that point was never recorded and cannot be reconstructed after the fact."
)

CAVEAT_DEPLOY_PROXY = (
    "With no deployment system feeding this tool, a landing on the default branch stands in for a "
    "release. A team that batches merges and releases weekly will be over-counted here."
)

CAVEAT_LOC_NOT_VALUE = (
    "Lines of code measures volume, not value. A hard-won hundred-line fix and a thousand lines of "
    "boilerplate look the same here. This is not a basis for ranking people."
)

CAVEAT_PR_WINDOW = (
    "Pull requests are fetched newest-first up to the configured page limit, so on very busy "
    "repositories the oldest pull requests can fall outside the collected window. The sample "
    "figures on this metric state exactly how many were read."
)

CAVEAT_NO_AST = (
    "Structure is measured with a brace-and-indent scanner, not a full language parser. It is "
    "reliable for ordinary code and can be fooled by macros, generated code, and unusual "
    "formatting. Treat the trend as the signal and any single file as a lead to verify."
)

CAVEAT_PEOPLE_SENSITIVE = (
    "This breaks down by individual. Published research and hard experience both show that "
    "per-person delivery metrics change behaviour once people can see themselves ranked. Use it "
    "to find where help is needed, not to compare colleagues."
)
