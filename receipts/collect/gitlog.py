"""
Parsing git history into `Commit` records.

One `git log --numstat` pass produces every line-level fact this system needs,
which is what keeps a 300-repository run affordable. The work here is turning
that stream into typed records while attaching the classifications that later
metrics depend on: which files count, which tool left a trace, what kind of
change it was, and whether it landed on the default branch.

Field separators are `\\x1e` (record) and `\\x1f` (field) — ASCII control
characters that do not occur in commit messages or file paths, so no amount of
creative commit-message formatting can corrupt the parse.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..config import Config
from ..identity import IdentityResolver
from ..model import Commit, ExcludedFiles, FileChange, Person
from ..pathrules import PathClassifier
from .clone import GitError, stream_git, stream_lines

_RECORD_SEP = "\x1e"
_FIELD_SEP = "\x1f"
_LOG_FORMAT = (
    f"{_RECORD_SEP}%H{_FIELD_SEP}%P{_FIELD_SEP}%an{_FIELD_SEP}%ae{_FIELD_SEP}"
    f"%aI{_FIELD_SEP}%s{_FIELD_SEP}%B{_FIELD_SEP}"
)

_REVERT_SHA = re.compile(r"This reverts commit ([0-9a-f]{7,40})", re.IGNORECASE)
_CONVENTIONAL = re.compile(r"^\s*([a-z]+)(?:\([^)]*\))?!?\s*:", re.IGNORECASE)
_PR_REF = re.compile(r"#(\d+)")


@dataclass(slots=True)
class GitLogResult:
    commits: list[Commit]
    people: list[Person]
    excluded: ExcludedFiles
    landings: list[str]
    default_branch_shas: frozenset[str]
    notes: list[str]
    identity_merges: int


def observe_authors(repo_path: Path, resolver: IdentityResolver) -> int:
    """Feed every author in this repository into a shared identity resolver.

    Run as a cheap pre-pass across all repositories before any full parse, so a
    person who appears under different addresses in different repositories
    resolves to one identity org-wide. Without this, org-level contributor counts
    and bus factors would be wrong in the direction that hides risk.
    """
    seen = 0
    try:
        for line in stream_lines(repo_path, ["log", "--all", f"--format=%an{_FIELD_SEP}%ae"]):
            if _FIELD_SEP not in line:
                continue
            name, email = line.split(_FIELD_SEP, 1)
            resolver.observe(name.strip(), email.strip())
            seen += 1
    except GitError:
        return seen
    return seen


def parse_history(
    repo: str,
    repo_path: Path,
    default_branch: str,
    config: Config,
    classifier: PathClassifier,
    resolver: IdentityResolver | None = None,
    assignment: dict[tuple[str, str], str] | None = None,
    people: list[Person] | None = None,
) -> GitLogResult:
    """Read the whole history of one mirror into typed records.

    Pass `assignment` and `people` from an already-resolved shared resolver when
    collecting several repositories, so identities are consistent across them.
    """
    notes: list[str] = []
    default_shas = _reachable_shas(repo_path, default_branch, notes)
    landings = _first_parent_landings(repo_path, default_branch, notes)

    log_args = ["log", "--all", "--numstat", f"--pretty=format:{_LOG_FORMAT}"]

    use_supplied_identities = assignment is not None
    resolver = resolver or IdentityResolver(config.identities)

    parsed: list[_RawCommit] = []
    seen_shas: set[str] = set()
    excluded_counts: Counter[str] = Counter()
    excluded_lines: Counter[str] = Counter()
    excluded_paths: Counter[str] = Counter()

    resolved_assignment: dict[tuple[str, str], str] = assignment or {}
    resolved_people: list[Person] = list(people or [])
    landing_shas = frozenset(landings)
    interned_repo = sys.intern(repo)
    commits: list[Commit] = []

    # When identities were resolved up front — the org-wide path, and the one that
    # matters at scale — each record is converted to its final `Commit` inside the
    # stream and the raw form is released immediately. The alternative holds the raw
    # records (including every full commit body) and the built commits alive at the
    # same time, roughly doubling the high-water mark.
    #
    # Single-repository mode still needs two passes, because identities cannot be
    # merged until every author has been seen.
    def convert(entry: _RawCommit) -> None:
        files: list[FileChange] = []
        for added, removed, path in entry.file_stats:
            classification = classifier.classify(path)
            change = FileChange(
                # Interned: a busy repository references the same few thousand paths
                # tens of thousands of times. Measured on one repository, 22,273
                # path references were 22,273 separate string objects for only
                # 6,409 distinct paths.
                path=sys.intern(path),
                added=added,
                removed=removed,
                kind=classification.kind,
                exclude_reason=classification.reason if classification.excluded else None,
            )
            files.append(change)
            if change.exclude_reason:
                excluded_counts[change.exclude_reason] += 1
                excluded_lines[change.exclude_reason] += added + removed
                excluded_paths[path] += added + removed

        tools = _detect_ai_tools(entry.message, config)
        revert_sha = _revert_target(entry.message)
        commits.append(
            Commit(
                # repo, author fields and archetype repeat once per commit and have
                # only a handful of distinct values each. sha and subject are not
                # interned: they are nearly all unique, so interning would only add
                # entries to a table that is never reused.
                repo=interned_repo,
                sha=entry.sha,
                author_key=sys.intern(resolved_assignment.get(
                    (entry.author_name, entry.author_email.lower()),
                    entry.author_email.lower() or f"name:{entry.author_name.lower()}",
                )),
                author_name=sys.intern(entry.author_name),
                author_email=sys.intern(entry.author_email),
                authored_at=entry.authored_at,
                local_hour=entry.local_hour,
                local_weekday=entry.local_weekday,
                subject=entry.subject,
                files=tuple(files),
                ai_tools=tools,
                archetype=_intern_optional(classify_archetype(entry.subject, config)),
                is_revert=bool(revert_sha) or _looks_like_remediation(entry.subject, config),
                reverts_sha=revert_sha,
                on_default_branch=entry.sha in default_shas,
                parent_count=entry.parent_count,
                is_landing=entry.sha in landing_shas,
            )
        )

    try:
        for record in stream_git(repo_path, log_args, separator=_RECORD_SEP):
            entry = _parse_record(record)
            if entry is None or entry.sha in seen_shas:
                continue  # `--all` can present the same commit through several refs
            seen_shas.add(entry.sha)
            if use_supplied_identities:
                convert(entry)
            else:
                resolver.observe(entry.author_name, entry.author_email)
                parsed.append(entry)
    except GitError as exc:
        notes.append(f"history read failed after {len(seen_shas):,} commits: {exc}")
        return GitLogResult([], [], ExcludedFiles(), landings, default_shas, notes, 0)

    if not use_supplied_identities:
        assignment, people = resolver.resolve()
        resolved_assignment = assignment or {}
        resolved_people = list(people or [])
        for entry in parsed:
            convert(entry)
        parsed.clear()

    commits.sort(key=lambda c: c.authored_at)
    excluded = ExcludedFiles(
        by_reason=dict(excluded_counts),
        lines_by_reason=dict(excluded_lines),
        top_paths=tuple(excluded_paths.most_common(20)),
    )
    merged = sum(1 for p in resolved_people if len(p.emails) > 1)
    return GitLogResult(
        commits, resolved_people, excluded, landings, default_shas, notes, merged
    )


@dataclass(slots=True)
class _RawCommit:
    sha: str
    parent_count: int
    author_name: str
    author_email: str
    authored_at: datetime
    local_hour: int
    local_weekday: int
    subject: str
    message: str
    file_stats: list[tuple[int, int, str]]


def _parse_record(record: str) -> _RawCommit | None:
    fields = record.split(_FIELD_SEP)
    if len(fields) < 7:
        return None
    sha, parents, author_name, author_email, date_iso, subject, tail = fields[:7]
    message = tail
    # Everything after the message field is the numstat block.
    remainder = fields[7] if len(fields) > 7 else ""
    stat_blob = remainder if remainder.strip() else _trailing_stats(tail)
    if stat_blob is not remainder:
        message = tail[: len(tail) - len(stat_blob)] if stat_blob else tail

    try:
        authored_at = datetime.fromisoformat(date_iso.strip())
    except ValueError:
        return None

    # `%aI` is strict ISO 8601 with the author's own offset, so fromisoformat keeps
    # their local wall-clock time. That is what the working-pattern metrics need.
    local_hour = authored_at.hour
    local_weekday = authored_at.weekday()

    return _RawCommit(
        sha=sha.strip(),
        parent_count=len(parents.split()) if parents.strip() else 0,
        author_name=author_name.strip(),
        author_email=author_email.strip(),
        authored_at=authored_at,
        local_hour=local_hour,
        local_weekday=local_weekday,
        subject=subject.strip(),
        message=message,
        file_stats=_parse_numstat(stat_blob),
    )


def _trailing_stats(blob: str) -> str:
    """Recover the numstat block when it is glued to the message field.

    `%B` includes the trailing newline, so the numstat lines land in the same
    field. Numstat lines are strictly `added<TAB>removed<TAB>path`, which makes
    them safe to identify from the end of the blob backwards.
    """
    lines = blob.splitlines()
    start = len(lines)
    for index in range(len(lines) - 1, -1, -1):
        line = lines[index]
        if not line.strip() and start < len(lines):
            break
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) == 3 and _is_stat_field(parts[0]) and _is_stat_field(parts[1]):
            start = index
        else:
            break
    if start >= len(lines):
        return ""
    return "\n".join(lines[start:])


def _is_stat_field(value: str) -> bool:
    return value.isdigit() or value == "-"


def _parse_numstat(blob: str) -> list[tuple[int, int, str]]:
    stats: list[tuple[int, int, str]] = []
    for line in blob.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added_raw, removed_raw, path = parts
        if not (_is_stat_field(added_raw) and _is_stat_field(removed_raw)):
            continue
        # "-" means binary; git cannot count lines, so neither do we.
        added = int(added_raw) if added_raw.isdigit() else 0
        removed = int(removed_raw) if removed_raw.isdigit() else 0
        stats.append((added, removed, _normalise_rename(path)))
    return stats


def _normalise_rename(path: str) -> str:
    """Collapse git's rename notation to the destination path.

    Git writes renames as `old/{a => b}/file` or `old => new`. The destination is
    what future commits will touch, so that is the identity a hotspot or rework
    calculation needs.
    """
    if "=>" not in path:
        return path.strip()
    if "{" in path and "}" in path:
        prefix, rest = path.split("{", 1)
        middle, suffix = rest.split("}", 1)
        _, new = middle.split("=>", 1)
        return f"{prefix}{new.strip()}{suffix}".replace("//", "/").strip()
    _, new = path.split("=>", 1)
    return new.strip()


def _intern_optional(value: str | None) -> str | None:
    return sys.intern(value) if value else value


def _reachable_shas(repo_path: Path, branch: str, notes: list[str]) -> frozenset[str]:
    try:
        return frozenset(stream_lines(repo_path, ["log", branch, "--format=%H"]))
    except GitError as exc:
        notes.append(
            f"could not enumerate the default branch ({branch}): {exc}. "
            "Landing-based metrics (release cadence, direct pushes) are unavailable."
        )
        return frozenset()


def _first_parent_landings(repo_path: Path, branch: str, notes: list[str]) -> list[str]:
    """The commits that represent a distinct arrival of work on the default branch.

    First-parent traversal is the standard way to count this: it follows the
    branch's own line of development and treats each merge as one landing rather
    than counting every commit that came in with it.
    """
    try:
        return list(stream_lines(repo_path, ["log", "--first-parent", branch, "--format=%H"]))
    except GitError:
        notes.append(f"first-parent history unavailable for {branch}; release cadence omitted")
        return []


def _detect_ai_tools(message: str, config: Config) -> tuple[str, ...]:
    found: list[str] = []
    for signature in config.ai_signatures:
        # Several patterns map to the same tool, so record each tool only once.
        if signature.pattern.search(message) and signature.tool not in found:
            found.append(signature.tool)
    return tuple(found)


def _revert_target(message: str) -> str | None:
    match = _REVERT_SHA.search(message)
    return match.group(1) if match else None


def _looks_like_remediation(subject: str, config: Config) -> bool:
    return any(pattern.search(subject) for pattern in config.remediation_patterns)


def classify_archetype(subject: str, config: Config) -> str | None:
    """Label what kind of work a commit represents.

    Conventional-commit prefixes are authoritative when present; keyword matching
    is the fallback. Returns None when neither applies, so the coverage of this
    classification can be reported honestly rather than defaulting everything
    unrecognised into 'chore'.
    """
    match = _CONVENTIONAL.match(subject)
    if match:
        prefix = match.group(1).lower()
        mapped = config.archetype_prefixes.get(prefix)
        if mapped:
            return mapped
    if subject.lower().startswith("revert"):
        return "fix"
    if subject.lower().startswith("merge "):
        return "chore"
    for archetype, pattern in config.archetype_keywords:
        if pattern.search(subject):
            return archetype
    return None


def pr_number_from_subject(subject: str) -> int | None:
    """Extract a pull request number from a merge or squash commit subject."""
    match = _PR_REF.search(subject)
    return int(match.group(1)) if match else None
