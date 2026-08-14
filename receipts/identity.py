"""
Identity resolution: turning many git addresses into one person.

Real repositories are messy in a way that quietly ruins people-metrics. The
same engineer appears as `alice@corp.com`, `alice@users.noreply.github.com`,
`Alice Smith <alice@laptop.local>` and `asmith`. Counted naively, one person
becomes four contributors, which inflates the contributor count, deflates the
top-contributor share, and makes the bus factor look far healthier than it is —
precisely the direction that hides risk.

Bots are worse. A single Dependabot can out-commit an entire team, and if it is
counted as a contributor then every per-person percentage in the report is wrong.

The merge strategy is deliberately conservative: merge on evidence, not on
resemblance. Two different people genuinely named "Chris" must not be collapsed
into one, so name-based merging only applies when the name is distinctive enough
to carry the risk.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field

from .model import Person

#: Patterns for accounts that are automation rather than people.
BOT_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\[bot\]",
        r"^(dependabot|renovate|greenkeeper|snyk-bot|imgbot|allcontributors)\b",
        r"^github-actions",
        r"\bbot@",
        r"^(jenkins|travis|circleci|teamcity|azure-pipelines|gitlab-runner)\b",
        r"^(semantic-release|release-please|changeset-bot)\b",
        r"noreply@github\.com$",
    )
)

#: Noreply addresses that encode a real GitHub login and should be unwrapped.
_GH_NOREPLY = re.compile(r"^(?:\d+\+)?([A-Za-z0-9-]+)@users\.noreply\.github\.com$", re.IGNORECASE)

#: Local-part suffixes that indicate a machine, not a mailbox.
_LOCAL_HOSTS = re.compile(r"@(localhost|.*\.local|.*\.lan|example\.com)$", re.IGNORECASE)


@dataclass
class _Candidate:
    emails: set[str] = field(default_factory=set)
    names: set[str] = field(default_factory=set)
    commits: int = 0
    logins: set[str] = field(default_factory=set)


def normalise_name(name: str) -> str:
    """Fold a display name to a comparable form.

    Strips accents, punctuation and case so `José Álvarez` and `jose alvarez`
    compare equal, which is the common case for the same person configuring git
    differently on two machines.
    """
    decomposed = unicodedata.normalize("NFKD", name)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-z0-9]+", " ", stripped.lower())
    return " ".join(cleaned.split())


def normalise_email(email: str) -> str:
    return email.strip().lower()


def is_bot(name: str, email: str) -> bool:
    blob = f"{name} {email}"
    return any(pattern.search(blob) for pattern in BOT_PATTERNS)


def github_login_from_email(email: str) -> str | None:
    match = _GH_NOREPLY.match(email.strip())
    return match.group(1) if match else None


def _is_distinctive(normalised_name: str) -> bool:
    """Whether a name is safe to merge two different email addresses on.

    A full name with at least two parts and enough characters is treated as
    distinctive. A single first name is not, because merging every `chris` in a
    500-person organisation into one person would be a serious error in the
    direction of understating risk.
    """
    parts = normalised_name.split()
    return len(parts) >= 2 and len(normalised_name) >= 6


class IdentityResolver:
    """Builds a stable person key for each git author.

    Usage is two-phase: `observe()` every author seen while parsing history,
    then `resolve()` once to get the merged `Person` records and a lookup from
    each raw (name, email) pair to its person key.
    """

    def __init__(self, aliases: dict[str, list[str]] | None = None) -> None:
        # aliases maps a canonical display name to a list of emails or names that
        # should be forced together, for the cases automation cannot infer.
        self._aliases = aliases or {}
        self._forced: dict[str, str] = {}
        for canonical, members in self._aliases.items():
            for member in members:
                self._forced[member.strip().lower()] = canonical
        self._observations: list[tuple[str, str]] = []
        self._counts: dict[tuple[str, str], int] = defaultdict(int)

    def observe(self, name: str, email: str) -> None:
        key = (name.strip(), normalise_email(email))
        if key not in self._counts:
            self._observations.append(key)
        self._counts[key] += 1

    def resolve(self) -> tuple[dict[tuple[str, str], str], list[Person]]:
        """Group observations into people.

        Returns the (name, email) -> person key map used while building commits,
        plus the `Person` records themselves.
        """
        groups: dict[str, _Candidate] = {}
        assignment: dict[tuple[str, str], str] = {}
        by_email: dict[str, str] = {}
        by_name: dict[str, str] = {}

        for name, email in self._observations:
            count = self._counts[(name, email)]
            norm_name = normalise_name(name)
            login = github_login_from_email(email)

            group_key = self._pick_group(name, email, norm_name, login, by_email, by_name)
            candidate = groups.setdefault(group_key, _Candidate())
            candidate.commits += count
            if email:
                candidate.emails.add(email)
            if name:
                candidate.names.add(name)
            if login:
                candidate.logins.add(login)

            assignment[(name, email)] = group_key
            if email and not _LOCAL_HOSTS.search(email):
                by_email.setdefault(email, group_key)
            if _is_distinctive(norm_name):
                by_name.setdefault(norm_name, group_key)

        people = [
            Person(
                key=key,
                display_name=self._display_name(candidate),
                emails=tuple(sorted(candidate.emails)),
                names=tuple(sorted(candidate.names)),
                is_bot=any(is_bot(n, e) for n in candidate.names or {""} for e in candidate.emails or {""}),
                github_login=sorted(candidate.logins)[0] if candidate.logins else None,
            )
            for key, candidate in groups.items()
        ]
        people.sort(key=lambda p: p.display_name.lower())
        return assignment, people

    def _pick_group(
        self,
        name: str,
        email: str,
        norm_name: str,
        login: str | None,
        by_email: dict[str, str],
        by_name: dict[str, str],
    ) -> str:
        # Precedence matters, and this order is the whole correctness argument:
        #
        #   1. an explicit alias from configuration always wins;
        #   2. an exact email match is the strongest automatic evidence;
        #   3. a distinctive full name comes *before* the GitHub-login rule, because
        #      one person's corporate address and their GitHub noreply address share
        #      a name but nothing else. Checking the login first would open a second
        #      group for the same person and inflate every contributor count.
        #   4. only then fall back to login, then email, then name alone.
        forced = self._forced.get(email) or self._forced.get(norm_name)
        if forced:
            return f"alias:{normalise_name(forced)}"
        if email in by_email:
            return by_email[email]
        if norm_name in by_name:
            return by_name[norm_name]
        if login:
            return f"gh:{login.lower()}"
        if email and not _LOCAL_HOSTS.search(email):
            return f"email:{email}"
        if norm_name:
            return f"name:{norm_name}"
        return f"email:{email or 'unknown'}"

    @staticmethod
    def _display_name(candidate: _Candidate) -> str:
        """Prefer the longest real-looking name, falling back to the email local part."""
        named = [n for n in candidate.names if n and "@" not in n]
        if named:
            return max(named, key=lambda n: (len(n.split()), len(n)))
        if candidate.names:
            return sorted(candidate.names)[0]
        if candidate.emails:
            return sorted(candidate.emails)[0].split("@")[0]
        return "unknown"


def resolution_summary(people: list[Person]) -> dict[str, object]:
    """Facts about the merge, for the collection-notes citation.

    Surfaced in the dashboard so a reader who thinks the contributor count looks
    wrong can see how much merging happened and check the specific cases.
    """
    merged = [p for p in people if len(p.emails) > 1]
    return {
        "people": len(people),
        "bots_excluded": sum(1 for p in people if p.is_bot),
        "identities_merged": len(merged),
        "merge_examples": [
            {"person": p.display_name, "emails": list(p.emails)} for p in merged[:10]
        ],
    }
