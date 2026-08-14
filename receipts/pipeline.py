"""
Collection pipeline: from a list of repository names to one `Dataset`.

The ordering here is deliberate. Identities are resolved across *all*
repositories before any history is turned into records, because a person who
commits as `a@corp.com` in one repository and `a@users.noreply.github.com` in
another must be one person at org level. Resolving per repository and merging
afterwards produces inflated contributor counts and flattering bus factors —
errors that point in the direction of hiding risk, which is the worst direction
for a report like this.

Everything that can fail per repository is caught per repository. One
inaccessible repo out of three hundred degrades that repo to a recorded failure
with a stated reason; it does not lose the run.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .collect import clone, github, gitlog, structure
from .config import Config
from .identity import IdentityResolver, resolution_summary
from .model import (
    Branch,
    Commit,
    Dataset,
    ExcludedFiles,
    Person,
    Project,
    PullRequest,
    RepoMeta,
    WorkflowRun,
)
from .pathrules import PathClassifier


@dataclass(slots=True)
class RepoOutcome:
    """What happened for one repository, successful or not."""

    repo: str
    ok: bool
    seconds: float
    commits: int = 0
    pull_requests: int = 0
    error: str | None = None
    notes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class CollectionReport:
    """The run's own audit trail, exported alongside the metrics.

    A reader who distrusts a number should be able to see how the data was
    obtained: which repositories succeeded, which failed and why, how much
    history was read, and how many API calls it took.
    """

    started_at: datetime
    finished_at: datetime | None = None
    outcomes: list[RepoOutcome] = field(default_factory=list)
    graphql_calls: int = 0
    rest_calls: int = 0
    identity_summary: dict[str, object] = field(default_factory=dict)
    config_provenance: dict[str, object] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def repos_ok(self) -> int:
        return sum(1 for o in self.outcomes if o.ok)

    @property
    def repos_failed(self) -> int:
        return sum(1 for o in self.outcomes if not o.ok)

    @property
    def duration_seconds(self) -> float:
        end = self.finished_at or datetime.now(timezone.utc)
        return round((end - self.started_at).total_seconds(), 1)

    def to_dict(self) -> dict[str, object]:
        return {
            "started_at": self.started_at.isoformat(),
            "finished_at": (self.finished_at or datetime.now(timezone.utc)).isoformat(),
            "duration_seconds": self.duration_seconds,
            "repos_collected": self.repos_ok,
            "repos_failed": self.repos_failed,
            "graphql_calls": self.graphql_calls,
            "rest_calls": self.rest_calls,
            "llm_calls": 0,
            "llm_cost_usd": 0.0,
            "identity_resolution": self.identity_summary,
            "configuration": self.config_provenance,
            "warnings": list(self.warnings),
            "repos": [
                {
                    "repo": o.repo,
                    "ok": o.ok,
                    "seconds": o.seconds,
                    "commits": o.commits,
                    "pull_requests": o.pull_requests,
                    "error": o.error,
                    "notes": list(o.notes),
                }
                for o in self.outcomes
            ],
        }


def collect(
    repo_names: list[str],
    config: Config,
    *,
    cache_dir: Path,
    token: str | None = None,
    since: str | None = None,
    refresh_cache: bool = True,
    skip_structure: bool = False,
    max_pr_pages: int = 8,
    max_structure_files: int = 1500,
    use_api: bool = True,
    local_paths: dict[str, Path] | None = None,
    native_analytics_dir: Path | None = None,
    progress: object | None = None,
) -> tuple[Dataset, CollectionReport]:
    """Collect every repository into one dataset.

    `use_api=False` skips GitHub entirely: history, branches and landings come from
    the mirror alone. Everything that genuinely requires the API — pull requests,
    reviews, pipeline runs — is then reported as "not available" rather than as
    zero, which keeps the distinction the whole report depends on. `local_paths`
    analyses directories already on disk instead of cloning.
    """
    report = CollectionReport(started_at=datetime.now(timezone.utc))
    report.config_provenance = config.provenance()

    resolved_token = github.resolve_token(token) if use_api else None
    client = github.GitHubClient(resolved_token, max_pr_pages=max_pr_pages) if use_api else None
    classifier = PathClassifier(extra_excludes=config.extra_path_excludes)
    resolver = IdentityResolver(config.identities)

    def say(message: str) -> None:
        if progress is not None and callable(progress):
            progress(message)  # type: ignore[misc]

    # ---------------------------------------------------------------- phase one
    # Mirror every repository and observe its authors, so identity resolution can
    # be frozen once and applied consistently everywhere.
    mirrors: dict[str, clone.MirrorResult] = {}
    api: dict[str, github.RepoCollection] = {}

    for name in repo_names:
        started = time.monotonic()
        outcome = RepoOutcome(repo=name, ok=False, seconds=0.0)
        try:
            if client is not None:
                say(f"reading {name} metadata from GitHub")
                api[name] = client.collect_repo(name)
                outcome.notes.extend(api[name].notes)

            if local_paths and name in local_paths:
                say(f"reading {name} from disk (read-only)")
                path = local_paths[name]
                result = clone.MirrorResult(
                    path=path, repo=name,
                    default_branch=clone.detect_default_branch(path),
                    reused_cache=True, fetch_seconds=0.0,
                    notes=("analysed in place from a local directory; nothing was written to it",),
                )
            else:
                say(f"mirroring {name} (read-only)")
                result = clone.mirror(
                    name, cache_dir, token=resolved_token, since=since, refresh=refresh_cache
                )
            mirrors[name] = result
            outcome.notes.extend(result.notes)

            gitlog.observe_authors(result.path, resolver)
            outcome.ok = True
        except (github.GitHubError, clone.GitError) as exc:
            outcome.error = str(exc)[:500]
            report.warnings.append(f"{name}: {outcome.error}")
        finally:
            outcome.seconds = round(time.monotonic() - started, 1)
            report.outcomes.append(outcome)

    assignment, people = resolver.resolve()
    report.identity_summary = resolution_summary(people)

    # ---------------------------------------------------------------- phase two
    commits: list[Commit] = []
    pull_requests: list[PullRequest] = []
    branches: list[Branch] = []
    runs: list[WorkflowRun] = []
    repo_metas: list[RepoMeta] = []
    excluded_counts: dict[str, int] = {}
    excluded_lines: dict[str, int] = {}
    excluded_paths: dict[str, int] = {}

    outcome_by_repo = {o.repo: o for o in report.outcomes}

    for name in repo_names:
        if name not in mirrors:
            continue
        outcome = outcome_by_repo[name]
        started = time.monotonic()
        collection = api.get(name) or _local_repo_collection(name, mirrors[name])
        result = mirrors[name]
        # The mirror's own view of the default branch wins: the API name can point
        # at a branch that a shallow clone did not fetch.
        branch = result.default_branch or collection.default_branch

        try:
            say(f"parsing {name} history")
            history = gitlog.parse_history(
                repo=name,
                repo_path=result.path,
                default_branch=branch,
                config=config,
                classifier=classifier,
                assignment=assignment,
                people=people,
            )
            commits.extend(history.commits)
            outcome.commits = len(history.commits)
            outcome.notes.extend(history.notes)

            for reason, count in history.excluded.by_reason.items():
                excluded_counts[reason] = excluded_counts.get(reason, 0) + count
            for reason, lines in history.excluded.lines_by_reason.items():
                excluded_lines[reason] = excluded_lines.get(reason, 0) + lines
            for path, lines in history.excluded.top_paths:
                excluded_paths[path] = excluded_paths.get(path, 0) + lines

            stats = None
            structure_notes: list[str] = []
            if not skip_structure:
                say(f"analysing {name} structure")
                stats, structure_notes = structure.analyse_repo(
                    result.path,
                    branch,
                    classifier,
                    max_files=max_structure_files,
                    long_function_lines=config.thresholds.long_function_lines,
                    duplicate_window=config.thresholds.duplicate_window_lines,
                )
                outcome.notes.extend(structure_notes)

            artifacts = structure.find_ai_artifacts(
                result.path, branch, config.ai_artifact_files
            )

            pull_requests.extend(collection.pull_requests)
            branches.extend(collection.branches)
            runs.extend(collection.workflow_runs)
            outcome.pull_requests = len(collection.pull_requests)

            repo_metas.append(
                RepoMeta(
                    name=name,
                    url=collection.url,
                    default_branch=branch,
                    description=collection.description,
                    created_at=collection.created_at,
                    pushed_at=collection.pushed_at,
                    primary_language=collection.primary_language,
                    ai_config_files=tuple(artifacts),
                    structure=stats or RepoMeta(name=name, url="", default_branch="").structure,
                    collection_notes=tuple(outcome.notes),
                    pr_pages_read=collection.pr_pages_read,
                    pr_truncated=collection.pr_truncated,
                )
            )
        except (clone.GitError, ValueError) as exc:
            outcome.ok = False
            outcome.error = str(exc)[:500]
            report.warnings.append(f"{name}: {outcome.error}")
        finally:
            outcome.seconds = round(outcome.seconds + (time.monotonic() - started), 1)

    report.graphql_calls = client.graphql_calls if client else 0
    report.rest_calls = client.rest_calls if client else 0
    report.finished_at = datetime.now(timezone.utc)

    native = None
    if native_analytics_dir is not None:
        from .collect import native_analytics as na

        say(f"importing tool analytics from {native_analytics_dir}")
        native = na.load_directory(native_analytics_dir)
        for note in native.files_read:
            report.warnings.append(f"native analytics: {note}") if False else None
        report.warnings.extend(f"native analytics: {w}" for w in native.warnings)
        if not native.is_empty():
            say(f"imported {native.lines_accepted:,} accepted lines across "
                f"{len({u.day for u in native.usage})} days from {', '.join(native.tools)}")

    projects = _build_projects(config, [m.name for m in repo_metas])
    dataset = Dataset(
        commits=tuple(sorted(commits, key=lambda c: c.authored_at)),
        pull_requests=tuple(pull_requests),
        branches=tuple(branches),
        workflow_runs=tuple(runs),
        repos=tuple(repo_metas),
        people=tuple(_attach_logins(people, pull_requests)),
        projects=tuple(projects),
        native=native,
        excluded=ExcludedFiles(
            by_reason=excluded_counts,
            lines_by_reason=excluded_lines,
            top_paths=tuple(sorted(excluded_paths.items(), key=lambda kv: kv[1], reverse=True)[:20]),
        ),
        collected_at=report.finished_at,
    )
    return dataset, report


def _local_repo_collection(name: str, mirror: clone.MirrorResult) -> github.RepoCollection:
    """Stand in for an API collection using only what the mirror can tell us."""
    from datetime import datetime as _dt

    collected = github.RepoCollection(
        name=name,
        url="",                       # no host known, so citations carry no link
        default_branch=mirror.default_branch,
    )
    for branch_name, iso in clone.list_branches(mirror.path):
        stamp = None
        if iso:
            try:
                stamp = _dt.fromisoformat(iso)
            except ValueError:
                stamp = None
        collected.branches.append(
            Branch(repo=name, name=branch_name, last_commit_at=stamp,
                   is_default=branch_name == mirror.default_branch)
        )
    collected.notes.append(
        "collected without the GitHub API: pull request, review and pipeline metrics are "
        "reported as not available rather than zero, because they were never read"
    )
    return collected


def _build_projects(config: Config, collected: list[str]) -> list[Project]:
    """Apply the repo-to-project mapping, defaulting to one project per repo.

    GitHub has no cross-repository project concept on a Team plan, so this
    mapping is genuinely local knowledge the organisation owns. Repositories not
    named in the mapping are grouped explicitly rather than silently dropped, so
    a stale config file is visible instead of quietly shrinking the report.
    """
    projects: list[Project] = []
    mapped: set[str] = set()
    for name, repos in config.projects.items():
        members = tuple(r for r in repos if r in collected)
        if not members:
            continue
        mapped.update(members)
        meta = config.project_meta.get(name, {})
        projects.append(
            Project(
                name=name,
                repos=members,
                description=meta.get("description"),
                owner=meta.get("owner"),
            )
        )
    unmapped = tuple(r for r in collected if r not in mapped)
    if unmapped:
        if projects:
            projects.append(
                Project(
                    name="Unassigned repositories",
                    repos=unmapped,
                    description=(
                        "Collected repositories with no entry in config/projects.yaml. Add them "
                        "there to roll them into a project."
                    ),
                )
            )
        else:
            projects = [Project(name=repo.split("/")[-1], repos=(repo,)) for repo in unmapped]
    return projects


def _attach_logins(people: list[Person], prs: list[PullRequest]) -> list[Person]:
    """Best-effort link from a git identity to a GitHub login.

    Needed so a person-scoped view can include their pull requests, not only
    their commits. Git identities and GitHub accounts are genuinely separate
    namespaces, so this matches on the noreply-address login first and falls back
    to a normalised-name match against pull request authors.
    """
    from dataclasses import replace as _replace

    from .identity import normalise_name

    login_names = {login: normalise_name(login) for login in {pr.author for pr in prs}}
    resolved: list[Person] = []
    for person in people:
        if person.github_login:
            resolved.append(person)
            continue
        target = normalise_name(person.display_name).replace(" ", "")
        match = next(
            (
                login
                for login, normalised in login_names.items()
                if normalised.replace(" ", "") == target and target
            ),
            None,
        )
        resolved.append(_replace(person, github_login=match) if match else person)
    return resolved
