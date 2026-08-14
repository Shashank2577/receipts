"""
Tests for the command line.

`collect` is not exercised here — it needs network and a token, and is verified by running
it against real repositories. Everything downstream of a saved `report.json` is testable
offline, which is most of what a user actually runs day to day.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from factories import make_commit, make_pr

from receipts.cli import build_parser, main
from receipts.config import Config
from receipts.model import Branch, Dataset, Person, Project, RepoMeta
from receipts.pipeline import CollectionReport, RepoOutcome
from receipts.report import build_report


@pytest.fixture
def report_path(tmp_path):
    collection = CollectionReport(started_at=datetime(2026, 3, 10, tzinfo=timezone.utc))
    collection.finished_at = datetime(2026, 3, 10, 0, 1, tzinfo=timezone.utc)
    collection.outcomes = [RepoOutcome(repo="org/app", ok=True, seconds=8.0, commits=30)]
    dataset = Dataset(
        commits=tuple(make_commit(f"c{i}", day=(i % 28) + 1) for i in range(30)),
        pull_requests=tuple(make_pr(n, author="alice", reviewer="bob") for n in range(1, 5)),
        branches=(
            Branch(repo="org/app", name="main",
                   last_commit_at=datetime(2026, 3, 9, tzinfo=timezone.utc), is_default=True),
        ),
        repos=(RepoMeta(name="org/app", url="https://github.com/org/app", default_branch="main"),),
        people=(
            Person(key="alice", display_name="Alice Smith", emails=("alice@corp.example",),
                   names=("Alice Smith",), github_login="alice"),
        ),
        projects=(Project(name="Product", repos=("org/app",)),),
        collected_at=datetime(2026, 3, 10, tzinfo=timezone.utc),
    )
    report = build_report(dataset, Config(), collection, org_label="Test org")
    path = tmp_path / "report.json"
    path.write_text(json.dumps(report), encoding="utf-8")
    return path


def test_parser_requires_a_command():
    with pytest.raises(SystemExit):
        build_parser().parse_args([])


def test_collect_requires_a_target():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["collect"])


def test_repo_and_org_are_mutually_exclusive():
    with pytest.raises(SystemExit):
        build_parser().parse_args(["collect", "--repo", "a/b", "--org", "c"])


def test_repo_flag_is_repeatable():
    args = build_parser().parse_args(["collect", "--repo", "a/b", "--repo", "c/d"])
    assert args.repo == ["a/b", "c/d"]


def test_render_produces_every_artefact(report_path, tmp_path, capsys):
    out = tmp_path / "out"
    assert main(["render", "--report", str(report_path), "--out", str(out), "--packs"]) == 0
    assert (out / "dashboard.html").exists()
    assert (out / "report.json").exists()
    for name in ("metrics.csv", "evidence.csv", "contributors.csv", "glossary.csv"):
        assert (out / "csv" / name).exists(), f"{name} was not written"
    packs = list((out / "evidence-packs").glob("*.md"))
    assert packs


def test_render_per_project(report_path, tmp_path):
    out = tmp_path / "out"
    assert main(["render", "--report", str(report_path), "--out", str(out), "--per-project"]) == 0
    dashboards = list((out / "dashboards").glob("*.html"))
    assert any(p.name == "_all-projects.html" for p in dashboards)


def test_verify_prints_the_full_derivation(report_path, capsys):
    code = main([
        "verify", "--report", str(report_path),
        "--metric", "quality.rework_rate", "--scope", "repo:org/app",
    ])
    assert code == 0
    out = capsys.readouterr().out
    for heading in ("WHAT IT MEANS", "WHY IT MATTERS", "HOW TO READ IT", "ARITHMETIC",
                    "INPUTS", "SAMPLE", "ASSUMPTIONS", "CAVEATS"):
        assert heading in out, f"{heading} missing from verify output"


def test_verify_rejects_an_unknown_metric(report_path, capsys):
    assert main(["verify", "--report", str(report_path), "--metric", "nope.nope"]) == 1
    assert "unknown metric" in capsys.readouterr().err


def test_verify_rejects_an_unknown_scope(report_path, capsys):
    assert main([
        "verify", "--report", str(report_path), "--metric", "quality.rework_rate",
        "--scope", "repo:no/such",
    ]) == 1
    assert "unknown scope" in capsys.readouterr().err


@pytest.mark.parametrize("fmt,suffix", [("md", ".md"), ("json", ".json")])
def test_export_writes_a_single_file(report_path, tmp_path, fmt, suffix, capsys):
    out = tmp_path / f"scope{suffix}"
    code = main([
        "export", "--report", str(report_path), "--scope", "repo:org/app",
        "--format", fmt, "--out", str(out),
    ])
    assert code == 0
    assert out.exists() and out.stat().st_size > 500


def test_export_csv_writes_a_scoped_bundle(report_path, tmp_path):
    out = tmp_path / "csvs"
    assert main([
        "export", "--report", str(report_path), "--scope", "repo:org/app",
        "--format", "csv", "--out", str(out),
    ]) == 0
    assert (out / "metrics.csv").exists()


def test_export_lists_valid_scopes_when_given_a_bad_one(report_path, capsys):
    assert main(["export", "--report", str(report_path), "--scope", "nope"]) == 1
    err = capsys.readouterr().err
    assert "unknown scope" in err
    assert "org:all" in err, "the error should list what the user could have meant"


def test_glossary_text_output(capsys):
    assert main(["glossary"]) == 0
    out = capsys.readouterr().out
    assert "Rework rate" in out
    assert "churn" in out, "the jargon alias should be discoverable"


def test_glossary_json_output_is_parseable(capsys):
    assert main(["glossary", "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["definitions"]) >= 50


def test_glossary_can_be_filtered_by_family(capsys):
    assert main(["glossary", "--family", "ai"]) == 0
    out = capsys.readouterr().out
    assert "floor" in out.lower()
    assert "Bus factor" not in out


def test_glossary_rejects_an_unknown_family(capsys):
    assert main(["glossary", "--family", "nope"]) == 1
    assert "no such family" in capsys.readouterr().err


def test_a_missing_report_fails_with_a_clear_message(tmp_path):
    with pytest.raises(SystemExit, match="report not found"):
        main(["render", "--report", str(tmp_path / "absent.json")])


def test_a_bad_split_date_is_rejected_before_any_work_happens():
    from receipts.cli import _parse_date

    with pytest.raises(SystemExit, match="could not read date"):
        _parse_date("not-a-date")
    assert _parse_date("2026-01-01").tzinfo is not None
    assert _parse_date(None) is None
