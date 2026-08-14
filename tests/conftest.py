"""
Shared fixtures.

The git fixtures build a **real** repository with real commits rather than mocking
`git log` output. Parsing git is the part of this system most likely to break
quietly — rename notation, binary files, merge commits, unusual commit bodies —
and a mock would happily agree with a wrong parser. Building an actual repository
costs a second and tests the thing that ships.
"""

from __future__ import annotations

import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from factories import make_commit, make_pr

from receipts.config import Config
from receipts.evidence import Scope
from receipts.model import (
    Branch,
    Dataset,
    Person,
    Project,
    RepoMeta,
)

BASE = datetime(2026, 1, 5, 10, 0, tzinfo=timezone.utc)


def _run(cwd: Path, *args: str, env: dict[str, str] | None = None) -> None:
    result = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, check=False, env=env
    )
    if result.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {result.stderr}")


def _commit(
    repo: Path,
    message: str,
    files: dict[str, str],
    *,
    author: str,
    email: str,
    when: datetime,
    deletes: tuple[str, ...] = (),
) -> str:
    import os

    for path, content in files.items():
        target = repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    for path in deletes:
        (repo / path).unlink(missing_ok=True)

    env = dict(os.environ)
    stamp = when.strftime("%Y-%m-%dT%H:%M:%S%z") or when.isoformat()
    env.update(
        {
            "GIT_AUTHOR_NAME": author,
            "GIT_AUTHOR_EMAIL": email,
            "GIT_COMMITTER_NAME": author,
            "GIT_COMMITTER_EMAIL": email,
            "GIT_AUTHOR_DATE": stamp,
            "GIT_COMMITTER_DATE": stamp,
        }
    )
    _run(repo, "add", "-A", env=env)
    _run(repo, "commit", "-m", message, "--no-verify", env=env)
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


