"""
The rework model — what most tools call "churn".

This is the metric leadership asks about most and the one most often computed in
a way that cannot be defended, so the model is written out explicitly here rather
than reduced to a ratio of monthly totals.

**How it works.** For each file, walk its changes in chronological order and keep
a stack of recent additions. When a later change removes lines from that file,
those removals consume the most recent still-in-window additions first
(last-in-first-out, because the code most likely to be rewritten is the code most
recently written). Whatever gets consumed is *rework*: lines that were written and
then unwritten inside the window.

**Why not simply compare monthly additions to deletions.** That approach cannot
distinguish "we deleted a legacy module we wrote four years ago" — which is
excellent — from "we rewrote last week's work three times" — which is waste. They
have opposite meanings and identical arithmetic. Attributing each removal to the
specific addition it consumed is what makes the number mean what its name says.

**What it costs in accuracy.** Attribution is at file level, not line level. Real
line-level attribution needs `git blame` per revision, which is orders of
magnitude more expensive across four years and hundreds of repositories. The
consequence is stated in the metric's caveats rather than hidden: a file touched
twice in quick succession reads as rework even when the second visit touched
entirely different lines.

Every event retains both commits involved, so the dashboard can show *which*
specific work was rewritten and *when* — the evidence, not just the rate.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field

from ..model import Commit


@dataclass(frozen=True, slots=True)
class ReworkEvent:
    """One concrete instance of written code being unwritten."""

    repo: str
    path: str
    lines: int
    original: Commit
    rewriter: Commit
    days_between: float

    @property
    def cohort(self) -> str:
        return "ai" if self.original.ai_traced else "human"


@dataclass(slots=True)
class CohortTotals:
    added: int = 0
    reworked: int = 0

    @property
    def rate(self) -> float | None:
        if not self.added:
            return None
        return round(100.0 * self.reworked / self.added, 1)


@dataclass(slots=True)
class ReworkResult:
    window_days: int
    added_lines: int = 0
    reworked_lines: int = 0
    events: list[ReworkEvent] = field(default_factory=list)
    by_cohort: dict[str, CohortTotals] = field(default_factory=dict)
    by_file: dict[tuple[str, str], int] = field(default_factory=dict)
    by_month: dict[str, CohortTotals] = field(default_factory=dict)
    files_considered: int = 0

    @property
    def rate(self) -> float | None:
        if not self.added_lines:
            return None
        return round(100.0 * self.reworked_lines / self.added_lines, 1)

    def top_events(self, limit: int = 5) -> list[ReworkEvent]:
        return sorted(self.events, key=lambda e: e.lines, reverse=True)[:limit]

    def top_files(self, limit: int = 10) -> list[tuple[str, str, int]]:
        ordered = sorted(self.by_file.items(), key=lambda kv: kv[1], reverse=True)[:limit]
        return [(repo, path, lines) for (repo, path), lines in ordered]

    def cohort(self, name: str) -> CohortTotals:
        return self.by_cohort.get(name, CohortTotals())


@dataclass(slots=True)
class _Pending:
    commit: Commit
    remaining: int


def compute_rework(commits: Iterable[Commit], window_days: int = 21) -> ReworkResult:
    """Run the rework model over a set of commits.

    Commits do not need to be pre-sorted; they are grouped per file and ordered
    within each file, which is the only ordering the model depends on.
    """
    result = ReworkResult(window_days=window_days)
    window_seconds = window_days * 86400

    per_file: dict[tuple[str, str], list[tuple[Commit, int, int]]] = defaultdict(list)
    for commit in commits:
        if commit.is_merge:
            continue
        for change in commit.counted_files:
            if change.added == 0 and change.removed == 0:
                continue
            per_file[(commit.repo, change.path)].append((commit, change.added, change.removed))
            result.added_lines += change.added
            cohort = result.by_cohort.setdefault(
                "ai" if commit.ai_traced else "human", CohortTotals()
            )
            cohort.added += change.added
            month = result.by_month.setdefault(commit.month, CohortTotals())
            month.added += change.added

    result.files_considered = len(per_file)

    for (repo, path), changes in per_file.items():
        changes.sort(key=lambda entry: entry[0].authored_at)
        pending: list[_Pending] = []

        for commit, added, removed in changes:
            # Drop additions that have aged out of the window — rewriting them is
            # ordinary maintenance, not rework.
            cutoff = commit.authored_at.timestamp() - window_seconds
            pending = [p for p in pending if p.commit.authored_at.timestamp() >= cutoff]

            to_consume = removed
            while to_consume > 0 and pending:
                candidate = pending[-1]
                if candidate.commit.sha == commit.sha:
                    # A commit that adds and removes in the same file in one go is
                    # editing its own new lines; not rework against earlier work.
                    break
                taken = min(to_consume, candidate.remaining)
                if taken <= 0:
                    pending.pop()
                    continue
                candidate.remaining -= taken
                to_consume -= taken
                result.reworked_lines += taken
                result.by_file[(repo, path)] = result.by_file.get((repo, path), 0) + taken
                result.by_cohort.setdefault(
                    "ai" if candidate.commit.ai_traced else "human", CohortTotals()
                ).reworked += taken
                result.by_month.setdefault(candidate.commit.month, CohortTotals()).reworked += taken

                gap_days = (
                    commit.authored_at - candidate.commit.authored_at
                ).total_seconds() / 86400.0
                result.events.append(
                    ReworkEvent(
                        repo=repo,
                        path=path,
                        lines=taken,
                        original=candidate.commit,
                        rewriter=commit,
                        days_between=round(gap_days, 1),
                    )
                )
                if candidate.remaining <= 0:
                    pending.pop()

            if added:
                pending.append(_Pending(commit=commit, remaining=added))

    # Keep only the heaviest events; the full list can be very long and only the
    # top ones are ever cited as evidence.
    result.events.sort(key=lambda e: e.lines, reverse=True)
    del result.events[200:]
    return result
