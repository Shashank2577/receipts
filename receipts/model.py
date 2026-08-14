"""
The normalised record set every metric is computed from.

The single most important design decision in this system lives here: metrics are
never rolled up by averaging other metrics. A median of medians is not a median,
and a leadership number built that way cannot be defended when someone
recomputes it. Instead there is one flat `Dataset` of raw records — commits,
pull requests, reviews, branches, pipeline runs — and every scope is produced by
*filtering* that dataset and re-running the same metric code over the result.

That makes drill-down free and correct by construction:

    org      -> Dataset.for_org()
    project  -> Dataset.filter(repos=project.repos)
    repo     -> Dataset.filter(repos=[name])
    person   -> Dataset.filter(people=[identity_key])
    quarter  -> Dataset.filter(since=..., until=...)

Every one of those returns a `Dataset` with the same interface, so `metrics.
compute_all(dataset, scope)` is the only entry point the rest of the system
needs, and an exported figure for one developer is arithmetically the same
calculation as the org-wide figure.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from typing import Literal

FileKind = Literal["source", "test", "config", "docs", "generated", "vendored", "data", "other"]

#: File kinds that count towards "code somebody wrote".
COUNTED_KINDS: frozenset[str] = frozenset({"source", "test", "config", "docs"})


@dataclass(frozen=True, slots=True)
class FileChange:
    path: str
    added: int
    removed: int
    kind: FileKind
    exclude_reason: str | None = None

    @property
    def counted(self) -> bool:
        return self.exclude_reason is None and self.kind in COUNTED_KINDS

    @property
    def churn(self) -> int:
        return self.added + self.removed


@dataclass(frozen=True, slots=True)
class Commit:
    """One saved checkpoint of work, with its file-level detail retained.

    File detail is kept rather than pre-aggregated because hotspots, test
    coupling and rework all need it, and because a citation has to be able to
    name the actual file a number came from.
    """

    repo: str
    sha: str
    author_key: str
    author_name: str
    author_email: str
    authored_at: datetime
    local_hour: int
    local_weekday: int
    subject: str
    files: tuple[FileChange, ...]
    ai_tools: tuple[str, ...] = ()
    archetype: str | None = None
    is_revert: bool = False
    reverts_sha: str | None = None
    on_default_branch: bool = False
    parent_count: int = 1
    #: True when this commit is a first-parent step on the default branch, i.e.
    #: one distinct arrival of work. This is the unit release cadence counts.
    is_landing: bool = False

    @property
    def is_merge(self) -> bool:
        return self.parent_count > 1

    @property
    def ai_traced(self) -> bool:
        return bool(self.ai_tools)

    @property
    def counted_files(self) -> tuple[FileChange, ...]:
        return tuple(f for f in self.files if f.counted)

    @property
    def added(self) -> int:
        return sum(f.added for f in self.files if f.counted)

    @property
    def removed(self) -> int:
        return sum(f.removed for f in self.files if f.counted)

    @property
    def churn(self) -> int:
        return self.added + self.removed

    @property
    def test_added(self) -> int:
        return sum(f.added for f in self.files if f.counted and f.kind == "test")

    @property
    def source_added(self) -> int:
        return sum(f.added for f in self.files if f.counted and f.kind == "source")

    @property
    def month(self) -> str:
        return self.authored_at.strftime("%Y-%m")

    @property
    def day(self) -> str:
        return self.authored_at.strftime("%Y-%m-%d")

    def url(self, repo_url: str | None) -> str | None:
        return f"{repo_url}/commit/{self.sha}" if repo_url else None


@dataclass(frozen=True, slots=True)
class Review:
    repo: str
    pr_number: int
    reviewer: str
    submitted_at: datetime
    state: str


@dataclass(frozen=True, slots=True)
class PullRequest:
    repo: str
    number: int
    title: str
    author: str
    created_at: datetime
    additions: int
    deletions: int
    base_ref: str
    url: str
    merged_at: datetime | None = None
    closed_at: datetime | None = None
    merged_by: str | None = None
    updated_at: datetime | None = None
    reviews: tuple[Review, ...] = ()
    commit_shas: tuple[str, ...] = ()

    @property
    def size(self) -> int:
        return self.additions + self.deletions

    @property
    def is_merged(self) -> bool:
        return self.merged_at is not None

    @property
    def is_open(self) -> bool:
        return self.merged_at is None and self.closed_at is None

    @property
    def first_review_at(self) -> datetime | None:
        if not self.reviews:
            return None
        return min(r.submitted_at for r in self.reviews)

    @property
    def has_review(self) -> bool:
        """A review by somebody other than the author counts as a review.

        A self-review is a real GitHub record but it is not the control the
        organisation thinks review coverage measures, so it is excluded here.
        """
        return any(r.reviewer and r.reviewer != self.author for r in self.reviews)

    @property
    def self_merged(self) -> bool:
        return bool(self.merged_by) and self.merged_by == self.author

    def hours_to_merge(self) -> float | None:
        if self.merged_at is None:
            return None
        return (self.merged_at - self.created_at).total_seconds() / 3600.0

    def hours_to_first_review(self) -> float | None:
        first = self.first_review_at
        if first is None:
            return None
        return max(0.0, (first - self.created_at).total_seconds() / 3600.0)


@dataclass(frozen=True, slots=True)
class Branch:
    repo: str
    name: str
    last_commit_at: datetime | None
    is_default: bool = False

    def age_days(self, now: datetime) -> int | None:
        if self.last_commit_at is None:
            return None
        return (now - self.last_commit_at).days


@dataclass(frozen=True, slots=True)
class WorkflowRun:
    repo: str
    run_id: int
    name: str
    conclusion: str
    created_at: datetime
    duration_seconds: float | None
    url: str

    @property
    def failed(self) -> bool:
        return self.conclusion in ("failure", "timed_out")

    @property
    def completed(self) -> bool:
        return self.conclusion in ("success", "failure", "timed_out")


@dataclass(frozen=True, slots=True)
class StructureStats:
    """Static-analysis totals for one repository's current checkout.

    Computed once against the default branch rather than per commit, because
    re-parsing every historical revision of every file is exactly the kind of
    cost this system is designed to avoid.
    """

    files_scanned: int = 0
    lines_scanned: int = 0
    comment_lines: int = 0
    functions: int = 0
    long_functions: int = 0
    nesting_depths: tuple[int, ...] = ()
    duplicated_lines: int = 0
    duplicate_blocks: tuple[tuple[str, str, int], ...] = ()
    long_function_examples: tuple[tuple[str, str, int], ...] = ()
    long_function_threshold: int = 60
    duplicate_window: int = 6


@dataclass(frozen=True, slots=True)
class RepoMeta:
    name: str
    url: str
    default_branch: str
    description: str | None = None
    created_at: datetime | None = None
    pushed_at: datetime | None = None
    primary_language: str | None = None
    ai_config_files: tuple[str, ...] = ()
    structure: StructureStats = field(default_factory=StructureStats)
    collection_notes: tuple[str, ...] = ()
    pr_pages_read: int = 0
    pr_truncated: bool = False


@dataclass(frozen=True, slots=True)
class Person:
    """A resolved human identity, after merging their several git addresses."""

    key: str
    display_name: str
    emails: tuple[str, ...]
    names: tuple[str, ...]
    is_bot: bool = False
    github_login: str | None = None


@dataclass(frozen=True, slots=True)
class Project:
    name: str
    repos: tuple[str, ...]
    description: str | None = None
    owner: str | None = None


@dataclass(frozen=True, slots=True)
class ExcludedFiles:
    """Why line counts are smaller than a raw `git log` would report.

    Carried on the dataset so the dashboard can show the exclusion list as
    evidence rather than asking the reader to trust that it happened.
    """

    by_reason: dict[str, int] = field(default_factory=dict)
    lines_by_reason: dict[str, int] = field(default_factory=dict)
    top_paths: tuple[tuple[str, int], ...] = ()

    @property
    def total_lines(self) -> int:
        return sum(self.lines_by_reason.values())


@dataclass(frozen=True, slots=True)
class Dataset:
    """Everything collected, plus the filters that produce a narrower view."""

    commits: tuple[Commit, ...] = ()
    pull_requests: tuple[PullRequest, ...] = ()
    branches: tuple[Branch, ...] = ()
    workflow_runs: tuple[WorkflowRun, ...] = ()
    repos: tuple[RepoMeta, ...] = ()
    people: tuple[Person, ...] = ()
    projects: tuple[Project, ...] = ()
    excluded: ExcludedFiles = field(default_factory=ExcludedFiles)
    #: Imported from a tool's own telemetry via --native-analytics. Optional, and
    #: the only place in this system where AI usage is measured rather than inferred.
    native: object | None = None
    collected_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # ------------------------------------------------------------------ views
    def filter(
        self,
        *,
        repos: Sequence[str] | None = None,
        people: Sequence[str] | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        include_bots: bool = False,
    ) -> Dataset:
        """Narrow the dataset. This is the only mechanism drill-down uses."""
        repo_set = set(repos) if repos is not None else None
        people_set = set(people) if people is not None else None
        bot_keys = {p.key for p in self.people if p.is_bot} if not include_bots else set()

        def keep_commit(c: Commit) -> bool:
            if repo_set is not None and c.repo not in repo_set:
                return False
            if people_set is not None and c.author_key not in people_set:
                return False
            if c.author_key in bot_keys:
                return False
            if since is not None and c.authored_at < since:
                return False
            if until is not None and c.authored_at > until:
                return False
            return True

        author_logins = None
        if people_set is not None:
            author_logins = {
                p.github_login
                for p in self.people
                if p.key in people_set and p.github_login
            }

        def keep_pr(pr: PullRequest) -> bool:
            if repo_set is not None and pr.repo not in repo_set:
                return False
            if author_logins is not None and pr.author not in author_logins:
                return False
            if since is not None and pr.created_at < since:
                return False
            if until is not None and pr.created_at > until:
                return False
            return True

        def keep_run(run: WorkflowRun) -> bool:
            if repo_set is not None and run.repo not in repo_set:
                return False
            if since is not None and run.created_at < since:
                return False
            if until is not None and run.created_at > until:
                return False
            return True

        commits = tuple(c for c in self.commits if keep_commit(c))
        return replace(
            self,
            commits=commits,
            pull_requests=tuple(p for p in self.pull_requests if keep_pr(p)),
            branches=tuple(b for b in self.branches if repo_set is None or b.repo in repo_set),
            workflow_runs=tuple(r for r in self.workflow_runs if keep_run(r)),
            repos=tuple(r for r in self.repos if repo_set is None or r.name in repo_set),
            # Recomputed rather than inherited: a repository-level citation that
            # quoted org-wide exclusion totals would overstate what was left out
            # of that repository's own line counts.
            excluded=summarise_exclusions(commits),
        )

    def for_repo(self, name: str) -> Dataset:
        return self.filter(repos=[name])

    def for_project(self, project: Project) -> Dataset:
        return self.filter(repos=project.repos)

    def for_person(self, key: str) -> Dataset:
        return self.filter(people=[key])

    # ------------------------------------------------------------- convenience
    @property
    def non_merge_commits(self) -> tuple[Commit, ...]:
        return tuple(c for c in self.commits if not c.is_merge)

    @property
    def merged_prs(self) -> tuple[PullRequest, ...]:
        return tuple(p for p in self.pull_requests if p.is_merged)

    @property
    def open_prs(self) -> tuple[PullRequest, ...]:
        return tuple(p for p in self.pull_requests if p.is_open)

    @property
    def reviews(self) -> tuple[Review, ...]:
        return tuple(r for pr in self.pull_requests for r in pr.reviews)

    def repo_meta(self, name: str) -> RepoMeta | None:
        for repo in self.repos:
            if repo.name == name:
                return repo
        return None

    def repo_url(self, name: str) -> str | None:
        meta = self.repo_meta(name)
        return meta.url if meta else None

    def person(self, key: str) -> Person | None:
        for candidate in self.people:
            if candidate.key == key:
                return candidate
        return None

    def person_name(self, key: str) -> str:
        person = self.person(key)
        return person.display_name if person else key

    def active_people(self) -> tuple[Person, ...]:
        """People with at least one commit in this (possibly filtered) view."""
        keys = {c.author_key for c in self.non_merge_commits}
        return tuple(p for p in self.people if p.key in keys and not p.is_bot)

    def date_range(self) -> tuple[datetime | None, datetime | None]:
        commits = self.non_merge_commits
        if not commits:
            return (None, None)
        stamps = [c.authored_at for c in commits]
        return (min(stamps), max(stamps))

    def span_weeks(self, minimum: float = 1.0) -> float:
        """Length of the observed window in weeks, floored so it never divides by zero."""
        first, last = self.date_range()
        if first is None or last is None:
            return minimum
        days = max((last - first).total_seconds() / 86400.0, 1.0)
        return max(days / 7.0, minimum)

    def months(self) -> list[str]:
        return sorted({c.month for c in self.non_merge_commits})

    def is_empty(self) -> bool:
        return not self.commits and not self.pull_requests


def summarise_exclusions(commits: Iterable[Commit]) -> ExcludedFiles:
    """Derive the exclusion report from a set of commits.

    Used whenever a dataset is narrowed, so every scope's "what was left out"
    statement describes that scope and nothing wider.
    """
    by_reason: dict[str, int] = {}
    lines_by_reason: dict[str, int] = {}
    by_path: dict[str, int] = {}
    for commit in commits:
        for change in commit.files:
            reason = change.exclude_reason
            if reason is None:
                continue
            by_reason[reason] = by_reason.get(reason, 0) + 1
            lines_by_reason[reason] = lines_by_reason.get(reason, 0) + change.churn
            by_path[change.path] = by_path.get(change.path, 0) + change.churn
    return ExcludedFiles(
        by_reason=by_reason,
        lines_by_reason=lines_by_reason,
        top_paths=tuple(sorted(by_path.items(), key=lambda kv: kv[1], reverse=True)[:20]),
    )


def month_bounds(month: str) -> tuple[datetime, datetime]:
    """Inclusive start and exclusive end of a ``YYYY-MM`` month, in UTC."""
    year, mon = (int(part) for part in month.split("-"))
    start = datetime(year, mon, 1, tzinfo=timezone.utc)
    end = datetime(year + (mon == 12), (mon % 12) + 1, 1, tzinfo=timezone.utc)
    return start, end


def quarter_of(moment: datetime) -> str:
    return f"{moment.year}-Q{(moment.month - 1) // 3 + 1}"


def iter_months(first: datetime, last: datetime) -> Iterable[str]:
    """Every month between two dates, including empty ones.

    Charts need the gaps: a month with no activity is information, and a chart
    that silently omits it misleads by compressing the timeline.
    """
    cursor = datetime(first.year, first.month, 1, tzinfo=timezone.utc)
    end = datetime(last.year, last.month, 1, tzinfo=timezone.utc)
    while cursor <= end:
        yield cursor.strftime("%Y-%m")
        cursor = (cursor + timedelta(days=32)).replace(day=1)
