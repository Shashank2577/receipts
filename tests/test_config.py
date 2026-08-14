"""
Tests for configuration loading.

Two properties matter: a run with no configuration at all must work correctly, and a
configuration mistake must fail loudly rather than silently changing a number in a
leadership report.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from receipts.config import Config, Thresholds, load_config


def write(dir_path: Path, name: str, text: str) -> None:
    (dir_path / name).write_text(text, encoding="utf-8")


def test_defaults_work_with_no_configuration_at_all():
    config = Config()
    assert config.ai_signatures, "AI signatures must have built-in defaults"
    assert config.remediation_patterns
    assert config.archetype_keywords
    assert config.thresholds.rework_window_days == 21
    assert config.projects == {}


def test_missing_config_directory_is_not_an_error(tmp_path):
    config = load_config(tmp_path / "does-not-exist")
    assert config.sources == []
    assert config.thresholds.rework_window_days == 21


def test_projects_can_be_a_plain_list_or_a_mapping(tmp_path):
    write(tmp_path, "projects.yaml", """
projects:
  Simple:
    - org/a
    - org/b
  Detailed:
    description: A described project.
    owner: Some group
    repos:
      - org/c
""")
    config = load_config(tmp_path)
    assert config.projects["Simple"] == ["org/a", "org/b"]
    assert config.projects["Detailed"] == ["org/c"]
    assert config.project_meta["Detailed"]["owner"] == "Some group"
    assert str(tmp_path / "projects.yaml") in config.sources


def test_project_for_repo_lookup(tmp_path):
    write(tmp_path, "projects.yaml", "projects:\n  P:\n    - org/a\n")
    config = load_config(tmp_path)
    assert config.project_for_repo("org/a") == "P"
    assert config.project_for_repo("org/unknown") is None


def test_thresholds_are_overridable(tmp_path):
    write(tmp_path, "thresholds.yaml", "rework_window_days: 14\nlarge_pr_lines: 250\n")
    config = load_config(tmp_path)
    assert config.thresholds.rework_window_days == 14
    assert config.thresholds.large_pr_lines == 250
    assert config.thresholds.stale_branch_days == 90, "unspecified thresholds keep defaults"


def test_an_unknown_threshold_is_rejected_rather_than_ignored(tmp_path):
    """A typo must not silently leave the default in place."""
    write(tmp_path, "thresholds.yaml", "rework_windwo_days: 14\n")
    with pytest.raises(ValueError, match="unknown threshold"):
        load_config(tmp_path)


def test_custom_ai_signatures_replace_the_defaults(tmp_path):
    write(tmp_path, "ai_signatures.yaml", """
signatures:
  - tool: internal
    label: Internal assistant
    pattern: 'Co-Authored-By:\\s*Bot <bot@corp\\.com>'
artifact_files:
  - tool: internal
    path: .internal/config.yml
""")
    config = load_config(tmp_path)
    assert len(config.ai_signatures) == 1
    assert config.ai_signatures[0].tool == "internal"
    assert config.tool_label("internal") == "Internal assistant"
    assert config.ai_artifact_files == (("internal", ".internal/config.yml"),)


def test_signature_patterns_are_compiled_case_insensitively(tmp_path):
    write(tmp_path, "ai_signatures.yaml", """
signatures:
  - tool: t
    pattern: 'ai-generated'
