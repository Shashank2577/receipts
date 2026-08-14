"""
GitHub collection: pull requests, reviews, branches and pipeline runs.

Everything here works on a **Team plan**. Nothing in this module needs
Enterprise, GitHub Insights, or a Copilot metrics licence — that is a deliberate
constraint, because the whole point is to answer leadership's questions with the
access the organisation already has.

Pull requests are fetched through GraphQL in batches rather than REST
per-request, because REST would need one call per pull request plus one per
review, and that is what turns a 300-repository run into a rate-limit problem.
Pipeline runs come from REST because GraphQL does not expose Actions runs.

Two honesty features matter here:

  * Pagination is bounded by `max_pr_pages`, and when the bound is hit the repo
    records `pr_truncated=True`. Every pull-request metric then reports how many
    it actually read, so a partial collection can never be mistaken for a
    complete one.
  * A repository with Actions disabled returns nothing rather than zero, so the
    dashboard can say "not measured" instead of implying a perfect build record.
"""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import requests

from ..model import Branch, PullRequest, Review, WorkflowRun

_GRAPHQL_URL = "https://api.github.com/graphql"
_REST_ROOT = "https://api.github.com"

_REPO_QUERY = """
query($owner:String!, $name:String!, $prCursor:String, $prPageSize:Int!) {
  repository(owner:$owner, name:$name) {
    nameWithOwner
    url
    description
    createdAt
    pushedAt
    isArchived
    primaryLanguage { name }
    defaultBranchRef { name }
    pullRequests(first:$prPageSize, after:$prCursor,
                 orderBy:{field:CREATED_AT, direction:DESC},
                 states:[OPEN, CLOSED, MERGED]) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes {
        number
        title
        url
        createdAt
        mergedAt
        closedAt
        updatedAt
        additions
        deletions
        baseRefName
        author { login }
        mergedBy { login }
        reviews(first:20) {
          nodes { state submittedAt author { login } }
        }
        commits(first:100) {
          nodes { commit { oid } }
        }
      }
    }
  }
}
"""

_BRANCH_QUERY = """
query($owner:String!, $name:String!, $cursor:String) {
  repository(owner:$owner, name:$name) {
    refs(refPrefix:"refs/heads/", first:100, after:$cursor,
         orderBy:{field:TAG_COMMIT_DATE, direction:DESC}) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes {
        name
        target { ... on Commit { committedDate } }
      }
    }
  }
}
"""


class GitHubError(RuntimeError):
    pass


def resolve_token(explicit: str | None = None) -> str:
    """Find a usable token, preferring an explicit one, then the `gh` CLI.

    Reusing `gh`'s credential keeps the tool runnable without asking anyone to
    mint and paste a personal access token, which is the step that usually stops
    a POC from being tried.
    """
    if explicit:
        return explicit
    import os

    for name in ("GITHUB_TOKEN", "GH_TOKEN"):
        value = os.environ.get(name)
        if value:
            return value
    try:
        result = subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, timeout=30, check=False
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):  # pragma: no cover
        pass
    raise GitHubError(
        "no GitHub token available. Set GITHUB_TOKEN, pass --token, or run `gh auth login`."
    )


@dataclass(slots=True)
class RepoCollection:
    """Everything the API can tell us about one repository."""

    name: str
    url: str
    default_branch: str
    description: str | None = None
    created_at: datetime | None = None
    pushed_at: datetime | None = None
    primary_language: str | None = None
    archived: bool = False
    pull_requests: list[PullRequest] = field(default_factory=list)
    branches: list[Branch] = field(default_factory=list)
    workflow_runs: list[WorkflowRun] = field(default_factory=list)
    pr_total_count: int = 0
    pr_pages_read: int = 0
    pr_truncated: bool = False
    notes: list[str] = field(default_factory=list)


