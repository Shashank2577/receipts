"""
Builders for hand-checkable records.

Kept separate from `conftest.py` so tests can import them directly, and so the
numbers in a test read as arithmetic a reviewer can verify by eye rather than as
opaque fixture state.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from receipts.model import Commit, FileChange, PullRequest, Review


def make_commit(
    sha: str,
    *,
    repo: str = "org/app",
    author: str = "alice",
    name: str = "Alice Smith",
    day: int = 1,
    hour: int = 10,
    added: int = 100,
    removed: int = 0,
    test_added: int = 0,
    ai: tuple[str, ...] = (),
    subject: str = "feat: change",
    path: str = "src/app/Main.java",
    landing: bool = True,
    revert_of: str | None = None,
    parents: int = 1,
) -> Commit:
    when = datetime(2026, 3, day, hour, 0, tzinfo=timezone.utc)
    files = [FileChange(path=path, added=added, removed=removed, kind="source")]
    if test_added:
        files.append(
            FileChange(path="src/test/AppTest.java", added=test_added, removed=0, kind="test")
        )
    archetype = "feature" if subject.startswith("feat") else (
        "fix" if subject.startswith(("fix", "Revert")) else "chore"
    )
    return Commit(
        repo=repo,
        sha=sha,
        author_key=author,
        author_name=name,
        author_email=f"{author}@corp.example",
        authored_at=when,
        local_hour=hour,
        local_weekday=when.weekday(),
        subject=subject,
        files=tuple(files),
        ai_tools=ai,
        archetype=archetype,
        is_revert=revert_of is not None,
        reverts_sha=revert_of,
        on_default_branch=True,
        parent_count=parents,
        is_landing=landing,
    )


def make_pr(
    number: int,
    *,
    repo: str = "org/app",
    author: str = "alice",
    opened_day: int = 1,
    merged_after_hours: float | None = 24.0,
    additions: int = 100,
    deletions: int = 10,
    reviewer: str | None = "bob",
    review_after_hours: float = 4.0,
    merged_by: str | None = "bob",
    commit_shas: tuple[str, ...] = (),
) -> PullRequest:
    created = datetime(2026, 3, opened_day, 9, 0, tzinfo=timezone.utc)
    merged = (
        created + timedelta(hours=merged_after_hours) if merged_after_hours is not None else None
    )
    reviews: tuple[Review, ...] = ()
    if reviewer:
        reviews = (
            Review(
                repo=repo,
                pr_number=number,
                reviewer=reviewer,
                submitted_at=created + timedelta(hours=review_after_hours),
                state="APPROVED",
            ),
        )
    return PullRequest(
        repo=repo,
        number=number,
        title=f"Change {number}",
        author=author,
        created_at=created,
        additions=additions,
        deletions=deletions,
        base_ref="main",
        url=f"https://github.com/{repo}/pull/{number}",
        merged_at=merged,
        merged_by=merged_by,
        updated_at=merged or created,
        reviews=reviews,
        commit_shas=commit_shas,
    )
