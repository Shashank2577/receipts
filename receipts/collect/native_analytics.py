"""
Importing AI usage from the tools' own analytics.

This is the honest answer to the biggest limitation in the report. Commit-trace
detection gives a *floor* — it counts only work where a tool chose to leave a
signature, and every signature can be switched off. Cursor and GitHub Copilot both
record what actually happened, and both will export it. Reading those exports turns
the AI numbers from inferred into measured, for the period the export covers.

Two shapes are supported, because they are the two that exist:

  **GitHub Copilot metrics API** (`GET /orgs/{org}/copilot/metrics`) — daily,
  organisation-wide, with suggested and accepted line counts per language. Gives a
  real acceptance rate, but is not attributable to a person or a commit.

  **Cursor Admin API** (`POST /teams/daily-usage-data`) — daily *per user*, with
  total and accepted lines. Attributable to a person by email address, which means
  it can be joined to the identities this tool already resolves.

Neither is retroactive: they only cover dates after telemetry was enabled. That
boundary is recorded on every metric derived from them, so nobody reads a partial
window as a full history.

Nothing here calls an API. You export the JSON with your own credentials — `gh api`
or `curl` — and point `--native-analytics` at the directory. That keeps the zero-AI,
zero-extra-credential guarantee intact and means the importer works the same
whether you have API access or a colleague emailed you a file.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class NativeUsage:
    """One day of recorded AI usage, from a tool's own telemetry."""

    day: date
    tool: str
    lines_suggested: int
    lines_accepted: int
    person_email: str | None = None
    active_users: int = 0
    source_file: str = ""

    @property
    def acceptance_rate(self) -> float | None:
        if not self.lines_suggested:
            return None
        return round(100.0 * self.lines_accepted / self.lines_suggested, 1)


@dataclass(slots=True)
class NativeAnalytics:
    """Everything imported, plus what it does and does not cover."""

    usage: list[NativeUsage] = field(default_factory=list)
    files_read: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def tools(self) -> list[str]:
        return sorted({u.tool for u in self.usage})

    @property
    def covered_from(self) -> date | None:
        return min((u.day for u in self.usage), default=None)

    @property
    def covered_to(self) -> date | None:
        return max((u.day for u in self.usage), default=None)

    @property
    def lines_accepted(self) -> int:
        return sum(u.lines_accepted for u in self.usage)

    @property
    def lines_suggested(self) -> int:
        return sum(u.lines_suggested for u in self.usage)

    @property
    def has_per_person_data(self) -> bool:
        return any(u.person_email for u in self.usage)

    def people(self) -> set[str]:
        return {u.person_email.lower() for u in self.usage if u.person_email}

    def is_empty(self) -> bool:
        return not self.usage

    def to_dict(self) -> dict[str, Any]:
        return {
            "tools": self.tools,
            "files_read": list(self.files_read),
            "warnings": list(self.warnings),
            "covered_from": self.covered_from.isoformat() if self.covered_from else None,
            "covered_to": self.covered_to.isoformat() if self.covered_to else None,
            "days": len({u.day for u in self.usage}),
            "lines_suggested": self.lines_suggested,
            "lines_accepted": self.lines_accepted,
            "per_person": self.has_per_person_data,
            "people_seen": len(self.people()),
        }


def _parse_day(value: Any) -> date | None:
    if not value:
        return None
    text = str(value)
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(text[: len(fmt) + 2].rstrip("Z"), fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _load_copilot(payload: Any, source: str, out: NativeAnalytics) -> int:
    """GitHub Copilot metrics API: a list of daily organisation-wide records."""
    if not isinstance(payload, list):
        return 0
    added = 0
    for entry in payload:
        if not isinstance(entry, dict) or "date" not in entry:
            continue
        day = _parse_day(entry.get("date"))
        if day is None:
            continue
        suggested = accepted = 0
        completions = entry.get("copilot_ide_code_completions") or {}
        for editor in completions.get("editors", []) or []:
            for model in editor.get("models", []) or []:
                for language in model.get("languages", []) or []:
                    suggested += int(language.get("total_code_lines_suggested") or 0)
                    accepted += int(language.get("total_code_lines_accepted") or 0)
        # Older shape: languages directly under the completions block.
        for language in completions.get("languages", []) or []:
            suggested += int(language.get("total_code_lines_suggested") or 0)
            accepted += int(language.get("total_code_lines_accepted") or 0)
        if suggested == 0 and accepted == 0:
            continue
        out.usage.append(
            NativeUsage(
                day=day, tool="github_copilot",
                lines_suggested=suggested, lines_accepted=accepted,
                active_users=int(entry.get("total_engaged_users")
                                 or entry.get("total_active_users") or 0),
                source_file=source,
            )
        )
        added += 1
    return added


def _load_cursor(payload: Any, source: str, out: NativeAnalytics) -> int:
    """Cursor Admin API daily usage: per user, per day."""
    rows = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return 0
    added = 0
    for entry in rows:
        if not isinstance(entry, dict):
            continue
        day = _parse_day(entry.get("date") or entry.get("day"))
        if day is None:
            continue
        total = int(entry.get("totalLinesAdded") or entry.get("total_lines_added") or 0)
        accepted = int(entry.get("acceptedLinesAdded") or entry.get("accepted_lines_added") or 0)
        if total == 0 and accepted == 0:
            continue
        email = entry.get("email") or entry.get("userEmail") or entry.get("user_email")
        out.usage.append(
            NativeUsage(
                day=day, tool="cursor",
                lines_suggested=total, lines_accepted=accepted,
                person_email=str(email).strip().lower() if email else None,
                active_users=1 if email else 0,
                source_file=source,
            )
        )
        added += 1
    return added


#: Loaders tried in order. The first that recognises the shape wins.
LOADERS = (
    ("GitHub Copilot metrics", _load_copilot),
    ("Cursor daily usage", _load_cursor),
)


def load_directory(path: Path) -> NativeAnalytics:
    """Read every JSON export in a directory.

    Deliberately shape-sniffing rather than filename-driven: people name these
    exports whatever they like, and refusing to read `usage.json` because it was
    not called `cursor-usage.json` is the kind of friction that stops a feature
    being used.
    """
    out = NativeAnalytics()
    if not path.exists():
        out.warnings.append(f"native analytics directory not found: {path}")
        return out

    files = sorted(p for p in path.rglob("*.json") if p.is_file())
    if not files:
        out.warnings.append(
            f"no .json files under {path}. Export Copilot metrics with "
            "`gh api /orgs/ORG/copilot/metrics > copilot.json`, or Cursor usage from "
            "the Admin API, and put the files here."
        )
        return out

    for file in files:
        try:
            payload = json.loads(file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            out.warnings.append(f"{file.name}: not readable as JSON ({exc})")
            continue

        for label, loader in LOADERS:
            added = loader(payload, file.name, out)
            if added:
                out.files_read.append(f"{file.name}: {added} daily records ({label})")
                break
        else:
            out.warnings.append(
                f"{file.name}: shape not recognised as a Copilot or Cursor export, so it was "
                "skipped rather than guessed at"
            )
    return out
