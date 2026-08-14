"""
Tests for repository acquisition.

The instruction behind this tool was explicit that the source repositories must not be
touched. That is a property worth testing rather than trusting, so these tests assert the
write-refusal guard directly and confirm that reads work against a real repository.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from receipts.collect.clone import (
    GitError,
    detect_default_branch,
    list_tree,
    read_file,
    run_git,
)


@pytest.mark.parametrize(
    "args",
    [
        ["push", "origin", "main"],
        ["push", "--force", "origin", "HEAD"],
        ["remote", "add", "evil", "https://example.com/x.git"],
        ["remote", "set-url", "origin", "https://example.com/x.git"],
    ],
)
def test_write_operations_against_a_remote_are_refused(sample_repo: Path, args):
    """The guard that makes 'we never modify your repositories' checkable."""
    with pytest.raises(GitError, match="refusing to run a write operation"):
        run_git(sample_repo, args)


def test_ordinary_reads_are_allowed(sample_repo: Path):
    output = run_git(sample_repo, ["log", "--oneline", "-1"])
    assert output.strip()


def test_a_failing_git_command_surfaces_its_stderr(sample_repo: Path):
    with pytest.raises(GitError, match="failed"):
        run_git(sample_repo, ["log", "refs/heads/no-such-branch"])


def test_default_branch_detection(sample_repo: Path):
    assert detect_default_branch(sample_repo) == "main"


def test_default_branch_falls_back_when_head_is_unset(tmp_path: Path):
    """A bare mirror does not always have a usable HEAD."""
    repo = tmp_path / "bare.git"
    subprocess.run(["git", "init", "--bare", "--initial-branch=trunk", str(repo)],
                   capture_output=True, check=True)
    assert detect_default_branch(repo) in ("trunk", "HEAD")


def test_list_tree_reads_the_file_list(sample_repo: Path):
    paths = list_tree(sample_repo, "main")
    assert "README.md" in paths
    assert any(p.endswith("Billing.java") for p in paths)


def test_list_tree_on_a_missing_ref_returns_empty_rather_than_raising(sample_repo: Path):
    assert list_tree(sample_repo, "refs/heads/nope") == []


def test_read_file_returns_content(sample_repo: Path):
    content = read_file(sample_repo, "main", "README.md")
    assert content is not None and "# App" in content


def test_read_file_returns_none_for_a_missing_path(sample_repo: Path):
    assert read_file(sample_repo, "main", "does/not/exist.java") is None


def test_read_file_skips_files_over_the_size_limit(sample_repo: Path):
    """Large files are skipped rather than loaded, to bound memory on big repositories."""
    assert read_file(sample_repo, "main", "package-lock.json", max_bytes=100) is None
    assert read_file(sample_repo, "main", "package-lock.json", max_bytes=10_000_000) is not None


def test_reading_does_not_create_a_working_tree(sample_repo: Path):
    """Nothing in the read path may check files out."""
    before = sorted(p.name for p in sample_repo.iterdir())
    list_tree(sample_repo, "main")
    read_file(sample_repo, "main", "README.md")
    run_git(sample_repo, ["log", "--numstat", "-5"])
    assert sorted(p.name for p in sample_repo.iterdir()) == before
