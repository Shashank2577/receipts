"""
Configuration loading, with working defaults baked in.

Everything here has a default that produces a correct run with no config files
at all, because a tool that needs a configuration workshop before it produces
its first number does not get used. Config files then let an organisation
override the parts that are genuinely local knowledge: which repositories form a
project, which git addresses are the same person, and which paths to ignore.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:  # pragma: no cover - trivial import guard
    import yaml
except ImportError:  # pragma: no cover
    yaml = None  # type: ignore[assignment]


#: Commit-metadata fingerprints for AI coding tools. Each entry is
#: (tool key, display label, regex), matched against the full commit message
#: including trailers, case-insensitively and in multiline mode.
#:
#: These patterns match on the **email address domain**, not the display name.
#: That is a correction learned the hard way: the display name in a real Claude
#: Code trailer carries the model, and it changes as models ship —
#:
#:     Co-Authored-By: Claude <noreply@anthropic.com>
#:     Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
#:     Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
#:
#: all occur in the same repository's history. A pattern requiring the address to
#: follow "Claude" immediately matched only the first form and silently missed 82%
#: of AI-traced commits. The domain does not drift, so that is what we anchor on.
#:
#: Patterns are anchored to the start of a line, because a trailer is a line of
#: its own. Without that anchor a commit message merely *discussing* Copilot or
#: Cursor would count as tool usage.
#:
#: They must also never match a human co-author trailer — pair-programming
#: trailers such as `Co-authored-by: someone <123+someone@users.noreply.github.com>`
#: are common and are not AI usage. `tests/test_config.py` asserts both directions.
DEFAULT_AI_SIGNATURES: tuple[tuple[str, str, str], ...] = (
    ("claude_code", "Claude Code",
     r"^\s*Co-Authored-By:[^<\n]*<[^>\n]*@anthropic\.com>"),
    ("claude_code", "Claude Code", r"Generated with \[?Claude Code\]?"),
    ("github_copilot", "GitHub Copilot",
     r"^\s*Co-Authored-By:[^<\n]*<[^>\n]*copilot[^>\n]*>"),
    ("github_copilot", "GitHub Copilot",
     r"^\s*Co-Authored-By:\s*(?:GitHub\s+)?Copilot\s*<"),
    ("github_copilot", "GitHub Copilot", r"\bcopilot[- ]?(?:generated|assisted|authored)\b"),
    ("cursor", "Cursor", r"^\s*Co-Authored-By:[^<\n]*<[^>\n]*cursor[^>\n]*>"),
    ("cursor", "Cursor", r"^\s*Co-Authored-By:\s*Cursor(?:\s+Agent)?\s*<"),
    ("cursor", "Cursor",
     r"\[cursor\]|\bcursor[- ]agent\b|\b(?:generated|written)\s+(?:by|with)\s+cursor\b"),
    ("aider", "Aider",
     r"^\s*Co-Authored-By:[^<\n]*<[^>\n]*aider[^>\n]*>|^\s*Co-Authored-By:\s*aider\s*<"),
    ("windsurf", "Windsurf",
     r"^\s*Co-Authored-By:[^<\n]*<[^>\n]*windsurf[^>\n]*>|\bwindsurf\b[^\n]*\b(?:generated|assisted)\b"),
    ("devin", "Devin",
     r"^\s*Co-Authored-By:[^<\n]*<[^>\n]*devin[^>\n]*>|\bdevin-ai(?:-integration)?\b"),
    ("codex", "OpenAI Codex",
     r"^\s*Co-Authored-By:[^<\n]*<[^>\n]*(?:@openai\.com|codex)[^>\n]*>"),
    ("gemini_cli", "Gemini CLI",
     r"^\s*Co-Authored-By:[^<\n]*<[^>\n]*gemini[^>\n]*>|Generated with Gemini(?: CLI)?"),
    ("custom_trailer", "Declared AI-Assisted trailer", r"^\s*AI-Assisted:\s*(\S+)"),
)

#: Files whose presence proves an AI tool was deliberately configured for a repo.
#: Unlike commit trailers these cannot be switched off without deleting them,
#: which makes them a useful independent check on a suspiciously low trace rate.
DEFAULT_AI_ARTIFACT_FILES: tuple[tuple[str, str], ...] = (
    ("claude_code", "CLAUDE.md"),
    ("claude_code", ".claude/settings.json"),
    ("claude_code", ".claude/settings.local.json"),
    ("cursor", ".cursorrules"),
    ("cursor", ".cursor/rules"),
    ("cursor", ".cursorignore"),
    ("github_copilot", ".github/copilot-instructions.md"),
    ("aider", ".aider.conf.yml"),
    ("aider", ".aiderignore"),
    ("windsurf", ".windsurfrules"),
    ("generic", "AGENTS.md"),
    ("generic", ".ai/config.yml"),
)

#: Conventional-commit prefixes mapped to the archetype they represent.
DEFAULT_ARCHETYPES: dict[str, str] = {
    "feat": "feature",
    "feature": "feature",
    "add": "feature",
    "fix": "fix",
    "bugfix": "fix",
    "hotfix": "fix",
    "patch": "fix",
    "refactor": "refactor",
    "perf": "refactor",
    "style": "chore",
    "chore": "chore",
    "build": "chore",
    "ci": "chore",
    "deps": "chore",
    "revert": "fix",
    "docs": "docs",
    "doc": "docs",
    "test": "test",
    "tests": "test",
}

#: Fallback keyword matching for teams that do not use conventional commits.
DEFAULT_ARCHETYPE_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("fix", r"\b(fix(e[sd])?|bug|issue|resolve[sd]?|correct(ed)?|repair|patch)\b"),
    ("feature", r"\b(add(ed|s)?|implement(ed|s)?|introduce[sd]?|new|support|create[sd]?|enable)\b"),
    ("refactor", r"\b(refactor(ed|ing)?|cleanup|clean up|simplif(y|ied)|rename[sd]?|extract|move[sd]?|tidy)\b"),
    ("test", r"\b(test(s|ing|ed)?|spec|coverage)\b"),
    ("docs", r"\b(docs?|documentation|readme|comment(s|ed)?|javadoc)\b"),
    ("chore", r"\b(bump|upgrade[sd]?|update dependenc|merge branch|version|release|lint|format)\b"),
)

#: Revert / remediation markers, for the change-failure-rate proxy.
DEFAULT_REMEDIATION_PATTERNS: tuple[str, ...] = (
    r"^revert\b",
    r'^revert\s+"',
    r"^(fix|hotfix)(\([^)]*\))?!?:",
    r"^hotfix\b",
    r"\brollback\b",
    r"\bemergency fix\b",
)


@dataclass(frozen=True, slots=True)
class Thresholds:
    """Every tunable number in one place, so a reader can see what was assumed."""

    rework_window_days: int = 21
    large_pr_lines: int = 400
    trivial_commit_lines: int = 5
    long_function_lines: int = 60
    duplicate_window_lines: int = 6
    stale_branch_days: int = 90
    stale_pr_days: int = 30
    newcomer_days: int = 90
    recent_activity_days: int = 90
    work_day_start_hour: int = 8
    work_day_end_hour: int = 19
    hotspot_top_n: int = 10

    def to_dict(self) -> dict[str, Any]:
        return {
            field_name: getattr(self, field_name) for field_name in self.__slots__  # type: ignore[attr-defined]
        }


@dataclass(frozen=True, slots=True)
class AiSignature:
    tool: str
    label: str
    pattern: re.Pattern[str]


@dataclass(slots=True)
class Config:
    """Resolved configuration for one run."""

    projects: dict[str, list[str]] = field(default_factory=dict)
    project_meta: dict[str, dict[str, Any]] = field(default_factory=dict)
    identities: dict[str, list[str]] = field(default_factory=dict)
    extra_path_excludes: list[str] = field(default_factory=list)
    protected_branches: list[str] = field(default_factory=lambda: ["main", "master", "develop"])
    thresholds: Thresholds = field(default_factory=Thresholds)
    ai_signatures: tuple[AiSignature, ...] = ()
    ai_artifact_files: tuple[tuple[str, str], ...] = DEFAULT_AI_ARTIFACT_FILES
    archetype_prefixes: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_ARCHETYPES))
    archetype_keywords: tuple[tuple[str, re.Pattern[str]], ...] = ()
    remediation_patterns: tuple[re.Pattern[str], ...] = ()
    licensed_seats: dict[str, list[str]] = field(default_factory=dict)
    sources: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.ai_signatures:
            self.ai_signatures = tuple(
                AiSignature(tool, label, re.compile(pattern, re.IGNORECASE | re.MULTILINE))
                for tool, label, pattern in DEFAULT_AI_SIGNATURES
            )
        if not self.archetype_keywords:
            self.archetype_keywords = tuple(
                (archetype, re.compile(pattern, re.IGNORECASE))
                for archetype, pattern in DEFAULT_ARCHETYPE_KEYWORDS
            )
        if not self.remediation_patterns:
            self.remediation_patterns = tuple(
                re.compile(pattern, re.IGNORECASE) for pattern in DEFAULT_REMEDIATION_PATTERNS
            )

    def tool_label(self, tool: str) -> str:
        for signature in self.ai_signatures:
            if signature.tool == tool:
                return signature.label
        return tool.replace("_", " ").title()

    def project_for_repo(self, repo: str) -> str | None:
        for name, repos in self.projects.items():
            if repo in repos:
                return name
        return None

    def provenance(self) -> dict[str, Any]:
        """What configuration was actually in force, for the evidence pack."""
        return {
            "config_files_read": list(self.sources),
            "projects_defined": len(self.projects),
            "identity_aliases_defined": len(self.identities),
            "extra_path_excludes": list(self.extra_path_excludes),
            "thresholds": self.thresholds.to_dict(),
            "ai_signature_count": len(self.ai_signatures),
            "ai_tools_watched": sorted({s.tool for s in self.ai_signatures}),
        }


def _read_yaml(path: Path) -> dict[str, Any]:
    if yaml is None:  # pragma: no cover
        raise RuntimeError("PyYAML is required to read configuration files")
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a mapping at the top level, got {type(data).__name__}")
    return data


def load_config(config_dir: Path | None = None) -> Config:
    """Load configuration from a directory, tolerating any missing file."""
    config = Config()
    if config_dir is None or not config_dir.exists():
        return config

    projects_path = config_dir / "projects.yaml"
    if projects_path.exists():
        raw = _read_yaml(projects_path)
        entries = raw.get("projects", raw)
        for name, value in entries.items():
            if isinstance(value, dict):
                config.projects[name] = list(value.get("repos", []))
                config.project_meta[name] = {
                    k: v for k, v in value.items() if k != "repos"
                }
            else:
                config.projects[name] = list(value or [])
        config.sources.append(str(projects_path))

    identities_path = config_dir / "identities.yaml"
    if identities_path.exists():
        raw = _read_yaml(identities_path)
        config.identities = {k: list(v or []) for k, v in (raw.get("identities", raw)).items()}
        config.sources.append(str(identities_path))

    path_rules_path = config_dir / "path_rules.yaml"
    if path_rules_path.exists():
        raw = _read_yaml(path_rules_path)
        config.extra_path_excludes = list(raw.get("exclude_patterns", []))
        config.sources.append(str(path_rules_path))

    thresholds_path = config_dir / "thresholds.yaml"
    if thresholds_path.exists():
        raw = _read_yaml(thresholds_path)
        known = set(Thresholds.__slots__)  # type: ignore[attr-defined]
        supplied = {k: v for k, v in raw.items() if k in known}
        unknown = sorted(set(raw) - known)
        if unknown:
            raise ValueError(f"{thresholds_path}: unknown threshold(s): {', '.join(unknown)}")
        config.thresholds = Thresholds(**supplied)
        config.sources.append(str(thresholds_path))

    signatures_path = config_dir / "ai_signatures.yaml"
    if signatures_path.exists():
        raw = _read_yaml(signatures_path)
        signatures = []
        for entry in raw.get("signatures", []):
            signatures.append(
                AiSignature(
                    tool=entry["tool"],
                    label=entry.get("label", entry["tool"]),
                    pattern=re.compile(entry["pattern"], re.IGNORECASE | re.MULTILINE),
                )
            )
        if signatures:
            config.ai_signatures = tuple(signatures)
        artifacts = [
            (entry["tool"], entry["path"]) for entry in raw.get("artifact_files", [])
        ]
        if artifacts:
            config.ai_artifact_files = tuple(artifacts)
        config.sources.append(str(signatures_path))

    seats_path = config_dir / "licensed_seats.yaml"
    if seats_path.exists():
        raw = _read_yaml(seats_path)
        config.licensed_seats = {k: list(v or []) for k, v in (raw.get("seats", raw)).items()}
        config.sources.append(str(seats_path))

    return config