@pytest.fixture(scope="session")
def sample_repo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A real git repository exercising every parsing edge case that matters.

    Deliberately includes: two email addresses for one person, a bot author, an
    AI commit trailer, a lock file that must be excluded, a test file, a rename, a
    revert with a recorded hash, conventional-commit prefixes, and a merge commit.
    """
    repo = tmp_path_factory.mktemp("sample_repo")
    _run(repo, "init", "--initial-branch=main")
    _run(repo, "config", "commit.gpgsign", "false")

    _commit(
        repo,
        "feat: initial service skeleton",
        {
            "src/main/java/app/Service.java": "\n".join(f"// line {i}" for i in range(40)),
            "README.md": "# App\n",
            "package-lock.json": "\n".join(f'  "dep{i}": "1.0.0",' for i in range(5000)),
        },
        author="Alice Smith",
        email="alice@corp.example",
        when=BASE,
    )

    _commit(
        repo,
        "feat(billing): add invoice calculation\n\n"
        "Implements the monthly invoice rollup.\n\n"
        "Co-Authored-By: Claude <noreply@anthropic.com>\n",
        {
            "src/main/java/app/Billing.java": "\n".join(f"int v{i} = {i};" for i in range(120)),
        },
        author="Alice Smith",
        email="alice@users.noreply.github.com",
        when=BASE + timedelta(days=1),
    )

    _commit(
        repo,
        "test: cover invoice rollup",
        {
            "src/test/java/app/BillingTest.java": "\n".join(
                f"assertEquals({i}, actual);" for i in range(60)
            ),
        },
        author="Bob Jones",
        email="bob@corp.example",
        when=BASE + timedelta(days=2),
    )

    # Rework: rewrite most of Billing.java three days later.
    _commit(
        repo,
        "refactor(billing): simplify invoice calculation",
        {
            "src/main/java/app/Billing.java": "\n".join(f"int r{i} = {i};" for i in range(30)),
        },
        author="Bob Jones",
        email="bob@corp.example",
        when=BASE + timedelta(days=4),
    )

    # Rename, to exercise git's `{old => new}` numstat notation.
    _run(repo, "mv", "src/main/java/app/Service.java", "src/main/java/app/CoreService.java")
    _commit(
        repo,
        "chore: rename Service to CoreService",
        {},
        author="Bob Jones",
        email="bob@corp.example",
        when=BASE + timedelta(days=5),
    )

    bad_sha = _commit(
        repo,
        "feat: risky cache layer",
        {"src/main/java/app/Cache.java": "\n".join(f"cache[{i}]=null;" for i in range(50))},
        author="Carol Danvers",
        email="carol@corp.example",
        when=BASE + timedelta(days=6),
    )

    _commit(
        repo,
        f'Revert "feat: risky cache layer"\n\nThis reverts commit {bad_sha}.\n',
        {},
        author="Carol Danvers",
        email="carol@corp.example",
        when=BASE + timedelta(days=6, hours=5),
        deletes=("src/main/java/app/Cache.java",),
    )

    _commit(
        repo,
        "chore(deps): bump dependency versions",
        {"package-lock.json": "\n".join(f'  "dep{i}": "2.0.0",' for i in range(5000))},
        author="dependabot[bot]",
        email="49699333+dependabot[bot]@users.noreply.github.com",
        when=BASE + timedelta(days=7),
    )

    # A real merge commit, on a side branch.
    _run(repo, "checkout", "-b", "feature/x")
    _commit(
        repo,
        "feat: side feature",
        {"src/main/java/app/Side.java": "\n".join(f"int s{i};" for i in range(20))},
        author="Alice Smith",
        email="alice@corp.example",
        when=BASE + timedelta(days=8),
    )
    _run(repo, "checkout", "main")
    import os

    env = dict(os.environ)
    stamp = (BASE + timedelta(days=9)).strftime("%Y-%m-%dT%H:%M:%S%z")
    env.update(
        {
            "GIT_AUTHOR_NAME": "Alice Smith",
            "GIT_AUTHOR_EMAIL": "alice@corp.example",
            "GIT_COMMITTER_NAME": "Alice Smith",
            "GIT_COMMITTER_EMAIL": "alice@corp.example",
            "GIT_AUTHOR_DATE": stamp,
            "GIT_COMMITTER_DATE": stamp,
        }
    )
    _run(repo, "merge", "--no-ff", "-m", "Merge pull request #42 from feature/x", "feature/x", env=env)
    return repo


@pytest.fixture
def config() -> Config:
    return Config()


@pytest.fixture
def dataset() -> Dataset:
    """A small, deliberately checkable dataset.

    Chosen so key metrics have obvious expected values: four commits, one of them
    AI-traced, one person with two addresses, one unreviewed self-merged pull
    request.
    """
    commits = (
        make_commit("aaa1", added=100, test_added=20, day=1),
        make_commit("aaa2", added=200, ai=("claude_code",), day=2, subject="feat: ai change"),
        make_commit("aaa3", author="bob", name="Bob Jones", added=100, removed=150, day=6,
                    subject="fix: correct rollup"),
        make_commit("aaa4", author="bob", name="Bob Jones", added=50, day=8, hour=22,
                    subject="chore: tidy"),
    )
    prs = (
        make_pr(1, opened_day=1, merged_after_hours=10.0, commit_shas=("aaa1",)),
        make_pr(2, opened_day=2, merged_after_hours=0.2, reviewer=None, merged_by="alice",
                additions=900, deletions=100, commit_shas=("aaa2",)),
        make_pr(3, opened_day=5, merged_after_hours=None, reviewer=None, merged_by=None),
    )
    people = (
        Person(key="alice", display_name="Alice Smith",
               emails=("alice@corp.example", "alice@users.noreply.github.com"),
               names=("Alice Smith",), github_login="alice"),
        Person(key="bob", display_name="Bob Jones", emails=("bob@corp.example",),
               names=("Bob Jones",), github_login="bob"),
        Person(key="bot", display_name="dependabot[bot]", emails=("bot@github.com",),
               names=("dependabot[bot]",), is_bot=True),
    )
    return Dataset(
        commits=commits,
        pull_requests=prs,
        branches=(
            Branch(repo="org/app", name="main",
                   last_commit_at=datetime(2026, 3, 8, tzinfo=timezone.utc), is_default=True),
            Branch(repo="org/app", name="old/experiment",
                   last_commit_at=datetime(2024, 1, 1, tzinfo=timezone.utc)),
        ),
        repos=(
            RepoMeta(name="org/app", url="https://github.com/org/app", default_branch="main"),
        ),
        people=people,
        projects=(Project(name="Platform", repos=("org/app",)),),
        # Pinned so staleness-based metrics are reproducible in tests.
        collected_at=datetime(2026, 3, 10, tzinfo=timezone.utc),
    )


@pytest.fixture
def org_scope(dataset: Dataset) -> Scope:
    return Scope(level="org", key="org:all", label="All repositories", repos=("org/app",))