class GitHubClient:
    """A small, retrying GitHub client scoped to exactly what this tool needs."""

    def __init__(self, token: str, *, max_pr_pages: int = 8, max_run_pages: int = 2,
                 timeout: int = 60) -> None:
        self._session = requests.Session()
        self._session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "User-Agent": "receipts/1.0",
            }
        )
        self._max_pr_pages = max_pr_pages
        self._max_run_pages = max_run_pages
        self._timeout = timeout
        self.graphql_calls = 0
        self.rest_calls = 0

    # ----------------------------------------------------------------- plumbing
    def _graphql(self, query: str, variables: dict[str, Any], attempt: int = 0) -> dict[str, Any]:
        self.graphql_calls += 1
        response = self._session.post(
            _GRAPHQL_URL, json={"query": query, "variables": variables}, timeout=self._timeout
        )
        if response.status_code in (403, 429, 502, 503) and attempt < 4:
            self._backoff(response, attempt)
            return self._graphql(query, variables, attempt + 1)
        if response.status_code != 200:
            raise GitHubError(f"GraphQL HTTP {response.status_code}: {response.text[:300]}")
        payload = response.json()
        if payload.get("errors"):
            messages = "; ".join(e.get("message", "?") for e in payload["errors"])
            # A node-limit error is recoverable by asking for a smaller page.
            if "exceeds max node limit" in messages.lower() and attempt < 2:
                variables = dict(variables)
                variables["prPageSize"] = max(5, int(variables.get("prPageSize", 25)) // 2)
                return self._graphql(query, variables, attempt + 1)
            raise GitHubError(f"GraphQL error: {messages[:400]}")
        return payload.get("data") or {}

    def _rest(self, path: str, params: dict[str, Any] | None = None,
              attempt: int = 0) -> dict[str, Any] | None:
        self.rest_calls += 1
        response = self._session.get(f"{_REST_ROOT}{path}", params=params, timeout=self._timeout)
        if response.status_code == 404:
            return None
        if response.status_code in (403, 429, 502, 503) and attempt < 3:
            self._backoff(response, attempt)
            return self._rest(path, params, attempt + 1)
        if response.status_code != 200:
            raise GitHubError(f"REST HTTP {response.status_code} for {path}: {response.text[:200]}")
        return response.json()

    @staticmethod
    def _backoff(response: requests.Response, attempt: int) -> None:
        retry_after = response.headers.get("Retry-After")
        if retry_after and retry_after.isdigit():
            time.sleep(min(int(retry_after), 60))
            return
        reset = response.headers.get("X-RateLimit-Reset")
        remaining = response.headers.get("X-RateLimit-Remaining")
        if remaining == "0" and reset and reset.isdigit():
            wait = max(0, int(reset) - int(time.time())) + 1
            time.sleep(min(wait, 90))
            return
        time.sleep(min(2 ** attempt, 30))

    # ------------------------------------------------------------------ queries
    def list_org_repos(self, org: str, include_archived: bool = False) -> list[str]:
        """Every repository in an org the token can see."""
        names: list[str] = []
        page = 1
        while page <= 20:
            payload = self._rest(
                f"/orgs/{org}/repos",
                {"per_page": 100, "page": page, "type": "all", "sort": "pushed"},
            )
            if not payload:
                break
            for repo in payload:
                if repo.get("archived") and not include_archived:
                    continue
                names.append(repo["full_name"])
            if len(payload) < 100:
                break
            page += 1
        return names

    def collect_repo(self, full_name: str) -> RepoCollection:
        owner, name = full_name.split("/", 1)
        cursor: str | None = None
        collection: RepoCollection | None = None
        page_size = 25

        for page in range(self._max_pr_pages):
            data = self._graphql(
                _REPO_QUERY,
                {"owner": owner, "name": name, "prCursor": cursor, "prPageSize": page_size},
            )
            repo = data.get("repository")
            if repo is None:
                raise GitHubError(
                    f"repository {full_name} not visible to this token "
                    "(check it exists and the token has `repo` scope)"
                )
            if collection is None:
                collection = RepoCollection(
                    name=repo["nameWithOwner"],
                    url=repo["url"],
                    default_branch=(repo.get("defaultBranchRef") or {}).get("name") or "HEAD",
                    description=repo.get("description"),
                    created_at=_parse_dt(repo.get("createdAt")),
                    pushed_at=_parse_dt(repo.get("pushedAt")),
                    primary_language=(repo.get("primaryLanguage") or {}).get("name"),
                    archived=bool(repo.get("isArchived")),
                )
                collection.pr_total_count = repo["pullRequests"]["totalCount"]

            block = repo["pullRequests"]
            for node in block["nodes"]:
                pr = _build_pr(full_name, node)
                if pr is not None:
                    collection.pull_requests.append(pr)
            collection.pr_pages_read = page + 1

            if not block["pageInfo"]["hasNextPage"]:
                break
            cursor = block["pageInfo"]["endCursor"]
        else:
            if collection is not None:
                collection.pr_truncated = True
                collection.notes.append(
                    f"pull request collection stopped at the {self._max_pr_pages}-page limit: read "
                    f"{len(collection.pull_requests)} of {collection.pr_total_count} pull requests, "
                    "newest first. Pull-request metrics describe that window only."
                )

        assert collection is not None
        collection.branches = self._collect_branches(owner, name, full_name,
                                                     collection.default_branch)
        collection.workflow_runs = self._collect_runs(full_name, collection.notes)
        return collection

    def _collect_branches(self, owner: str, name: str, full_name: str,
                          default_branch: str) -> list[Branch]:
        branches: list[Branch] = []
        cursor: str | None = None
        for _ in range(10):
            data = self._graphql(_BRANCH_QUERY, {"owner": owner, "name": name, "cursor": cursor})
            block = ((data.get("repository") or {}).get("refs")) or {}
            for node in block.get("nodes", []):
                target = node.get("target") or {}
                branches.append(
                    Branch(
                        repo=full_name,
                        name=node["name"],
                        last_commit_at=_parse_dt(target.get("committedDate")),
                        is_default=node["name"] == default_branch,
                    )
                )
            info = block.get("pageInfo") or {}
            if not info.get("hasNextPage"):
                break
            cursor = info.get("endCursor")
        return branches

    def _collect_runs(self, full_name: str, notes: list[str]) -> list[WorkflowRun]:
        runs: list[WorkflowRun] = []
        for page in range(1, self._max_run_pages + 1):
            try:
                payload = self._rest(
                    f"/repos/{full_name}/actions/runs", {"per_page": 100, "page": page}
                )
            except GitHubError as exc:
                notes.append(f"pipeline runs unavailable: {exc}")
                return runs
            if not payload:
                return runs
            entries = payload.get("workflow_runs") or []
            if not entries and page == 1:
                notes.append(
                    "no GitHub Actions runs found — either Actions is not used here or another CI "
                    "system is. Pipeline metrics are omitted rather than reported as zero."
                )
            for entry in entries:
                created = _parse_dt(entry.get("created_at"))
                updated = _parse_dt(entry.get("updated_at"))
                if created is None:
                    continue
                duration = (updated - created).total_seconds() if updated else None
                runs.append(
                    WorkflowRun(
                        repo=full_name,
                        run_id=entry["id"],
                        name=entry.get("name") or "workflow",
                        conclusion=entry.get("conclusion") or "in_progress",
                        created_at=created,
                        duration_seconds=duration,
                        url=entry.get("html_url", ""),
                    )
                )
            if len(entries) < 100:
                break
        return runs


def _build_pr(repo: str, node: dict[str, Any]) -> PullRequest | None:
    created = _parse_dt(node.get("createdAt"))
    if created is None:
        return None
    author = ((node.get("author") or {}).get("login")) or "unknown"
    reviews = tuple(
        Review(
            repo=repo,
            pr_number=node["number"],
            reviewer=((r.get("author") or {}).get("login")) or "unknown",
            submitted_at=submitted,
            state=r.get("state", ""),
        )
        for r in ((node.get("reviews") or {}).get("nodes") or [])
        if (submitted := _parse_dt(r.get("submittedAt"))) is not None
    )
    commit_shas = tuple(
        (entry.get("commit") or {}).get("oid", "")
        for entry in ((node.get("commits") or {}).get("nodes") or [])
    )
    return PullRequest(
        repo=repo,
        number=node["number"],
        title=node.get("title") or "",
        author=author,
        created_at=created,
        additions=node.get("additions") or 0,
        deletions=node.get("deletions") or 0,
        base_ref=node.get("baseRefName") or "",
        url=node.get("url") or "",
        merged_at=_parse_dt(node.get("mergedAt")),
        closed_at=_parse_dt(node.get("closedAt")),
        merged_by=((node.get("mergedBy") or {}).get("login")),
        updated_at=_parse_dt(node.get("updatedAt")),
        reviews=reviews,
        commit_shas=tuple(sha for sha in commit_shas if sha),
    )


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
