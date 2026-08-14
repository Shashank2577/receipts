"""
Read-only acquisition of repository history.

Two things this module guarantees, because the instruction was explicit that the
source repositories must not be touched:

  1. It only ever creates a **bare mirror** in a local cache directory. A bare
     mirror has no working tree, so there is nothing to modify, and every read
     afterwards is `git log` / `git show` against that local copy.
  2. It never runs `git push`, never writes to a remote, and never operates
     inside a directory the user might be working in. The only network operations
     are `clone --mirror` and `remote update`, which are both fetches.

Line-level history is read from a local clone rather than the GitHub API on
purpose. The API has no efficient endpoint for "lines added and removed per
author per month across full history" — you would need one request per commit,
which does not survive contact with 500 developers, four years and 300
repositories. A mirror clone plus one `git log --numstat` pass gets the same data
with no rate-limit exposure at all.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

#: Operations that write to a remote. Asserted against, never invoked.
_FORBIDDEN = ("push", "remote add", "remote set-url")


class GitError(RuntimeError):
    """A git command failed. Carries the stderr so the cause is visible."""


@dataclass(frozen=True, slots=True)
class MirrorResult:
    path: Path
    repo: str
    default_branch: str
    reused_cache: bool
    fetch_seconds: float
    notes: tuple[str, ...] = ()


def run_git(repo_path: Path | None, args: list[str], timeout: int = 1800) -> str:
    """Run a read-only git command and return stdout.

    Guards against any argument list that would write to a remote — cheap
    insurance that a future edit to this file cannot start mutating the source
    repositories.
    """
    joined = " ".join(args)
    for forbidden in _FORBIDDEN:
        if joined.startswith(forbidden):
            raise GitError(f"refusing to run a write operation against a remote: git {joined}")

    cmd = ["git"]
    if repo_path is not None:
        cmd += ["-C", str(repo_path)]
    cmd += args
    try:
        completed = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, check=False,
            errors="replace",
        )
    except subprocess.TimeoutExpired as exc:  # pragma: no cover - environment dependent
        raise GitError(f"git {joined} timed out after {timeout}s") from exc
    if completed.returncode != 0:
        raise GitError(f"git {joined} failed ({completed.returncode}): {completed.stderr.strip()[:600]}")
    return completed.stdout


def stream_git(
    repo_path: Path,
    args: list[str],
    separator: str = "\x1e",
    timeout: int = 1800,
    chunk_size: int = 1 << 16,
):
    """Yield records from a read-only git command without buffering all of its output.

    `subprocess.run(capture_output=True)` holds the entire result in memory twice —
    once as bytes and once decoded — before anything is parsed. Measured on a
    4,800-commit repository, a 3.6 MB `git log` output pushed peak memory up by
    27 MB, and Python does not return that to the operating system afterwards. On a
    monorepo with hundreds of thousands of commits the same pattern is the
    difference between running and being killed.

    Reading in chunks and yielding one record at a time keeps the high-water mark
    at roughly one chunk plus the longest single record.
    """
    joined = " ".join(args)
    for forbidden in _FORBIDDEN:
        if joined.startswith(forbidden):
            raise GitError(f"refusing to run a write operation against a remote: git {joined}")

    cmd = ["git", "-C", str(repo_path), *args]
    process = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace",
        bufsize=chunk_size,
    )
    assert process.stdout is not None
    buffer = ""
    try:
        while True:
            chunk = process.stdout.read(chunk_size)
            if not chunk:
                break
            buffer += chunk
            # Hold back the final fragment: it may be an incomplete record.
            if separator in buffer:
                parts = buffer.split(separator)
                buffer = parts.pop()
                for part in parts:
                    if part.strip():
                        yield part
        if buffer.strip():
            yield buffer
    finally:
        if process.stdout is not None:
            process.stdout.close()
        stderr = ""
        if process.stderr is not None:
            stderr = process.stderr.read()
            process.stderr.close()
        code = process.wait(timeout=timeout)
        if code != 0:
            raise GitError(f"git {joined} failed ({code}): {stderr.strip()[:600]}")


def stream_lines(repo_path: Path, args: list[str], timeout: int = 1800):
    """Yield stdout lines from a read-only git command, one at a time.

    Used for the sha listings, which are otherwise a single multi-megabyte string
    on a large repository.
    """
    joined = " ".join(args)
    for forbidden in _FORBIDDEN:
        if joined.startswith(forbidden):
            raise GitError(f"refusing to run a write operation against a remote: git {joined}")

    process = subprocess.Popen(
        ["git", "-C", str(repo_path), *args],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace",
    )
    assert process.stdout is not None
    try:
        for line in process.stdout:
            line = line.strip()
            if line:
                yield line
    finally:
        process.stdout.close()
        stderr = process.stderr.read() if process.stderr is not None else ""
        if process.stderr is not None:
            process.stderr.close()
        code = process.wait(timeout=timeout)
        if code != 0:
            raise GitError(f"git {joined} failed ({code}): {stderr.strip()[:600]}")


def _authenticated_url(repo: str, token: str | None) -> str:
    if token:
        return f"https://x-access-token:{token}@github.com/{repo}.git"
    return f"https://github.com/{repo}.git"


def _redact(text: str) -> str:
    return re.sub(r"x-access-token:[^@]+@", "x-access-token:***@", text)


def mirror(
    repo: str,
    cache_dir: Path,
    token: str | None = None,
    since: str | None = None,
    refresh: bool = True,
) -> MirrorResult:
    """Create or refresh a bare mirror of `repo` inside `cache_dir`.

    `since` enables a shallow fetch, which is the main cost lever on large
    repositories: it trades full history for a much faster first run. When it is
    used, a note is recorded so the dashboard can state that history was
    truncated rather than letting a reader assume the numbers cover everything.
    """
    import time

    cache_dir.mkdir(parents=True, exist_ok=True)
    dest = cache_dir / f"{repo.replace('/', '__')}.git"
    notes: list[str] = []
    started = time.monotonic()
    reused = dest.exists() and (dest / "HEAD").exists()

    if reused:
        if refresh:
            try:
                run_git(dest, ["remote", "update", "--prune"])
            except GitError as exc:
                notes.append(f"cache refresh failed, using existing mirror: {_redact(str(exc))[:200]}")
        else:
            notes.append("used cached mirror without refreshing")
    else:
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        args = ["clone", "--mirror", "--no-tags"]
        if since:
            args += [f"--shallow-since={since}"]
            notes.append(
                f"shallow clone from {since}: commits before this date are absent, so all "
                "historical totals are truncated at that boundary"
            )
        args += [_authenticated_url(repo, token), str(dest)]
        try:
            run_git(None, args)
        except GitError as exc:
            raise GitError(_redact(str(exc))) from None

    fetch_seconds = time.monotonic() - started
    default_branch = detect_default_branch(dest)
    return MirrorResult(
        path=dest,
        repo=repo,
        default_branch=default_branch,
        reused_cache=reused,
        fetch_seconds=round(fetch_seconds, 1),
        notes=tuple(notes),
    )


def detect_default_branch(repo_path: Path) -> str:
    """Find the branch the product is built from.

    Falls back through the usual candidates, because a mirror's HEAD is not
    always set and several of these repositories use deploy branches rather than
    `main`.
    """
    try:
        head = run_git(repo_path, ["symbolic-ref", "--short", "HEAD"]).strip()
        if head:
            return head
    except GitError:
        pass
    try:
        listing = run_git(repo_path, ["branch", "--format=%(refname:short)"])
        branches = [line.strip() for line in listing.splitlines() if line.strip()]
    except GitError:
        return "HEAD"
    for candidate in ("main", "master", "develop", "development"):
        if candidate in branches:
            return candidate
    return branches[0] if branches else "HEAD"


def list_tree(repo_path: Path, ref: str) -> list[str]:
    """Every file path on `ref`. Used for AI artefact detection and structure scans."""
    try:
        output = run_git(repo_path, ["ls-tree", "-r", "--name-only", ref])
    except GitError:
        return []
    return [line for line in output.splitlines() if line]


def read_file(repo_path: Path, ref: str, path: str, max_bytes: int = 400_000) -> str | None:
    """Read one file's contents at `ref`, or None if it is missing or too large."""
    try:
        size_out = run_git(repo_path, ["cat-file", "-s", f"{ref}:{path}"]).strip()
        if size_out.isdigit() and int(size_out) > max_bytes:
            return None
    except GitError:
        return None
    try:
        return run_git(repo_path, ["show", f"{ref}:{path}"], timeout=120)
    except GitError:
        return None


def list_branches(repo_path: Path) -> list[tuple[str, str | None]]:
    """Branch names and last-commit dates, straight from the mirror.

    Means branch hygiene metrics work without any API access at all — useful for
    the offline demo, for GitLab or Bitbucket users, and for anyone who cannot
    issue a token.
    """
    try:
        output = run_git(
            repo_path,
            ["for-each-ref", "refs/heads/",
             "--format=%(refname:short)%09%(committerdate:iso-strict)"],
        )
    except GitError:
        return []
    branches: list[tuple[str, str | None]] = []
    for line in output.splitlines():
        if not line.strip():
            continue
        name, _, date = line.partition("\t")
        branches.append((name.strip(), date.strip() or None))
    return branches


def cleanup(cache_dir: Path) -> None:
    """Remove the whole mirror cache. Only ever touches our own cache directory."""
    shutil.rmtree(cache_dir, ignore_errors=True)
