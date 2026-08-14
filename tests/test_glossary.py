"""
Tests that every metric is actually explained.

The requirement is that a non-technical reader can understand any number on the
screen. These tests enforce the mechanical part of that: prose exists, is long
enough to be a real explanation rather than a restatement of the label, avoids
unexplained jargon, and every proxy or inference admits its limits.
"""

from __future__ import annotations

import re

import pytest

from receipts.definitions import ALL_DEFINITIONS, FAMILIES
from receipts.glossary import DEFINITIONS, define, glossary_payload

#: Jargon that must never appear unexplained in the plain-English text. These are
#: exactly the words a mixed audience stumbles on.
FORBIDDEN_IN_PLAIN_ENGLISH = (
    "churn", "p50", "p90", "percentile", "loc", "dora", "mttr", "cfr",
    "ast", "cyclomatic", "regex", "commit trailer", "numstat",
)


@pytest.mark.parametrize("definition", ALL_DEFINITIONS, ids=lambda d: d.id)
def test_definition_has_all_four_kinds_of_prose(definition):
    assert len(definition.plain_english) >= 80, "plain English text is too short to explain anything"
    assert len(definition.why_it_matters) >= 80, "why-it-matters must give a business consequence"
    assert len(definition.how_to_read) >= 60, "how-to-read must say what good and bad look like"
    assert definition.formula.strip(), "every metric needs a checkable formula"


@pytest.mark.parametrize("definition", ALL_DEFINITIONS, ids=lambda d: d.id)
def test_plain_english_avoids_jargon(definition):
    """The plain-English field is the one a non-technical reader relies on.

    Matched on word boundaries, so ordinary words that happen to contain a jargon
    string ("feast" contains "ast") are not flagged.
    """
    lowered = definition.plain_english.lower()
    for term in FORBIDDEN_IN_PLAIN_ENGLISH:
        pattern = r"\b" + re.escape(term) + r"\b"
        assert not re.search(pattern, lowered), (
            f"{definition.id} uses the jargon term {term!r} in its plain-English text. "
            "Put it in also_known_as instead and describe the thing in ordinary words."
        )


@pytest.mark.parametrize("definition", ALL_DEFINITIONS, ids=lambda d: d.id)
def test_prose_reads_as_sentences(definition):
    for field in ("plain_english", "why_it_matters", "how_to_read"):
        text = getattr(definition, field)
        assert text[0].isupper(), f"{definition.id}.{field} should start with a capital"
        assert text.rstrip().endswith((".", "?")), f"{definition.id}.{field} should end with a full stop"


@pytest.mark.parametrize("definition", ALL_DEFINITIONS, ids=lambda d: d.id)
def test_proxies_and_inferences_declare_their_limits(definition):
    if definition.tier in ("proxy", "inferred"):
        assert definition.caveats, (
            f"{definition.id} is a {definition.tier} but lists no caveats. Anything that is not "
            "directly measured must say what it cannot see."
        )


@pytest.mark.parametrize("definition", ALL_DEFINITIONS, ids=lambda d: d.id)
def test_formula_placeholders_are_named(definition):
    """Formulas must reference named inputs, so the arithmetic is recomputable."""
    placeholders = set(re.findall(r"\{(\w+)\}", definition.formula))
    assert placeholders, f"{definition.id} formula has no placeholders to fill with real numbers"
    assert "value" in placeholders, f"{definition.id} formula should end in the resulting value"


#: AI-family metrics that are legitimately measured rather than inferred.
#: `config_artifact_count` counts files that are actually present. The rest come
#: from a tool's own telemetry, imported with --native-analytics: the tool recorded
#: what happened, so calling those a "floor" would understate them instead.
MEASURED_AI_METRICS = {
    "ai.config_artifact_count",
    "ai.native_acceptance_rate",
    "ai.native_lines_accepted",
    "ai.floor_understatement",
}


@pytest.mark.parametrize("definition", ALL_DEFINITIONS, ids=lambda d: d.id)
def test_ai_metrics_are_never_presented_as_measurements(definition):
    """Every *inferred* AI metric must be quotable only as a floor.

    The exemptions are enumerated above and are all cases where the number really
    is measured. Everything else in the family must say so.
    """
    if definition.family != "ai" or definition.id in MEASURED_AI_METRICS:
        return
    assert definition.tier == "inferred", f"{definition.id} must be tier 'inferred'"
    blob = " ".join(
        [definition.label, definition.plain_english, definition.how_to_read, *definition.caveats]
    ).lower()
    assert any(
        marker in blob for marker in ("floor", "lower bound", "at least", "higher than")
    ), f"{definition.id} must state that it is a floor rather than a measurement"


def test_family_metadata_is_complete():
    for key, meta in FAMILIES.items():
        assert meta["label"] and meta["blurb"], f"family {key} is missing label or blurb"
    used = {d.family for d in ALL_DEFINITIONS}
    assert used <= set(FAMILIES), f"definitions reference unknown families: {used - set(FAMILIES)}"
    assert set(FAMILIES) == used, f"families with no metrics: {set(FAMILIES) - used}"


def test_measured_ai_metrics_state_their_coverage_window():
    """An imported figure is only measured for the dates the export covers."""
    from receipts.definitions import NATIVE_DEFINITIONS

    assert NATIVE_DEFINITIONS, "the native-analytics definitions should be registered"
    for definition in NATIVE_DEFINITIONS:
        assert definition.tier == "measured", f"{definition.id} should be measured"
        blob = " ".join(definition.caveats).lower()
        assert "cover" in blob or "window" in blob or "recorded" in blob, (
            f"{definition.id} must state that it only covers the exported window"
        )


def test_ids_are_unique_and_namespaced():
    ids = [d.id for d in ALL_DEFINITIONS]
    assert len(ids) == len(set(ids)), "duplicate metric ids"
    for metric_id in ids:
        family, _, rest = metric_id.partition(".")
        assert rest, f"{metric_id} is not namespaced as family.name"
        assert family in FAMILIES, f"{metric_id} has an unknown family prefix"


def test_define_raises_a_helpful_error_for_unknown_metrics():
    with pytest.raises(KeyError, match="no glossary definition"):
        define("velocity.made_up")


def test_render_formula_substitutes_real_numbers():
    definition = define("quality.rework_rate")
    rendered = definition.render_formula(
        {"reworked_lines": 1200, "added_lines": 5000, "window_days": 21, "value": 24.0}
    )
    assert "1,200" in rendered and "5,000" in rendered and "24" in rendered
    assert "{" not in rendered


def test_render_formula_survives_missing_inputs():
    """A metric bug must not hide the formula from the reader."""
    rendered = define("quality.rework_rate").render_formula({"reworked_lines": 5})
    assert "5" in rendered


def test_glossary_payload_is_exportable():
    payload = glossary_payload()
    assert len(payload["definitions"]) == len(DEFINITIONS)
    for family, meta in payload["families"].items():
        assert meta["metric_ids"], f"family {family} has no metrics listed"
    sample = payload["definitions"][0]
    for key in ("plain_english", "why_it_matters", "how_to_read", "formula", "caveats"):
        assert key in sample
