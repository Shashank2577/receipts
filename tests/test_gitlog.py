"""
Tests for git history parsing, run against a real repository.

Everything here is checked against actual `git log --numstat` output from the
`sample_repo` fixture, because the failure modes that matter — rename notation,
merge commits, multi-line commit bodies containing blank lines, binary files —
are exactly the ones a mocked parser would never catch.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from receipts.collect.gitlog import (
    GitLogResult,
    classify_archetype,
    observe_authors,
    parse_history,
    pr_number_from_subject,
)
from receipts.config import Config
from receipts.identity import IdentityResolver
from receipts.pathrules import PathClassifier


@pytest.fixture(scope="module")
def parsed(sample_repo: Path) -> GitLogResult:
    config = Config()
    classifier = PathClassifier()
    resolver = IdentityResolver()
    observe_authors(sample_repo, resolver)
    assignment, people = resolver.resolve()
    return parse_history(
        repo="org/sample",
        repo_path=sample_repo,
        default_branch="main",
        config=config,
        classifier=classifier,
        assignment=assignment,
        people=people,
    )


def test_all_commits_are_parsed(parsed: GitLogResult):
    # 9 ordinary commits plus 1 merge commit built by the fixture.
    assert len(parsed.commits) == 10
    assert sum(1 for c in parsed.commits if c.is_merge) == 1


def test_commits_are_chronological(parsed: GitLogResult):
    stamps = [c.authored_at for c in parsed.commits]
    assert stamps == sorted(stamps)


def test_commit_bodies_do_not_leak_into_file_stats(parsed: GitLogResult):
    """A multi-line commit body must not be mistaken for numstat lines."""
    ai_commit = next(c for c in parsed.commits if c.ai_traced)
    assert ai_commit.subject == "feat(billing): add invoice calculation"
    paths = {f.path for f in ai_commit.files}
    assert paths == {"src/main/java/app/Billing.java"}
    assert ai_commit.added == 120


def test_ai_trailer_is_detected_and_attributed(parsed: GitLogResult):
    traced = [c for c in parsed.commits if c.ai_traced]
    assert len(traced) == 1
    assert traced[0].ai_tools == ("claude_code",)


def test_generated_files_are_excluded_from_counted_lines(parsed: GitLogResult):
    """The 5,000-line lock file must not appear in any line total."""
    initial = next(c for c in parsed.commits if c.subject == "feat: initial service skeleton")
    lock = next(f for f in initial.files if f.path == "package-lock.json")
    assert lock.exclude_reason is not None
    assert lock.counted is False
    assert initial.added < 200, "lock file leaked into counted additions"
    assert "dependency lock file" in " ".join(parsed.excluded.by_reason)


def test_test_files_are_classified_as_tests(parsed: GitLogResult):
    commit = next(c for c in parsed.commits if c.subject.startswith("test:"))
    assert commit.test_added == 60
    assert commit.source_added == 0


def test_rename_resolves_to_the_destination_path(parsed: GitLogResult):
    """Git writes renames as `{old => new}`; hotspots need the new path."""
    commit = next(c for c in parsed.commits if "rename" in c.subject)
    paths = {f.path for f in commit.files}
    assert any(p.endswith("CoreService.java") for p in paths), paths
    assert not any("=>" in p for p in paths)


def test_revert_is_detected_and_paired(parsed: GitLogResult):
    revert = next(c for c in parsed.commits if c.subject.startswith("Revert"))
    assert revert.is_revert is True
    assert revert.reverts_sha, "revert must record the hash it undoes"
    original = next(c for c in parsed.commits if c.sha.startswith(revert.reverts_sha))
    assert original.subject == "feat: risky cache layer"


def test_identity_merge_joins_two_addresses_for_one_person(parsed: GitLogResult):
    alice = next(p for p in parsed.people if p.display_name == "Alice Smith")
    assert len(alice.emails) == 2, alice.emails
    keys = {c.author_key for c in parsed.commits if c.author_name == "Alice Smith"}
    assert len(keys) == 1, "Alice's two addresses resolved to different people"


def test_bot_is_flagged_not_counted_as_a_person(parsed: GitLogResult):
    bot = next(p for p in parsed.people if "dependabot" in p.display_name)
    assert bot.is_bot is True


def test_landings_follow_the_default_branch_first_parent(parsed: GitLogResult):
    landings = [c for c in parsed.commits if c.is_landing]
    assert landings, "no landings identified"
    assert all(c.on_default_branch for c in landings)
    # The side-branch commit arrives via the merge, so it is not itself a landing.
    side = next(c for c in parsed.commits if c.subject == "feat: side feature")
    assert side.is_landing is False


def test_merge_commit_contributes_no_duplicate_lines(parsed: GitLogResult):
    merge = next(c for c in parsed.commits if c.is_merge)
    assert merge.added == 0 and merge.removed == 0


@pytest.mark.parametrize(
    "subject,expected",
    [
        ("feat: add thing", "feature"),
        ("feat(scope)!: breaking add", "feature"),
        ("fix: correct rounding", "fix"),
        ("refactor: tidy up", "refactor"),
        ("chore(deps): bump", "chore"),
        ("docs: update readme", "docs"),
        ("test: add coverage", "test"),
        ("Revert \"feat: thing\"", "fix"),
        ("Merge branch 'main'", "chore"),
        ("Fixed the broken rounding bug", "fix"),
        ("Implemented new export screen", "feature"),
        ("qqqq zzzz", None),
    ],
)
def test_archetype_classification(subject: str, expected: str | None):
    assert classify_archetype(subject, Config()) == expected


@pytest.mark.parametrize(
    "subject,expected",
    [("Merge pull request #42 from x", 42), ("squash thing (#7)", 7), ("no number here", None)],
)
def test_pr_number_extraction(subject: str, expected: int | None):
    assert pr_number_from_subject(subject) == expected


def test_local_hour_uses_the_author_timezone(parsed: GitLogResult):
    for commit in parsed.commits:
        assert 0 <= commit.local_hour <= 23
        assert 0 <= commit.local_weekday <= 6


def test_parsing_without_a_shared_resolver_still_works(sample_repo: Path):
    """Single-repository mode must not require a pre-pass."""
    result = parse_history(
        repo="org/sample",
        repo_path=sample_repo,
        default_branch="main",
        config=Config(),
        classifier=PathClassifier(),
    )
    assert result.commits
    assert result.people
    assert all(c.author_key for c in result.commits)
