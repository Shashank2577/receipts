"""
Tests for the export layer.

The exports are what leaves the building: a reviewer gets a CSV or a Markdown
pack, not access to this tool. So these tests check that the evidence survives
the trip — every metric row carries its formula and sample, every cited record
becomes a row with its link, and the dashboard bundle is genuinely
self-contained.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone

import pytest
from factories import make_commit, make_pr

from receipts.config import Config
from receipts.export import bundle, pack, tables
from receipts.model import Branch, Dataset, Person, Project, RepoMeta
from receipts.pipeline import CollectionReport, RepoOutcome
from receipts.report import build_report


@pytest.fixture
def report() -> dict:
    collection = CollectionReport(started_at=datetime(2026, 3, 10, tzinfo=timezone.utc))
    collection.finished_at = datetime(2026, 3, 10, 0, 1, tzinfo=timezone.utc)
    collection.outcomes = [RepoOutcome(repo="org/app", ok=True, seconds=9.0, commits=30)]
    dataset = Dataset(
        commits=tuple(
            make_commit(f"c{i}", day=(i % 28) + 1, added=100, test_added=10 if i % 3 else 0,
                        ai=("claude_code",) if i % 4 == 0 else ())
            for i in range(30)
        ),
        pull_requests=tuple(make_pr(n, reviewer="bob", author="alice") for n in range(1, 6)),
        branches=(
            Branch(repo="org/app", name="main",
                   last_commit_at=datetime(2026, 3, 9, tzinfo=timezone.utc), is_default=True),
            Branch(repo="org/app", name="dead",
                   last_commit_at=datetime(2024, 1, 1, tzinfo=timezone.utc)),
        ),
        repos=(RepoMeta(name="org/app", url="https://github.com/org/app", default_branch="main"),),
        people=(
            Person(key="alice", display_name="Alice Smith", emails=("alice@corp.example",),
                   names=("Alice Smith",), github_login="alice"),
        ),
        projects=(Project(name="Product", repos=("org/app",)),),
        collected_at=datetime(2026, 3, 10, tzinfo=timezone.utc),
    )
    return build_report(dataset, Config(), collection, org_label="Test org")


# --------------------------------------------------------------------------- #
# CSV
# --------------------------------------------------------------------------- #


def read_csv(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text)))


def test_metrics_csv_carries_the_full_citation(report, tmp_path):
    tables.write_csv_bundle(report, tmp_path)
    rows = read_csv((tmp_path / "metrics.csv").read_text(encoding="utf-8"))
    assert rows
    for row in rows:
        assert row["metric_id"] and row["scope_key"]
        assert row["formula"], f"{row['metric_id']} exported with no formula"
        assert row["inputs"], f"{row['metric_id']} exported with no inputs"
        assert row["plain_english"], f"{row['metric_id']} exported with no explanation"
        assert row["confidence"] in ("high", "medium", "low")
        assert row["tier"] in ("measured", "proxy", "inferred")
        assert row["sample_n"] != ""


def test_metrics_csv_covers_every_scope_and_metric(report, tmp_path):
    tables.write_csv_bundle(report, tmp_path)
    rows = read_csv((tmp_path / "metrics.csv").read_text(encoding="utf-8"))
    expected = sum(len(s["metrics"]) for s in report["scopes"].values())
    assert len(rows) == expected


def test_evidence_csv_makes_every_record_a_row(report, tmp_path):
    tables.write_csv_bundle(report, tmp_path)
    rows = read_csv((tmp_path / "evidence.csv").read_text(encoding="utf-8"))
    assert rows
    roles = {row["role"] for row in rows}
    assert roles == {"source", "exemplar"}
    for row in rows:
        assert row["metric_id"] and row["ref"] and row["detail"]
    exemplars = [r for r in rows if r["role"] == "exemplar"]
    assert all(r["why_this_proves_it"] for r in exemplars), (
        "an exemplar must export the reason it counts as evidence"
    )


def test_evidence_csv_preserves_links_for_linkable_records(report, tmp_path):
    tables.write_csv_bundle(report, tmp_path)
    rows = read_csv((tmp_path / "evidence.csv").read_text(encoding="utf-8"))
    linkable = [r for r in rows if r["kind"] in ("commit", "pull_request", "file", "branch")]
    assert linkable
    assert all(r["url"].startswith("http") for r in linkable)


def test_glossary_csv_is_a_standalone_reference(report, tmp_path):
    tables.write_csv_bundle(report, tmp_path)
    rows = read_csv((tmp_path / "glossary.csv").read_text(encoding="utf-8"))
    assert len(rows) >= 50
    for row in rows:
        assert row["plain_english"] and row["why_it_matters"] and row["how_to_read"]


def test_csv_can_be_scoped_to_one_level(report, tmp_path):
    tables.write_csv_bundle(report, tmp_path, scope_keys=["repo:org/app"])
    rows = read_csv((tmp_path / "metrics.csv").read_text(encoding="utf-8"))
    assert {row["scope_key"] for row in rows} == {"repo:org/app"}


def test_csv_survives_content_that_would_break_a_naive_writer(report, tmp_path):
    """Commit subjects contain commas, quotes and newlines."""
    scope = report["scopes"]["repo:org/app"]
    scope["metrics"][0]["sources"][0]["detail"] = 'has "quotes", a comma\nand a newline'
    tables.write_csv_bundle(report, tmp_path)
    rows = read_csv((tmp_path / "evidence.csv").read_text(encoding="utf-8"))
    assert any("newline" in row["detail"] for row in rows)


# --------------------------------------------------------------------------- #
# Markdown evidence pack
# --------------------------------------------------------------------------- #


def test_pack_includes_every_metric_with_its_evidence(report):
    text = pack.build_pack(report, "repo:org/app")
    metrics = report["scopes"]["repo:org/app"]["metrics"]
    for metric in metrics:
        assert metric["label"] in text, f"{metric['id']} missing from the pack"
        assert metric["id"] in text
    for heading in ("What this means", "Why it matters", "How to read it",
                    "How it was calculated", "Sample"):
        assert heading in text


def test_pack_states_the_limits_and_the_governance_warning(report):
    text = pack.build_pack(report, "org:all")
    assert "Data quality and limits" in text
    assert "How to read the confidence labels" in text
    assert "Before circulating this" in text
    assert "floor, not a measurement" in text
    assert "bare mirror clones" in text, "the read-only guarantee should be recorded"


def test_pack_reports_zero_model_cost(report):
    text = pack.build_pack(report, "org:all")
    assert "0 language-model calls" in text
    assert "$0.00" in text


def test_pack_rejects_an_unknown_scope(report):
    with pytest.raises(KeyError, match="unknown scope"):
        pack.build_pack(report, "repo:does/not-exist")


def test_pack_writes_one_file_per_scope_but_not_per_person(report, tmp_path):
    written = pack.write_all_packs(report, tmp_path)
    names = {p.name for p in written}
    assert "org_all.md" in names
    assert any(n.startswith("repo_") for n in names)
    assert not any(n.startswith("person_") for n in names), (
        "individual scorecards must not be the default export"
    )


def test_pack_can_be_written_for_a_person_when_explicitly_asked(report, tmp_path):
    key = next(k for k in report["scopes"] if k.startswith("person:"))
    out = pack.write_pack(report, key, tmp_path / "person.md")
    assert out.exists()
    assert len(out.read_text(encoding="utf-8")) > 1000


# --------------------------------------------------------------------------- #
# Dashboard bundle
# --------------------------------------------------------------------------- #


def test_dashboard_is_a_single_self_contained_file(report, tmp_path):
    out = bundle.build_dashboard(report, tmp_path / "dashboard.html")
    html = out.read_text(encoding="utf-8")
    assert html.startswith("<!DOCTYPE html>")
    assert "<style>" in html and "REPORT" in html
    # No external references at all: it must render offline and behind a strict
    # content policy.
    for forbidden in ("<link rel=\"stylesheet\"", "src=\"http", "href=\"http://cdn",
                      "cdnjs", "googleapis", "unpkg", "jsdelivr"):
        assert forbidden not in html, f"dashboard references something external: {forbidden}"
    assert "__REPORT__" not in html and "__STYLES__" not in html


def test_dashboard_payload_is_valid_json_and_script_safe(report, tmp_path):
    out = bundle.build_dashboard(report, tmp_path / "dashboard.html")
    html = out.read_text(encoding="utf-8")
    start = html.index('<script id="report-data" type="application/json">') + len(
        '<script id="report-data" type="application/json">'
    )
    end = html.index("</script>", start)
    payload = html[start:end]
    assert "</script" not in payload, "payload could terminate its own script tag"
    parsed = json.loads(payload.replace("\\u003c", "<").replace("\\u003e", ">"))
    assert parsed["root_scope"] == "org:all"
    assert parsed["scopes"]


def test_a_commit_message_containing_a_script_tag_cannot_break_the_page(report, tmp_path):
    scope = report["scopes"]["repo:org/app"]
    scope["metrics"][0]["sources"][0]["detail"] = "</script><script>alert(1)</script>"
    out = bundle.build_dashboard(report, tmp_path / "dashboard.html")
    html = out.read_text(encoding="utf-8")
    # Exactly the script tags the template defines, and no injected extra.
    assert html.count("</script>") == 3, "an injected script tag escaped the JSON block"
    assert "alert(1)" not in html or "\\u003cscript\\u003ealert(1)" in html


def test_pruning_keeps_the_report_complete_and_records_what_it_dropped(report, tmp_path):
    pruned, dropped = bundle.prune_for_dashboard(report)
    original_sources = sum(
        len(m["sources"]) for s in report["scopes"].values() for m in s["metrics"]
    )
    pruned_sources = sum(
        len(m["sources"]) for s in pruned["scopes"].values() for m in s["metrics"]
    )
    assert pruned_sources <= original_sources
    assert pruned["dashboard_pruning"]["note"]
    # The source report is untouched, so exports and `verify` still see everything.
    assert sum(len(m["sources"]) for s in report["scopes"].values()
               for m in s["metrics"]) == original_sources


def test_pruning_strips_prose_that_the_glossary_already_carries(report):
    pruned, _ = bundle.prune_for_dashboard(report)
    metric = pruned["scopes"]["repo:org/app"]["metrics"][0]
    assert "plain_english" not in metric, "duplicated prose was not deduplicated"
    definition = next(
        d for d in pruned["glossary"]["definitions"] if d["id"] == metric["id"]
    )
    assert definition["plain_english"], "the glossary must still hold the prose"


def test_pruning_is_smaller_for_person_scopes(report):
    pruned, _ = bundle.prune_for_dashboard(report)
    person_key = next(k for k in pruned["scopes"] if k.startswith("person:"))
    person_max = max(
        len(m["sources"]) for m in pruned["scopes"][person_key]["metrics"]
    )
    assert person_max <= bundle.PERSON_SOURCE_CAP


def test_bundle_fails_loudly_if_the_template_is_missing_a_placeholder(report, tmp_path, monkeypatch):
    monkeypatch.setattr(bundle, "_read", lambda name: "<html>no placeholders</html>")
    with pytest.raises(bundle.BundleError, match="missing the"):
        bundle.build_dashboard(report, tmp_path / "x.html")


# --------------------------------------------------------------------------- #
# Per-project bundling (how this scales past one file)
# --------------------------------------------------------------------------- #


def test_subset_report_keeps_only_the_named_scopes(report):
    subset = bundle.subset_report(report, ["org:all", "project:Product"], "project:Product", "P")
    assert set(subset["scopes"]) == {"org:all", "project:Product"}
    assert subset["root_scope"] == "project:Product"
    assert subset["org_label"] == "P"
    # Dangling references must be pruned, or the navigation would offer dead links.
    assert all(c in subset["scopes"] for s in subset["scopes"].values() for c in s["children"])
    assert all(h["scope_key"] in subset["scopes"] for h in subset["headlines"])
    for project in subset["navigation"]["projects"]:
        assert all(r["key"] in subset["scopes"] for r in project["repos"])


def test_subset_report_does_not_mutate_the_original(report):
    before = set(report["scopes"])
    bundle.subset_report(report, ["org:all"], "org:all", "X")
    assert set(report["scopes"]) == before


def test_per_project_writes_one_file_per_project_plus_a_rollup(report, tmp_path):
    written = bundle.build_project_dashboards(report, tmp_path)
    names = {p.name for p in written}
    assert "_all-projects.html" in names
    assert "product.html" in names
    assert all(p.stat().st_size > 5000 for p in written)


def test_the_rollup_is_smaller_than_a_full_bundle(report, tmp_path):
    written = bundle.build_project_dashboards(report, tmp_path)
    rollup = next(p for p in written if p.name == "_all-projects.html")
    full = bundle.build_dashboard(report, tmp_path / "full.html")
    assert rollup.stat().st_size < full.stat().st_size, (
        "the roll-up should carry only org and project scopes"
    )


def test_each_project_dashboard_includes_its_own_repositories(report, tmp_path):
    written = bundle.build_project_dashboards(report, tmp_path)
    product = next(p for p in written if p.name == "product.html")
    html = product.read_text(encoding="utf-8")
    assert "repo:org/app" in html
