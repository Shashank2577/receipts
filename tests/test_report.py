"""
Tests for report assembly.

Two properties matter most here and are asserted directly:

  * drill-down is arithmetically sound — a repository's numbers are recomputed
    from its own records, not derived from the project's summary;
  * headline selection is deterministic — the same data always produces the same
    findings, so nobody has to wonder whether a finding appeared because the
    report was regenerated.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from factories import make_commit, make_pr

from receipts.config import Config
from receipts.model import Branch, Dataset, Project, RepoMeta
from receipts.pipeline import CollectionReport, RepoOutcome
from receipts.report import build_report, data_quality


@pytest.fixture
def collection() -> CollectionReport:
    report = CollectionReport(started_at=datetime(2026, 3, 10, tzinfo=timezone.utc))
    report.finished_at = datetime(2026, 3, 10, 0, 2, tzinfo=timezone.utc)
    report.outcomes = [RepoOutcome(repo="org/app", ok=True, seconds=12.0, commits=40)]
    return report


@pytest.fixture
def wide_dataset() -> Dataset:
    """Two repositories in two projects, with enough volume to trigger rules."""
    commits = []
    for i in range(1, 31):
        commits.append(
            make_commit(f"a{i}", repo="org/app", author="alice", day=(i % 28) + 1,
                        added=100, test_added=0)
        )
    for i in range(1, 31):
        commits.append(
            make_commit(f"b{i}", repo="org/lib", author="bob", name="Bob Jones",
                        day=(i % 28) + 1, added=80, test_added=30)
        )
    prs = [make_pr(n, repo="org/app", reviewer=None, merged_by="alice") for n in range(1, 11)]
    # Authored by bob and reviewed by alice: a genuine third-party review. Using
    # the same login for both would be a self-review, which does not count.
    prs += [make_pr(100 + n, repo="org/lib", author="bob", reviewer="alice", merged_by="alice")
            for n in range(1, 11)]
    return Dataset(
        commits=tuple(commits),
        pull_requests=tuple(prs),
        branches=(
            Branch(repo="org/app", name="main",
                   last_commit_at=datetime(2026, 3, 9, tzinfo=timezone.utc), is_default=True),
        ),
        repos=(
            RepoMeta(name="org/app", url="https://github.com/org/app", default_branch="main"),
            RepoMeta(name="org/lib", url="https://github.com/org/lib", default_branch="main"),
        ),
        people=(),
        projects=(
            Project(name="Product", repos=("org/app",)),
            Project(name="Shared", repos=("org/lib",)),
        ),
        collected_at=datetime(2026, 3, 10, tzinfo=timezone.utc),
    )


def test_report_contains_every_level_of_the_hierarchy(wide_dataset, collection):
    report = build_report(wide_dataset, Config(), collection)
    keys = set(report["scopes"])
    assert "org:all" in keys
    assert "project:Product" in keys and "project:Shared" in keys
    assert "repo:org/app" in keys and "repo:org/lib" in keys
    assert report["root_scope"] == "org:all"


def test_project_children_link_to_their_repositories(wide_dataset, collection):
    report = build_report(wide_dataset, Config(), collection)
    assert report["scopes"]["project:Product"]["children"] == ["repo:org/app"]
    assert set(report["scopes"]["org:all"]["children"]) == {"project:Product", "project:Shared"}


def test_repo_numbers_are_recomputed_not_apportioned(wide_dataset, collection):
    """The whole point of filtering rather than aggregating."""
    report = build_report(wide_dataset, Config(), collection)
    org = {m["id"]: m for m in report["scopes"]["org:all"]["metrics"]}
    app = {m["id"]: m for m in report["scopes"]["repo:org/app"]["metrics"]}
    lib = {m["id"]: m for m in report["scopes"]["repo:org/lib"]["metrics"]}

    assert org["velocity.commits_total"]["value"] == 60
    assert app["velocity.commits_total"]["value"] == 30
    assert lib["velocity.commits_total"]["value"] == 30

    # app has no tests at all, lib does. An apportioned figure could not show this.
    assert app["quality.test_line_ratio"]["value"] == 0.0
    assert lib["quality.test_line_ratio"]["value"] > 20.0
    # And the org figure sits between them rather than equalling either.
    assert 0.0 < org["quality.test_line_ratio"]["value"] < lib["quality.test_line_ratio"]["value"]


def test_every_scope_carries_its_own_boundaries(wide_dataset, collection):
    report = build_report(wide_dataset, Config(), collection)
    for key, scope in report["scopes"].items():
        assert scope["scope"]["key"] == key
        assert scope["scope"]["label"]
        assert scope["facts"]["commits"] >= 0
        for metric in scope["metrics"]:
            assert metric["scope"]["key"] == key, "a metric is carrying the wrong scope"


def test_unmapped_repositories_are_grouped_visibly_not_dropped(collection):
    """A stale projects.yaml must be visible, not silently shrink the report."""
    dataset = Dataset(
        commits=tuple(make_commit(f"c{i}", repo="org/orphan", day=i + 1) for i in range(25)),
        repos=(RepoMeta(name="org/orphan", url="https://github.com/org/orphan",
                        default_branch="main"),),
        projects=(Project(name="Unassigned repositories", repos=("org/orphan",)),),
        collected_at=datetime(2026, 3, 10, tzinfo=timezone.utc),
    )
    report = build_report(dataset, Config(), collection)
    assert "project:Unassigned repositories" in report["scopes"]


def test_headlines_are_deterministic(wide_dataset, collection):
    first = build_report(wide_dataset, Config(), collection)["headlines"]
    second = build_report(wide_dataset, Config(), collection)["headlines"]
    assert [h["metric_id"] for h in first] == [h["metric_id"] for h in second]
    assert [h["scope_key"] for h in first] == [h["scope_key"] for h in second]


def test_headlines_fire_on_real_thresholds(wide_dataset, collection):
    report = build_report(wide_dataset, Config(), collection)
    ids = {h["metric_id"] for h in report["headlines"]}
    # app merges everything unreviewed and self-merged, and ships no tests.
    assert "process.review_coverage" in ids
    assert "process.self_merge_share" in ids
    assert "quality.test_line_ratio" in ids


def test_headlines_name_the_narrowest_scope_where_the_finding_is_true(wide_dataset, collection):
    report = build_report(wide_dataset, Config(), collection)
    coverage = next(h for h in report["headlines"] if h["metric_id"] == "process.review_coverage")
    assert coverage["scope_key"].startswith("repo:"), (
        "a finding should point at a repository someone can act on, not the whole org"
    )


def test_headlines_carry_an_action_and_their_evidence(wide_dataset, collection):
    report = build_report(wide_dataset, Config(), collection)
    for headline in report["headlines"]:
        assert headline["action"], "a finding with no recommended action is not actionable"
        assert headline["detail"]
        assert headline["value_display"]
        scope = report["scopes"][headline["scope_key"]]
        assert any(m["id"] == headline["metric_id"] for m in scope["metrics"])


def test_headlines_ignore_scopes_too_small_to_judge(collection):
    """Five commits must not produce a governance finding."""
    tiny = Dataset(
        commits=(make_commit("only", repo="org/tiny"),),
        pull_requests=(make_pr(1, repo="org/tiny", reviewer=None, merged_by="alice"),),
        repos=(RepoMeta(name="org/tiny", url="https://github.com/org/tiny",
                        default_branch="main"),),
        projects=(Project(name="Tiny", repos=("org/tiny",)),),
        collected_at=datetime(2026, 3, 10, tzinfo=timezone.utc),
    )
    report = build_report(tiny, Config(), collection)
    assert report["headlines"] == []


def test_headline_severity_ordering(wide_dataset, collection):
    report = build_report(wide_dataset, Config(), collection)
    rank = {"critical": 0, "warning": 1, "info": 2}
    order = [rank[h["severity"]] for h in report["headlines"]]
    assert order == sorted(order), "findings must be ordered most severe first"


def test_comparison_needs_enough_volume_on_both_sides(wide_dataset, collection):
    report = build_report(wide_dataset, Config(), collection)
    comparison = report["scopes"]["org:all"]["comparison"]
    assert comparison is not None
    assert comparison["before_commits"] >= 10 and comparison["after_commits"] >= 10
    assert comparison["rows"], "comparison produced no rows"
    assert comparison["caveat"], "a two-period comparison must carry its correlation caveat"
    for row in comparison["rows"]:
        assert row["before_display"] and row["after_display"]


def test_comparison_is_omitted_rather_than_faked_on_thin_history(collection):
    thin = Dataset(
        commits=tuple(make_commit(f"c{i}", day=i + 1) for i in range(12)),
        repos=(RepoMeta(name="org/app", url="https://github.com/org/app", default_branch="main"),),
        projects=(Project(name="P", repos=("org/app",)),),
        collected_at=datetime(2026, 3, 20, tzinfo=timezone.utc),
    )
    report = build_report(thin, Config(), collection)
    assert report["scopes"]["org:all"]["comparison"] is None


def test_person_scopes_exist_for_each_contributor(collection):
    from receipts.model import Person

    dataset = Dataset(
        commits=(
            make_commit("a1", author="alice"),
            make_commit("b1", author="bob", name="Bob Jones"),
        ),
        repos=(RepoMeta(name="org/app", url="https://github.com/org/app", default_branch="main"),),
        people=(
            Person(key="alice", display_name="Alice", emails=("a@x",), names=("Alice",)),
            Person(key="bob", display_name="Bob Jones", emails=("b@x",), names=("Bob Jones",)),
            Person(key="bot", display_name="ci[bot]", emails=("c@x",), names=("ci[bot]",),
                   is_bot=True),
        ),
        projects=(Project(name="P", repos=("org/app",)),),
        collected_at=datetime(2026, 3, 10, tzinfo=timezone.utc),
    )
    report = build_report(dataset, Config(), collection)
    assert "person:alice" in report["scopes"]
    assert "person:bob" in report["scopes"]
    assert "person:bot" not in report["scopes"], "a bot must not get a person scope"
    assert {p["key"] for p in report["navigation"]["people"]} == {"person:alice", "person:bob"}


def test_data_quality_states_the_hard_limits(wide_dataset, collection):
    quality = data_quality(wide_dataset, collection)
    titles = " ".join(limit["title"].lower() for limit in quality["structural_limits"])
    assert "floor" in titles, "the AI-is-a-floor limit must be stated"
    assert "backfilled" in titles or "retro" in titles
    assert "volume, not value" in titles
    assert quality["governance_note"]
    assert set(quality["confidence_legend"]) == {"high", "medium", "low"}
    assert set(quality["tier_legend"]) == {"measured", "proxy", "inferred"}


def test_data_quality_names_repos_missing_review_records(wide_dataset, collection):
    quality = data_quality(wide_dataset, collection)
    assert "org/app" in quality["coverage"]["no_review_records_in"]
    assert "org/lib" not in quality["coverage"]["no_review_records_in"]


def test_report_is_json_serialisable(wide_dataset, collection):
    import json

    report = build_report(wide_dataset, Config(), collection)
    text = json.dumps(report)
    assert len(text) > 10_000
    assert json.loads(text)["root_scope"] == "org:all"


def test_glossary_and_thresholds_travel_with_the_report(wide_dataset, collection):
    report = build_report(wide_dataset, Config(), collection)
    assert len(report["glossary"]["definitions"]) >= 50
    assert report["thresholds"]["rework_window_days"] == 21
    assert report["collection"]["llm_calls"] == 0


def test_percentage_metrics_are_compared_in_points_not_relative_percent(wide_dataset, collection):
    """0.2% -> 27.6% is "+27.4 points", not "+13,700%"."""
    report = build_report(wide_dataset, Config(), collection)
    rows = report["scopes"]["org:all"]["comparison"]["rows"]
    for row in rows:
        if row["unit"] == "percent" and row["before"] is not None and row["after"] is not None:
            assert row["change_points"] is not None, f"{row['metric_id']} has no point change"
            assert row["change_pct"] is None, (
                f"{row['metric_id']} reports a misleading relative change on a percentage"
            )
            assert row["change_points"] == pytest.approx(row["after"] - row["before"], abs=0.05)
        elif row["before"] is not None and row["after"] is not None and row["before"]:
            assert row["change_points"] is None
