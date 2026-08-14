"""
Tests for the record model and its filtering.

Filtering *is* the drill-down mechanism, so its semantics are load-bearing: a filter that
leaks a commit from another repository, or silently keeps a bot, would corrupt every
number in the scope beneath it.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from factories import make_commit, make_pr

from receipts.model import (
    COUNTED_KINDS,
    Branch,
    Dataset,
    FileChange,
    Person,
    Project,
    RepoMeta,
    iter_months,
    month_bounds,
    quarter_of,
)


@pytest.fixture
def ds() -> Dataset:
    return Dataset(
        commits=(
            make_commit("a1", repo="org/app", author="alice", day=1),
            make_commit("a2", repo="org/app", author="bot", day=2),
            make_commit("b1", repo="org/lib", author="alice", day=10),
            make_commit("b2", repo="org/lib", author="bob", name="Bob", day=20),
            make_commit("m1", repo="org/app", author="alice", day=21, parents=2),
        ),
        pull_requests=(
            make_pr(1, repo="org/app", author="alice", opened_day=1),
            make_pr(2, repo="org/lib", author="bob", opened_day=12, merged_after_hours=None,
                    reviewer=None, merged_by=None),
        ),
        branches=(
            Branch(repo="org/app", name="main", last_commit_at=None, is_default=True),
            Branch(repo="org/lib", name="main", last_commit_at=None, is_default=True),
        ),
        repos=(
            RepoMeta(name="org/app", url="https://github.com/org/app", default_branch="main"),
            RepoMeta(name="org/lib", url="https://github.com/org/lib", default_branch="main"),
        ),
        people=(
            Person(key="alice", display_name="Alice", emails=("a@x",), names=("Alice",),
                   github_login="alice"),
            Person(key="bob", display_name="Bob", emails=("b@x",), names=("Bob",),
                   github_login="bob"),
            Person(key="bot", display_name="ci[bot]", emails=("c@x",), names=("ci[bot]",),
                   is_bot=True),
        ),
        projects=(Project(name="P", repos=("org/app", "org/lib")),),
        collected_at=datetime(2026, 4, 1, tzinfo=timezone.utc),
    )


def test_bots_are_excluded_by_default(ds):
    """A bot out-committing a team would corrupt every per-person percentage."""
    assert len(ds.filter().commits) == 4
    assert "bot" not in {c.author_key for c in ds.filter().commits}
    assert len(ds.filter(include_bots=True).commits) == 5


def test_repo_filter_does_not_leak_across_repositories(ds):
    app = ds.for_repo("org/app")
    assert {c.repo for c in app.commits} == {"org/app"}
    assert {p.repo for p in app.pull_requests} == {"org/app"}
    assert {b.repo for b in app.branches} == {"org/app"}
    assert {r.name for r in app.repos} == {"org/app"}


def test_project_filter_covers_all_member_repositories(ds):
    project = ds.for_project(ds.projects[0])
    assert {c.repo for c in project.commits} == {"org/app", "org/lib"}


def test_person_filter_narrows_commits_and_their_pull_requests(ds):
    alice = ds.for_person("alice")
    assert {c.author_key for c in alice.commits} == {"alice"}
    assert [p.number for p in alice.pull_requests] == [1], (
        "person scope should include pull requests matched via GitHub login"
    )


def test_person_filter_for_someone_with_no_login_yields_no_pull_requests(ds):
    bot = ds.filter(people=["bot"], include_bots=True)
    assert bot.commits
    assert bot.pull_requests == ()


def test_time_filter_is_inclusive_of_the_boundary(ds):
    since = datetime(2026, 3, 10, 10, 0, tzinfo=timezone.utc)
    assert {c.sha for c in ds.filter(since=since).commits} == {"b1", "b2", "m1"}
    until = datetime(2026, 3, 2, tzinfo=timezone.utc)
    assert {c.sha for c in ds.filter(until=until).commits} == {"a1"}


def test_filters_compose(ds):
    subset = ds.filter(repos=["org/lib"], people=["alice"])
    assert {c.sha for c in subset.commits} == {"b1"}


def test_filtering_returns_a_new_dataset_and_leaves_the_original_intact(ds):
    before = len(ds.commits)
    ds.for_repo("org/app")
    assert len(ds.commits) == before


def test_merge_commits_are_separable(ds):
    assert len(ds.commits) == 5
    assert len(ds.non_merge_commits) == 4
    assert all(not c.is_merge for c in ds.non_merge_commits)


def test_pull_request_state_helpers(ds):
    assert [p.number for p in ds.merged_prs] == [1]
    assert [p.number for p in ds.open_prs] == [2]


def test_active_people_reflects_the_filtered_view(ds):
    assert {p.key for p in ds.active_people()} == {"alice", "bob"}
    assert {p.key for p in ds.for_repo("org/app").active_people()} == {"alice"}


def test_date_range_and_span(ds):
    # Measured over non-merge commits only, so the day-21 merge commit does not
    # extend the observed window past the last real piece of work on day 20.
    first, last = ds.date_range()
    assert first.day == 1 and last.day == 20
    assert ds.span_weeks() > 2.5
    assert Dataset().span_weeks() == 1.0, "an empty span must not divide by zero"


def test_repo_metadata_lookup(ds):
    assert ds.repo_url("org/app") == "https://github.com/org/app"
    assert ds.repo_url("org/nope") is None
    assert ds.person_name("alice") == "Alice"
    assert ds.person_name("unknown") == "unknown"


def test_empty_dataset_is_detectable():
    assert Dataset().is_empty() is True
    assert Dataset(commits=(make_commit("a"),)).is_empty() is False


# --------------------------------------------------------------------------- #
# Commit and file arithmetic
# --------------------------------------------------------------------------- #


def test_only_counted_files_contribute_to_line_totals():
    commit = make_commit("x", added=100)
    lock = FileChange(path="package-lock.json", added=9000, removed=9000, kind="generated",
                      exclude_reason="dependency lock file")
    from dataclasses import replace

    commit = replace(commit, files=commit.files + (lock,))
    assert commit.added == 100, "an excluded file leaked into the line total"
    assert commit.churn == 100
    assert lock.counted is False
    assert len(commit.counted_files) == 1


def test_test_and_source_lines_are_separable():
    commit = make_commit("x", added=100, test_added=40)
    assert commit.source_added == 100
    assert commit.test_added == 40
    assert commit.added == 140


def test_counted_kinds_are_the_human_authored_ones():
    assert {"source", "test", "config", "docs"} == COUNTED_KINDS


def test_ai_trace_flag():
    assert make_commit("x").ai_traced is False
    assert make_commit("x", ai=("claude_code",)).ai_traced is True


def test_commit_url_needs_a_repo_url():
    commit = make_commit("abc123")
    assert commit.url("https://github.com/org/app") == "https://github.com/org/app/commit/abc123"
    assert commit.url(None) is None


def test_pull_request_review_helpers():
    third_party = make_pr(1, author="alice", reviewer="bob")
    assert third_party.has_review is True
    self_reviewed = make_pr(2, author="alice", reviewer="alice")
    assert self_reviewed.has_review is False, "a self-review is not the control review measures"
    assert make_pr(3, author="alice", merged_by="alice").self_merged is True
    assert make_pr(4, author="alice", merged_by="bob").self_merged is False


def test_pull_request_timing_helpers():
    pr = make_pr(1, merged_after_hours=36.0, review_after_hours=6.0)
    assert pr.hours_to_merge() == pytest.approx(36.0)
    assert pr.hours_to_first_review() == pytest.approx(6.0)
    assert make_pr(2, merged_after_hours=None).hours_to_merge() is None
    assert make_pr(3, reviewer=None).hours_to_first_review() is None


# --------------------------------------------------------------------------- #
# Date helpers
# --------------------------------------------------------------------------- #


def test_month_bounds_wraps_the_year():
    start, end = month_bounds("2026-12")
    assert start.month == 12 and start.year == 2026
    assert end.month == 1 and end.year == 2027


def test_quarter_of():
    assert quarter_of(datetime(2026, 1, 5, tzinfo=timezone.utc)) == "2026-Q1"
    assert quarter_of(datetime(2026, 7, 5, tzinfo=timezone.utc)) == "2026-Q3"
    assert quarter_of(datetime(2026, 12, 31, tzinfo=timezone.utc)) == "2026-Q4"


def test_iter_months_includes_empty_months():
    """A month with no activity is information; omitting it invents a trend."""
    months = list(
        iter_months(
            datetime(2025, 11, 20, tzinfo=timezone.utc),
            datetime(2026, 2, 3, tzinfo=timezone.utc),
        )
    )
    assert months == ["2025-11", "2025-12", "2026-01", "2026-02"]


def test_iter_months_single_month():
    same = datetime(2026, 5, 5, tzinfo=timezone.utc)
    assert list(iter_months(same, same)) == ["2026-05"]


def test_exclusions_are_recomputed_per_scope_not_inherited():
    """A repository citation must not quote org-wide exclusion totals."""
    from dataclasses import replace

    app = replace(
        make_commit("a1", repo="org/app"),
        files=(
            FileChange(path="src/App.java", added=50, removed=0, kind="source"),
            FileChange(path="package-lock.json", added=9000, removed=0, kind="generated",
                       exclude_reason="dependency lock file"),
        ),
    )
    lib = replace(
        make_commit("b1", repo="org/lib"),
        files=(
            FileChange(path="src/Lib.java", added=30, removed=0, kind="source"),
            FileChange(path="dist/bundle.js", added=4000, removed=0, kind="generated",
                       exclude_reason="build output directory"),
        ),
    )
    dataset = Dataset(
        commits=(app, lib),
        repos=(
            RepoMeta(name="org/app", url="https://x/app", default_branch="main"),
            RepoMeta(name="org/lib", url="https://x/lib", default_branch="main"),
        ),
    )
    only_app = dataset.for_repo("org/app")
    assert only_app.excluded.total_lines == 9000
    assert "dependency lock file" in only_app.excluded.by_reason
    assert "build output directory" not in only_app.excluded.by_reason, (
        "another repository's exclusions leaked into this scope"
    )
    assert dataset.filter().excluded.total_lines == 13000
