"""Collection layer: read-only acquisition of git and GitHub facts."""

from __future__ import annotations

from .clone import GitError, MirrorResult, mirror, run_git
from .github import GitHubClient, GitHubError, RepoCollection, resolve_token
from .gitlog import GitLogResult, observe_authors, parse_history
from .structure import analyse_repo, find_ai_artifacts

__all__ = [
    "GitError",
    "GitHubClient",
    "GitHubError",
    "GitLogResult",
    "MirrorResult",
    "RepoCollection",
    "analyse_repo",
    "find_ai_artifacts",
    "mirror",
    "observe_authors",
    "parse_history",
    "resolve_token",
    "run_git",
]
