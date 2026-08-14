"""
Tests for the citation contract.

These are the most important tests in the suite. They encode the promise the whole
system rests on: a number cannot reach a leadership audience without a formula,
its inputs, a sample, prose, and either a source or a stated reason there is none.
"""

from __future__ import annotations

import pytest

from receipts.evidence import (
    EvidenceError,
    Exemplar,
    Metric,
    MetricSet,
    Sample,
    Scope,
    Source,
    format_value,
    weakest_confidence,
)


def _scope() -> Scope:
    return Scope(level="repo", key="repo:org/app", label="org/app")


def _metric(**overrides) -> Metric:
    base = dict(
        id="velocity.commits_total",
        label="Commits",
        value=42,
        unit="commits",
        scope=_scope(),
        formula="count(commits) = 42",
        inputs={"n": 42},
        sample=Sample(n=42, population=42, unit="commits"),
        plain_english="A commit is one saved checkpoint of work.",
        why_it_matters="It is the raw pulse of activity.",
        how_to_read="Use it for trend, not as a target.",
        family="velocity",
        tier="measured",
        confidence="high",
        direction="neutral",
        sources=(Source(kind="dataset", ref="all", detail="42 commits read"),),
    )
    base.update(overrides)
    return Metric(**base)  # type: ignore[arg-type]


def test_valid_metric_passes():
    _metric().validate()


@pytest.mark.parametrize(
    "field",
    ["plain_english", "why_it_matters", "how_to_read", "formula"],
)
def test_missing_prose_is_rejected(field: str):
    with pytest.raises(EvidenceError, match=f"missing {field}"):
        _metric(**{field: "  "}).validate()


def test_metric_without_inputs_is_rejected():
    """A formula nobody can recompute is not a citation."""
    with pytest.raises(EvidenceError, match="no named inputs"):
        _metric(inputs={}).validate()


def test_metric_without_sources_needs_a_stated_reason():
    with pytest.raises(EvidenceError, match="no sources and no no_sources_reason"):
        _metric(sources=()).validate()

    # ...and is accepted once the absence is explained.
    _metric(sources=(), no_sources_reason="no commits exist in this scope").validate()


def test_non_measured_tier_requires_a_caveat():
    """Proxies and inferences must say what they cannot see."""
    with pytest.raises(EvidenceError, match="requires at least one caveat"):
        _metric(tier="proxy", caveats=()).validate()
    _metric(tier="proxy", caveats=("Inferred from commit wording.",)).validate()


def test_sample_cannot_exceed_population():
    with pytest.raises(EvidenceError, match="exceeds population"):
        _metric(sample=Sample(n=10, population=5, unit="commits")).validate()


def test_non_finite_value_is_rejected():
    for bad in (float("nan"), float("inf")):
        with pytest.raises(EvidenceError, match="not finite"):
            _metric(value=bad).validate()


def test_bad_enums_are_rejected():
    with pytest.raises(EvidenceError, match="confidence"):
        _metric(confidence="probably").validate()
    with pytest.raises(EvidenceError, match="direction"):
        _metric(direction="up").validate()
    with pytest.raises(EvidenceError, match="tier"):
        _metric(tier="guess").validate()


def test_metricset_rejects_duplicate_ids():
    metrics = MetricSet([_metric()])
    with pytest.raises(EvidenceError, match="duplicate metric id"):
        metrics.add(_metric())


def test_metricset_lookup_and_family():
    metrics = MetricSet([_metric()])
    assert metrics.require("velocity.commits_total").value == 42
    assert metrics.get("nope") is None
    assert len(metrics.family("velocity")) == 1
    with pytest.raises(KeyError):
        metrics.require("nope")


def test_sample_coverage_and_zero_population():
    assert Sample(n=90, population=100, unit="commits").coverage_pct == 90.0
    assert Sample(n=0, population=0, unit="commits").coverage_pct == 0.0


def test_metric_serialises_everything_a_reviewer_needs():
    metric = _metric(
        exemplars=(
            Exemplar(
                rank=1,
                headline="Biggest commit",
                why_this_proves_it="It dominates the total.",
                source=Source(kind="commit", ref="abc1234", detail="900 lines"),
                weight=900.0,
                weight_unit="lines",
                share_of_total_pct=45.0,
            ),
        )
    )
    payload = metric.to_dict()
    for key in (
        "formula", "inputs", "sample", "plain_english", "why_it_matters", "how_to_read",
        "assumptions", "caveats", "sources", "exemplars", "confidence", "tier", "scope",
    ):
        assert key in payload, f"exported metric is missing {key}"
    assert payload["exemplars"][0]["source"]["ref"] == "abc1234"
    assert payload["display"] == "42"


def test_unavailable_metric_is_distinguishable_from_zero():
    """'Not available' and 'zero' are different findings and must not be conflated."""
    metric = _metric(value=None, no_sources_reason="no records", sources=())
    assert metric.is_available is False
    assert metric.to_dict()["display"] == "not available"
    assert _metric(value=0).is_available is True


@pytest.mark.parametrize(
    "value,unit,expected",
    [
        (12.34, "percent", "12.3%"),
        (0.5, "hours", "30 min"),
        (5.0, "hours", "5.0 h"),
        (72.0, "hours", "3.0 days"),
        (120.0, "minutes", "2.0 h"),
        (30.0, "minutes", "30.0 min"),
        (1234.0, "lines", "1,234"),
        (2.5, "count", "2.5"),
        (3.0, "count", "3"),
        (1.5, "ratio", "1.50x"),
        (None, "percent", "not available"),
        ("09:00–10:00 local", "text", "09:00–10:00 local"),
    ],
)
def test_format_value(value, unit, expected):
    assert format_value(value, unit) == expected


def test_weakest_confidence_takes_the_floor():
    """A roll-up is only as trustworthy as its shakiest input."""
    assert weakest_confidence(["high", "high"]) == "high"
    assert weakest_confidence(["high", "low", "medium"]) == "low"
    assert weakest_confidence([]) == "low"


def test_scope_serialises_its_boundaries():
    payload = Scope(
        level="project", key="project:P", label="P", since="2026-01-01", repos=("a", "b")
    ).to_dict()
    assert payload["repos"] == ["a", "b"]
    assert payload["since"] == "2026-01-01"