""")
    config = load_config(tmp_path)
    assert config.ai_signatures[0].pattern.search("AI-GENERATED change")


def test_identities_and_path_rules_load(tmp_path):
    write(tmp_path, "identities.yaml", "identities:\n  Ash Hughes:\n    - ash@corp.com\n")
    write(tmp_path, "path_rules.yaml", "exclude_patterns:\n  - '^legacy/'\n")
    config = load_config(tmp_path)
    assert config.identities == {"Ash Hughes": ["ash@corp.com"]}
    assert config.extra_path_excludes == ["^legacy/"]


def test_licensed_seats_load_for_comparing_against_adoption(tmp_path):
    write(tmp_path, "licensed_seats.yaml", "seats:\n  cursor:\n    - alice@corp.com\n")
    config = load_config(tmp_path)
    assert config.licensed_seats == {"cursor": ["alice@corp.com"]}


def test_a_non_mapping_config_file_is_rejected(tmp_path):
    write(tmp_path, "projects.yaml", "- just\n- a\n- list\n")
    with pytest.raises(ValueError, match="expected a mapping"):
        load_config(tmp_path)


def test_tool_label_falls_back_to_a_readable_name():
    assert Config().tool_label("github_copilot") == "GitHub Copilot"
    assert Config().tool_label("something_new") == "Something New"


def test_provenance_records_what_was_actually_in_force(tmp_path):
    write(tmp_path, "projects.yaml", "projects:\n  P:\n    - org/a\n")
    write(tmp_path, "thresholds.yaml", "rework_window_days: 30\n")
    config = load_config(tmp_path)
    provenance = config.provenance()
    assert provenance["projects_defined"] == 1
    assert provenance["thresholds"]["rework_window_days"] == 30
    assert len(provenance["config_files_read"]) == 2
    assert provenance["ai_tools_watched"], "the provenance should list which tools were watched"


def test_thresholds_serialise_completely():
    payload = Thresholds().to_dict()
    for key in ("rework_window_days", "large_pr_lines", "stale_branch_days",
                "work_day_start_hour", "hotspot_top_n"):
        assert key in payload


# Trailer variants observed in real repository history. Kept verbatim, because the
# first version of this pattern set matched only the first Claude form and silently
# missed 82% of AI-traced commits — the display name carries the model, and it drifts.
REAL_CLAUDE_TRAILERS = (
    "Co-Authored-By: Claude <noreply@anthropic.com>",
    "Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>",
    "Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>",
    "Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>",
    "Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>",
    "Co-authored-by: claude opus 4.8 <noreply@anthropic.com>",
)

# Real human pair-programming trailers. These must never count as AI usage.
REAL_HUMAN_TRAILERS = (
    "Co-authored-by: abdulkhan-tz <221300733+abdulkhan-tz@users.noreply.github.com>",
    "Co-authored-by: karanpargaien-tz <161059203+karanpargaien-tz@users.noreply.github.com>",
    "Co-authored-by: shashanksaxena-tz <231244063+shashanksaxena-tz@users.noreply.github.com>",
    "Co-Authored-By: Claude Dupont <claude.dupont@somecorp.example>",
)


@pytest.mark.parametrize("trailer", REAL_CLAUDE_TRAILERS)
def test_every_real_claude_trailer_variant_is_detected(trailer: str):
    """Regression test for the model-name-in-display-name bug."""
    message = f"feat: add the thing\n\nSome body text.\n\n{trailer}\n"
    matched = {s.tool for s in Config().ai_signatures if s.pattern.search(message)}
    assert "claude_code" in matched, f"missed a real trailer: {trailer!r}"


@pytest.mark.parametrize("trailer", REAL_HUMAN_TRAILERS)
def test_human_co_author_trailers_are_not_counted_as_ai(trailer: str):
    """A pair-programming trailer is not AI usage, and one of these is a person named Claude."""
    message = f"fix: correct the rounding\n\n{trailer}\n"
    matched = {s.tool for s in Config().ai_signatures if s.pattern.search(message)}
    assert not matched, f"{trailer!r} was falsely detected as {matched}"


def test_real_copilot_trailer_is_detected():
    message = (
        "chore: apply suggestion\n\n"
        "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>\n"
    )
    matched = {s.tool for s in Config().ai_signatures if s.pattern.search(message)}
    assert "github_copilot" in matched


def test_a_trailer_must_be_on_its_own_line():
    """Discussing a tool in prose is not evidence of using it."""
    for message in (
        "docs: explain that we use Co-Authored-By: Claude <noreply@anthropic.com> trailers",
        "feat: add a setting to disable the Co-Authored-By: Copilot <x@copilot.com> trailer",
    ):
        matched = {s.tool for s in Config().ai_signatures if s.pattern.search(message)}
        assert not matched, f"prose mention counted as usage: {matched}"


@pytest.mark.parametrize(
    "message,expected_tool",
    [
        ("fix: thing\n\nCo-Authored-By: Claude <noreply@anthropic.com>", "claude_code"),
        ("feat: thing\n\n🤖 Generated with Claude Code", "claude_code"),
        ("chore: x\n\nCo-Authored-By: Copilot <copilot@github.com>", "github_copilot"),
        ("feat: y [cursor]", "cursor"),
        ("fix: z\n\nAI-Assisted: internal-tool", "custom_trailer"),
    ],
)
def test_built_in_signatures_match_real_trailers(message: str, expected_tool: str):
    config = Config()
    matched = {s.tool for s in config.ai_signatures if s.pattern.search(message)}
    assert expected_tool in matched, f"no signature matched: {matched}"


def test_ordinary_commit_messages_do_not_match_any_signature():
    config = Config()
    for message in (
        "fix: correct the invoice rounding",
        "feat: add cursor position tracking to the editor",
        "refactor: extract the copilot seat billing helper",
    ):
        matched = [s.tool for s in config.ai_signatures if s.pattern.search(message)]
        assert not matched, f"{message!r} falsely matched {matched}"
