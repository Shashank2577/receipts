"""
Tests for the rework model.

Each case is small enough to compute by hand, which is the point: the rework rate
is the number leadership will question hardest, so its behaviour needs to be
obvious rather than merely tested.
"""

from __future__ import annotations

from factories import make_commit

from receipts.metrics.rework import compute_rework


def test_no_rework_when_nothing_is_rewritten():
    commits = [make_commit("a", added=100, day=1), make_commit("b", added=50, day=2,
                                                               path="src/app/Other.java")]
    result = compute_rework(commits, window_days=21)
    assert result.added_lines == 150
    assert result.reworked_lines == 0
    assert result.rate == 0.0


def test_lines_rewritten_inside_the_window_count_as_rework():
    """100 lines written, 40 of them removed four days later -> 40/100 = 40%."""
    commits = [
        make_commit("a", added=100, day=1),
        make_commit("b", added=0, removed=40, day=5),
    ]
    result = compute_rework(commits, window_days=21)
    assert result.added_lines == 100
    assert result.reworked_lines == 40
    assert result.rate == 40.0


def test_removal_outside_the_window_is_maintenance_not_rework():
    commits = [
        make_commit("a", added=100, day=1),
        make_commit("b", added=0, removed=90, day=28),
    ]
    result = compute_rework(commits, window_days=21)
    assert result.reworked_lines == 0, "deleting month-old code is maintenance, not rework"


def test_removals_cannot_exceed_the_additions_available():
    """Deleting more than was recently added does not inflate the rate above 100%."""
    commits = [
        make_commit("a", added=10, day=1),
        make_commit("b", added=0, removed=500, day=2),
    ]
    result = compute_rework(commits, window_days=21)
    assert result.reworked_lines == 10
    assert result.rate == 100.0


def test_rework_is_scoped_per_file():
    commits = [
        make_commit("a", added=100, day=1, path="src/app/A.java"),
        make_commit("b", added=0, removed=100, day=2, path="src/app/B.java"),
    ]
    result = compute_rework(commits, window_days=21)
    assert result.reworked_lines == 0, "removals in one file must not consume another file's additions"


def test_a_commit_editing_its_own_additions_is_not_rework():
    commits = [make_commit("a", added=100, removed=100, day=1)]
    result = compute_rework(commits, window_days=21)
    assert result.reworked_lines == 0


def test_most_recent_additions_are_consumed_first():
    """Last-in-first-out: the newest code is what gets rewritten."""
    commits = [
        make_commit("old", added=50, day=1, ai=()),
        make_commit("new", added=50, day=10, ai=("claude_code",)),
        make_commit("rewrite", added=0, removed=50, day=11),
    ]
    result = compute_rework(commits, window_days=21)
    assert result.reworked_lines == 50
    assert result.cohort("ai").reworked == 50, "the newer AI-traced addition should be consumed"
    assert result.cohort("human").reworked == 0


def test_cohorts_split_by_the_originating_commit():
    commits = [
        make_commit("ai1", added=100, day=1, ai=("claude_code",)),
        make_commit("h1", added=100, day=1, path="src/app/H.java"),
        make_commit("rw_ai", added=0, removed=60, day=3),
        make_commit("rw_h", added=0, removed=20, day=3, path="src/app/H.java"),
    ]
    result = compute_rework(commits, window_days=21)
    assert result.cohort("ai").added == 100
    assert result.cohort("ai").rate == 60.0
    assert result.cohort("human").added == 100
    assert result.cohort("human").rate == 20.0


def test_events_name_both_commits_involved():
    """The evidence requirement: a reader must be able to open both commits."""
    commits = [
        make_commit("origin1", added=200, day=1, subject="feat: first pass"),
        make_commit("fixer1", added=0, removed=150, day=4, subject="fix: rework first pass"),
    ]
    result = compute_rework(commits, window_days=21)
    event = result.top_events(1)[0]
    assert event.lines == 150
    assert event.original.sha == "origin1"
    assert event.rewriter.sha == "fixer1"
    assert event.days_between == 3.0
    assert event.path == "src/app/Main.java"
    assert event.cohort == "human"


def test_monthly_totals_are_keyed_to_when_the_lines_were_written():
    commits = [
        make_commit("a", added=100, day=1),
        make_commit("b", added=0, removed=50, day=3),
    ]
    result = compute_rework(commits, window_days=21)
    assert result.by_month["2026-03"].added == 100
    assert result.by_month["2026-03"].reworked == 50
    assert result.by_month["2026-03"].rate == 50.0


def test_merge_commits_are_ignored():
    commits = [
        make_commit("a", added=100, day=1),
        make_commit("m", added=100, removed=100, day=2, parents=2),
    ]
    result = compute_rework(commits, window_days=21)
    assert result.added_lines == 100, "merge commit lines were double counted"
    assert result.reworked_lines == 0


def test_rate_is_none_when_nothing_was_added():
    result = compute_rework([], window_days=21)
    assert result.rate is None
    assert result.added_lines == 0


def test_top_files_ranks_by_rework_volume():
    commits = [
        make_commit("a", added=200, day=1, path="src/app/Hot.java"),
        make_commit("b", added=0, removed=180, day=2, path="src/app/Hot.java"),
        make_commit("c", added=100, day=1, path="src/app/Cool.java"),
        make_commit("d", added=0, removed=10, day=2, path="src/app/Cool.java"),
    ]
    result = compute_rework(commits, window_days=21)
    top = result.top_files(2)
    assert top[0][1] == "src/app/Hot.java"
    assert top[0][2] == 180
    assert top[1][2] == 10
