"""
The evidence layer. Nothing in this system reports a number without saying
where the number came from.

Every figure that reaches a slide is a `Metric`, and a `Metric` cannot be
constructed without:

  * a formula a reviewer can re-check by hand,
  * the named inputs that formula consumed,
  * the sample it was computed over (n, population, what was excluded and why),
  * plain-English prose, pulled from `glossary.py` so it can never be skipped,
  * either at least one `Source` pointing at a raw record a human can open, or
    an explicit `no_sources_reason` stating why raw records do not apply.

`Metric.validate()` enforces those invariants and the test suite runs it over
every metric the collectors emit, so a new metric that forgets its citation
fails the tests rather than shipping an unsourced number to leadership.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

Confidence = Literal["high", "medium", "low"]
Direction = Literal["higher_is_better", "lower_is_better", "neutral"]
Tier = Literal["measured", "proxy", "inferred"]

CONFIDENCE_VALUES: tuple[str, ...] = ("high", "medium", "low")
DIRECTION_VALUES: tuple[str, ...] = ("higher_is_better", "lower_is_better", "neutral")
TIER_VALUES: tuple[str, ...] = ("measured", "proxy", "inferred")

#: Confidence ranked worst-to-best, so aggregation can take the floor.
_CONFIDENCE_RANK = {"low": 0, "medium": 1, "high": 2}


class EvidenceError(ValueError):
    """Raised when a metric is missing part of its citation."""


@dataclass(frozen=True, slots=True)
class Source:
    """A pointer to one raw record a human can open and verify.

    `url` is what makes the citation actually reviewable — a leadership reader
    should be able to click from a number on a chart straight to the commit or
    pull request that produced it.
    """

    kind: Literal["commit", "pull_request", "review", "file", "branch", "release", "config", "dataset"]
    ref: str
    detail: str
    repo: str | None = None
    url: str | None = None
    values: dict[str, Any] = field(default_factory=dict)
    occurred_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "ref": self.ref,
            "detail": self.detail,
            "repo": self.repo,
            "url": self.url,
            "values": dict(self.values),
            "occurred_at": self.occurred_at,
        }


@dataclass(frozen=True, slots=True)
class Exemplar:
    """The strongest single piece of evidence behind a metric.

    This is the answer to "which specific thing proves this number?". Metrics
    rank their exemplars so a reader can see the heaviest real record first:
    the slowest pull request, the most-rewritten file, the largest AI-tagged
    commit. `why_this_proves_it` must survive being read aloud in a meeting.
    """

    rank: int
    headline: str
    why_this_proves_it: str
    source: Source
    weight: float | None = None
    weight_unit: str = ""
    share_of_total_pct: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "rank": self.rank,
            "headline": self.headline,
            "why_this_proves_it": self.why_this_proves_it,
            "weight": self.weight,
            "weight_unit": self.weight_unit,
            "share_of_total_pct": self.share_of_total_pct,
            "source": self.source.to_dict(),
        }


@dataclass(frozen=True, slots=True)
class Sample:
    """What the metric was actually computed over.

    `excluded` is the honest part: a reason -> count map showing every record
    that was dropped. "We used 1,203 of 1,245 commits; 40 were merge commits
    and 2 were bots" is a defensible sentence. "35%" on its own is not.
    """

    n: int
    population: int
    unit: str
    excluded: dict[str, int] = field(default_factory=dict)

    @property
    def coverage_pct(self) -> float:
        if self.population <= 0:
            return 0.0
        return round(100.0 * self.n / self.population, 2)

    def to_dict(self) -> dict[str, Any]:
        return {
            "n": self.n,
            "population": self.population,
            "unit": self.unit,
            "coverage_pct": self.coverage_pct,
            "excluded": dict(self.excluded),
        }


@dataclass(frozen=True, slots=True)
class Scope:
    """Which slice of the world a metric describes.

    Drill-down in this system is nothing more than narrowing a scope, so the
    same metric code serves the org roll-up, one project, one repository and
    one named individual. Carrying the scope on the metric means an exported
    number can never be misread as covering more than it does.
    """

    level: Literal["org", "project", "repo", "person"]
    key: str
    label: str
    since: str | None = None
    until: str | None = None
    repos: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "level": self.level,
            "key": self.key,
            "label": self.label,
            "since": self.since,
            "until": self.until,
            "repos": list(self.repos),
        }


@dataclass(frozen=True, slots=True)
class Metric:
    """A number plus everything needed to defend it."""

    id: str
    label: str
    value: float | int | str | None
    unit: str
    scope: Scope
    formula: str
    inputs: dict[str, Any]
    sample: Sample
    plain_english: str
    why_it_matters: str
    how_to_read: str
    family: str
    tier: Tier
    confidence: Confidence
    direction: Direction
    assumptions: tuple[str, ...] = ()
    caveats: tuple[str, ...] = ()
    sources: tuple[Source, ...] = ()
    exemplars: tuple[Exemplar, ...] = ()
    no_sources_reason: str | None = None
    display: str | None = None

    def validate(self) -> None:
        """Enforce the citation contract. Raises `EvidenceError` on violation."""
        problems: list[str] = []
        if not self.id:
            problems.append("missing id")
        if not self.label:
            problems.append("missing label")
        for name in ("plain_english", "why_it_matters", "how_to_read", "formula"):
            text = getattr(self, name)
            if not text or not text.strip():
                problems.append(f"missing {name}")
        if self.confidence not in CONFIDENCE_VALUES:
            problems.append(f"confidence {self.confidence!r} not one of {CONFIDENCE_VALUES}")
        if self.direction not in DIRECTION_VALUES:
            problems.append(f"direction {self.direction!r} not one of {DIRECTION_VALUES}")
        if self.tier not in TIER_VALUES:
            problems.append(f"tier {self.tier!r} not one of {TIER_VALUES}")
        if not self.inputs:
            problems.append("formula has no named inputs, so it cannot be re-checked")
        if not self.sources and not self.no_sources_reason:
            problems.append("no sources and no no_sources_reason")
        if self.sample.n > self.sample.population:
            problems.append(f"sample n={self.sample.n} exceeds population={self.sample.population}")
        if self.tier != "measured" and not self.caveats:
            problems.append(f"tier {self.tier!r} requires at least one caveat")
        if isinstance(self.value, float) and (math.isnan(self.value) or math.isinf(self.value)):
            problems.append(f"value is not finite: {self.value!r}")
        if problems:
            raise EvidenceError(f"metric {self.id!r} ({self.scope.key}): " + "; ".join(problems))

    @property
    def is_available(self) -> bool:
        """False when the underlying data could not support a number at all."""
        return self.value is not None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "value": self.value,
            "display": self.display if self.display is not None else format_value(self.value, self.unit),
            "unit": self.unit,
            "scope": self.scope.to_dict(),
            "formula": self.formula,
            "inputs": dict(self.inputs),
            "sample": self.sample.to_dict(),
            "plain_english": self.plain_english,
            "why_it_matters": self.why_it_matters,
            "how_to_read": self.how_to_read,
            "family": self.family,
            "tier": self.tier,
            "confidence": self.confidence,
            "direction": self.direction,
            "assumptions": list(self.assumptions),
            "caveats": list(self.caveats),
            "sources": [s.to_dict() for s in self.sources],
            "exemplars": [e.to_dict() for e in self.exemplars],
            "no_sources_reason": self.no_sources_reason,
        }


class MetricSet:
    """An ordered, id-addressable collection of metrics for one scope."""

    def __init__(self, metrics: Iterable[Metric] = ()) -> None:
        self._metrics: list[Metric] = []
        self._by_id: dict[str, Metric] = {}
        for metric in metrics:
            self.add(metric)

    def add(self, metric: Metric) -> Metric:
        metric.validate()
        if metric.id in self._by_id:
            raise EvidenceError(f"duplicate metric id {metric.id!r} in scope {metric.scope.key!r}")
        self._metrics.append(metric)
        self._by_id[metric.id] = metric
        return metric

    def extend(self, metrics: Iterable[Metric]) -> None:
        for metric in metrics:
            self.add(metric)

    def get(self, metric_id: str) -> Metric | None:
        return self._by_id.get(metric_id)

    def require(self, metric_id: str) -> Metric:
        metric = self._by_id.get(metric_id)
        if metric is None:
            raise KeyError(f"metric {metric_id!r} not present")
        return metric

    def family(self, family: str) -> list[Metric]:
        return [m for m in self._metrics if m.family == family]

    def __iter__(self):
        return iter(self._metrics)

    def __len__(self) -> int:
        return len(self._metrics)

    def __contains__(self, metric_id: object) -> bool:
        return metric_id in self._by_id

    def to_list(self) -> list[dict[str, Any]]:
        return [m.to_dict() for m in self._metrics]


def weakest_confidence(confidences: Sequence[str]) -> Confidence:
    """Aggregate confidence by taking the floor.

    A roll-up is only as trustworthy as its shakiest input, so combining a
    high-confidence repo with a low-confidence one yields low.
    """
    if not confidences:
        return "low"
    worst = min(confidences, key=lambda c: _CONFIDENCE_RANK.get(c, 0))
    return worst  # type: ignore[return-value]


def format_value(value: float | int | str | None, unit: str) -> str:
    """Render a value the way it should appear on screen.

    Kept next to the metric rather than in the dashboard so an exported CSV and
    the UI agree on what "1.2 days" means.
    """
    if value is None:
        return "not available"
    if isinstance(value, str):
        return value
    if unit == "percent":
        return f"{value:.1f}%"
    if unit == "hours":
        if value >= 48:
            return f"{value / 24:.1f} days"
        if value < 1:
            return f"{value * 60:.0f} min"
        return f"{value:.1f} h"
    if unit == "days":
        return f"{value:.1f} days"
    if unit == "minutes":
        if value >= 90:
            return f"{value / 60:.1f} h"
        return f"{value:.1f} min"
    if unit == "ratio":
        return f"{value:.2f}x"
    if unit == "text":
        return str(value)
    if unit == "count":
        # Rates such as "4.2 days per week" and counts such as "5 branches" share
        # this unit, so keep decimals only when the value actually has them.
        if float(value).is_integer():
            return f"{value:,.0f}"
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    if unit in ("lines", "commits", "people", "files", "pull_requests"):
        return f"{round(value):,}"
    if isinstance(value, float):
        return f"{value:,.2f}".rstrip("0").rstrip(".")
    return f"{value:,}"
