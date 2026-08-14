"""
Tests for the metrics engine.

The first block is the most important in the repository: it asserts, over every
metric the engine can emit, that the citation contract actually holds on real
computed output rather than on hand-built examples. If someone adds a metric
without evidence, these fail.

The second block checks specific arithmetic on a dataset small enough to verify
by eye, so a wrong median or a mis-divided percentage cannot hide behind
plausible-looking output.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from factories import make_commit, make_pr

from receipts.config import Config
from receipts.evidence import Scope
from receipts.glossary import DEFINITIONS
from receipts.metrics import build_series, compute_all, hour_weekday_heatmap
from receipts.model import Dataset, RepoMeta, StructureStats


@pytest.fixture
def computed(dataset: Dataset, config: Config):
    scope = Scope(level="org", key="org:all", label="All", repos=("org/app",))
    return compute_all(dataset, scope, config)


# --------------------------------------------------------------------------- #
# The citation contract, checked on real engine output
# --------------------------------------------------------------------------- #


def test_every_defined_metric_is_emitted(computed):
    metrics, _ = computed
    emitted = {m.id for m in metrics}
    missing = set(DEFINITIONS) - emitted
    assert not missing, f"defined but never emitted: {sorted(missing)}"


def test_every_emitted_metric_has_a_definition(computed):
    metrics, _ = computed
    for metric in metrics:
        assert metric.id in DEFINITIONS, f"{metric.id} has no glossary definition"


def test_every_metric_validates(computed):
    metrics, _ = computed
    for metric in metrics:
        metric.validate()


def test_every_metric_with_a_value_cites_at_least_one_record(computed):
    """The core promise: no number on screen without a traceable source."""
    metrics, _ = computed
    for metric in metrics:
        if metric.value is None:
            continue
        assert metric.sources, f"{metric.id} reports {metric.value!r} with no sources"


def test_every_metric_formula_shows_its_real_numbers(computed):
    metrics, _ = computed
    for metric in metrics:
        assert "{" not in metric.formula, f"{metric.id} formula has an unfilled placeholder"
        assert metric.inputs, f"{metric.id} has no inputs to recompute from"


def test_proxies_and_inferences_carry_caveats(computed):
    metrics, _ = computed
    for metric in metrics:
        if metric.tier != "measured":
            assert metric.caveats, f"{metric.id} is {metric.tier} but states no caveats"


def test_exemplars_explain_why_they_are_evidence(computed):
    metrics, _ = computed
    for metric in metrics:
        for exemplar in metric.exemplars:
            assert len(exemplar.headline) > 15, f"{metric.id} exemplar headline is too terse"
            assert len(exemplar.why_this_proves_it) > 40, (
                f"{metric.id} exemplar does not explain why it is evidence"
            )
            assert exemplar.source.detail, f"{metric.id} exemplar source has no detail"


def test_ai_metrics_never_claim_to_be_measurements(computed):
    """Inferred AI metrics must carry the floor wording; imported ones are exempt."""
    from test_glossary import MEASURED_AI_METRICS

    metrics, _ = computed
    for metric in metrics:
        if metric.family != "ai" or metric.id in MEASURED_AI_METRICS:
            continue
        assert metric.tier == "inferred"
        blob = " ".join([metric.label, *metric.caveats]).lower()
        assert "floor" in blob or "lower bound" in blob


def test_sources_carry_links_where_a_link_exists(computed):
    """A citation a reader cannot open is not much of a citation."""
    metrics, _ = computed
    linkable = [
        source
        for metric in metrics
        for source in metric.sources
        if source.kind in ("commit", "pull_request", "file", "branch")
    ]
    assert linkable, "no linkable sources were produced at all"
    assert all(source.url for source in linkable), "a commit/PR/file source has no URL"


# --------------------------------------------------------------------------- #
# Behaviour on an empty scope
# --------------------------------------------------------------------------- #


def test_empty_dataset_reports_not_available_rather_than_zero():
    """'No data' and 'zero' are different findings and must not be conflated."""
    empty = Dataset(repos=(RepoMeta(name="org/app", url="https://x/y", default_branch="main"),))
    scope = Scope(level="repo", key="repo:org/app", label="org/app")
    metrics, rework = compute_all(empty, scope, Config())

    for metric in metrics:
        metric.validate()
        assert metric.no_sources_reason or metric.sources, f"{metric.id} has neither"

    assert metrics.require("delivery.lead_time_p50").value is None
    assert metrics.require("quality.rework_rate").value is None
    assert metrics.require("velocity.commits_total").value == 0
    assert rework.added_lines == 0


def test_empty_scope_produces_no_series():
    empty = Dataset()
    metrics, rework = compute_all(empty, Scope(level="org", key="k", label="l"), Config())
    assert build_series(empty, rework) == []


# --------------------------------------------------------------------------- #
# Arithmetic, on numbers checkable by eye
# --------------------------------------------------------------------------- #


def test_commit_and_line_totals(computed):
    metrics, _ = computed
    # Fixture: four commits adding 100+200+100+50 = 450 counted lines, plus a
    # 20-line test file on the first commit -> 470.
    assert metrics.require("velocity.commits_total").value == 4
    assert metrics.require("velocity.lines_added").value == 470
    assert metrics.require("velocity.lines_removed").value == 150
    assert metrics.require("velocity.net_lines").value == 320


def test_ai_shares_use_the_right_denominators(computed):
    metrics, _ = computed
    # One of four commits is AI-traced -> 25%. It added 200 of 470 lines -> 42.6%.
    assert metrics.require("ai.detected_commit_share").value == 25.0
    assert metrics.require("ai.detected_line_share").value == pytest.approx(42.6, abs=0.1)
    # One of two humans has a trace -> 50%.
    assert metrics.require("ai.adopter_share").value == 50.0


def test_test_ratio_uses_added_lines(computed):
    metrics, _ = computed
    assert metrics.require("quality.test_line_ratio").value == pytest.approx(4.3, abs=0.1)


def test_review_metrics_reflect_the_unreviewed_self_merge(computed):
    metrics, _ = computed
    # Two merged PRs, one reviewed -> 50%. One of two was self-merged -> 50%.
    assert metrics.require("process.review_coverage").value == 50.0
    assert metrics.require("process.self_merge_share").value == 50.0


def test_lead_time_median_of_two_values(computed):
    metrics, _ = computed
    # Merged after 10h and 0.2h -> median 5.1h.
    assert metrics.require("delivery.lead_time_p50").value == pytest.approx(5.1, abs=0.05)


def test_bus_factor_and_concentration(computed):
    metrics, _ = computed
    # Alice: 100+20+200 = 320 churn. Bob: 250+50 = 300. Alice alone exceeds half.
    assert metrics.require("people.bus_factor").value == 1
    assert metrics.require("people.top_contributor_share").value == pytest.approx(51.6, abs=0.2)
    assert metrics.require("people.active_contributors").value == 2


def test_after_hours_detection(computed):
    metrics, _ = computed
    # One of four commits at 22:00 -> 25%.
    assert metrics.require("temporal.after_hours_share").value == 25.0


def test_stale_branch_share(computed):
    metrics, _ = computed
    # Two branches, one last touched in 2024 -> 50%.
    assert metrics.require("process.stale_branch_share").value == 50.0
    assert metrics.require("process.branch_count").value == 2


def test_imported_ai_metrics_report_not_available_without_an_export(computed):
    """They are emitted even with nothing imported, so a reader learns the data exists."""
    metrics, _ = computed
    for metric_id in ("ai.native_acceptance_rate", "ai.native_lines_accepted",
                      "ai.floor_understatement"):
        metric = metrics.require(metric_id)
        assert metric.value is None
        assert "--native-analytics" in (metric.no_sources_reason or ""), (
            "the metric should tell the reader how to obtain this evidence"
        )


def test_metrics_without_underlying_data_are_unavailable(computed):
    """CI and structure metrics must not report zero when nothing was collected."""
    metrics, _ = computed
    for metric_id in ("ci.failure_rate", "ci.duration_p50_minutes", "quality.duplication_rate"):
        assert metrics.require(metric_id).value is None, metric_id


# --------------------------------------------------------------------------- #
# Drill-down consistency
# --------------------------------------------------------------------------- #


def test_repo_scope_matches_org_scope_for_a_single_repo(dataset: Dataset, config: Config):
    """Drill-down is filtering, so a one-repo org and that repo must agree exactly."""
    org, _ = compute_all(dataset, Scope(level="org", key="o", label="o"), config)
    repo, _ = compute_all(
        dataset.for_repo("org/app"), Scope(level="repo", key="r", label="r"), config
    )
    for metric in org:
        assert repo.require(metric.id).value == metric.value, (
            f"{metric.id} differs between org and single-repo scope"
        )


def test_person_scope_narrows_to_that_person(dataset: Dataset, config: Config):
    subset = dataset.for_person("bob")
    metrics, _ = compute_all(subset, Scope(level="person", key="person:bob", label="Bob"), config)
    assert metrics.require("velocity.commits_total").value == 2
    assert metrics.require("people.active_contributors").value == 1
    assert metrics.require("ai.detected_commit_share").value == 0.0


def test_bots_are_excluded_from_person_scopes(dataset: Dataset):
    """A bot must never appear as a contributor."""
    assert all(not p.is_bot for p in dataset.active_people())


def test_time_filter_narrows_the_window(dataset: Dataset, config: Config):
    subset = dataset.filter(since=datetime(2026, 3, 5, tzinfo=timezone.utc))
    metrics, _ = compute_all(subset, Scope(level="org", key="o", label="o"), config)
    assert metrics.require("velocity.commits_total").value == 2


# --------------------------------------------------------------------------- #
# Series and heatmap
# --------------------------------------------------------------------------- #


def test_series_points_carry_their_own_arithmetic(dataset: Dataset, config: Config):
    _, rework = compute_all(dataset, Scope(level="org", key="o", label="o"), config)
    series = {s.id: s for s in build_series(dataset, rework)}
    assert {"commits", "ai_share", "test_ratio", "rework", "lead_time",
            "review_coverage", "contributors", "after_hours", "lines"} <= set(series)
    for entry in series.values():
        assert entry.points, f"series {entry.id} has no points"
        for point in entry.points:
            assert point.detail, f"series {entry.id} point {point.month} has no supporting detail"


def test_heatmap_is_a_full_week_grid(dataset: Dataset):
    heatmap = hour_weekday_heatmap(dataset)
    assert len(heatmap["grid"]) == 7
    assert all(len(row) == 24 for row in heatmap["grid"])
    assert heatmap["total"] == 4
    assert heatmap["note"]


# --------------------------------------------------------------------------- #
# Structure-derived metrics
# --------------------------------------------------------------------------- #


def test_structure_metrics_appear_once_a_scan_has_run(dataset: Dataset, config: Config):
    scanned = Dataset(
        commits=dataset.commits,
        pull_requests=dataset.pull_requests,
        branches=dataset.branches,
        people=dataset.people,
        projects=dataset.projects,
        repos=(
            RepoMeta(
                name="org/app",
                url="https://github.com/org/app",
                default_branch="main",
                structure=StructureStats(
                    files_scanned=10,
                    lines_scanned=1000,
                    comment_lines=120,
                    functions=50,
                    long_functions=10,
                    nesting_depths=tuple([2] * 40 + [7] * 10),
                    duplicated_lines=90,
                    duplicate_blocks=(("src/A.java:10", "src/B.java:20", 2),),
                    long_function_examples=(("src/A.java", "process", 220),),
                ),
            ),
        ),
    )
    metrics, _ = compute_all(scanned, Scope(level="repo", key="r", label="r"), config)
    assert metrics.require("quality.long_function_share").value == 20.0
    assert metrics.require("quality.duplication_rate").value == 9.0
    assert metrics.require("quality.comment_density").value == 12.0
    assert metrics.require("quality.max_nesting_p90").value == pytest.approx(7.0, abs=0.5)


# --------------------------------------------------------------------------- #
# Delivery proxies
# --------------------------------------------------------------------------- #


def test_change_failure_rate_and_mttr_pair_reverts():
    commits = (
        make_commit("bad0", day=1, subject="feat: risky thing"),
        make_commit("rev0", day=2, subject='Revert "feat: risky thing"', revert_of="bad0"),
        make_commit("ok1", day=3, subject="feat: fine thing"),
        make_commit("ok2", day=4, subject="feat: another"),
    )
    ds = Dataset(
        commits=commits,
        repos=(RepoMeta(name="org/app", url="https://github.com/org/app", default_branch="main"),),
    )
    metrics, _ = compute_all(ds, Scope(level="repo", key="r", label="r"), Config())
    assert metrics.require("delivery.change_failure_rate").value == 25.0
    assert metrics.require("delivery.mttr_hours").value == pytest.approx(24.0, abs=0.1)


def test_direct_push_share_counts_untraceable_landings():
    commits = (
        make_commit("tracked", day=1, subject="feat: reviewed work"),
        make_commit("direct1", day=2, subject="hotfix: straight to main"),
    )
    ds = Dataset(
        commits=commits,
        pull_requests=(make_pr(1, commit_shas=("tracked",)),),
        repos=(RepoMeta(name="org/app", url="https://github.com/org/app", default_branch="main"),),
    )
    metrics, _ = compute_all(ds, Scope(level="repo", key="r", label="r"), Config())
    assert metrics.require("process.direct_push_share").value == 50.0
