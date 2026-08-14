"""
Flat-file exports: CSV that a reviewer can open in a spreadsheet and re-add.

The design goal is auditability rather than convenience. `metrics.csv` carries one
row per metric per scope with its formula, inputs, sample and confidence, so an
auditor can recompute the arithmetic without this tool. `evidence.csv` carries one
row per cited record, so "show me the commits behind that number" is a filter
rather than a request.
"""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

METRIC_COLUMNS = (
    "scope_level",
    "scope_key",
    "scope_label",
    "metric_id",
    "metric_label",
    "value",
    "display",
    "unit",
    "direction",
    "family",
    "tier",
    "confidence",
    "formula",
    "inputs",
    "sample_n",
    "sample_population",
    "sample_unit",
    "sample_coverage_pct",
    "sample_excluded",
    "plain_english",
    "why_it_matters",
    "how_to_read",
    "assumptions",
    "caveats",
    "source_count",
    "top_exemplar",
)

EVIDENCE_COLUMNS = (
    "scope_key",
    "metric_id",
    "metric_label",
    "role",
    "rank",
    "kind",
    "repo",
    "ref",
    "url",
    "detail",
    "occurred_at",
    "weight",
    "weight_unit",
    "share_of_total_pct",
    "headline",
    "why_this_proves_it",
    "values",
)

CONTRIBUTOR_COLUMNS = (
    "scope_key",
    "person_key",
    "display_name",
    "emails",
    "github_login",
    "commits",
    "lines_changed",
)


def _write(path: Path, columns: Iterable[str], rows: Iterable[dict[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns), extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
            count += 1
    return count


def _flat(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return " | ".join(str(v) for v in value)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def metric_rows(report: dict[str, Any], scope_keys: Iterable[str] | None = None):
    scopes = report["scopes"]
    keys = list(scope_keys) if scope_keys is not None else list(scopes)
    for key in keys:
        scope_report = scopes.get(key)
        if scope_report is None:
            continue
        scope = scope_report["scope"]
        for metric in scope_report["metrics"]:
            sample = metric["sample"]
            exemplars = metric.get("exemplars") or []
            yield {
                "scope_level": scope["level"],
                "scope_key": scope["key"],
                "scope_label": scope["label"],
                "metric_id": metric["id"],
                "metric_label": metric["label"],
                "value": "" if metric["value"] is None else metric["value"],
                "display": metric["display"],
                "unit": metric["unit"],
                "direction": metric["direction"],
                "family": metric["family"],
                "tier": metric["tier"],
                "confidence": metric["confidence"],
                "formula": metric["formula"],
                "inputs": _flat(metric["inputs"]),
                "sample_n": sample["n"],
                "sample_population": sample["population"],
                "sample_unit": sample["unit"],
                "sample_coverage_pct": sample["coverage_pct"],
                "sample_excluded": _flat(sample["excluded"]),
                "plain_english": metric["plain_english"],
                "why_it_matters": metric["why_it_matters"],
                "how_to_read": metric["how_to_read"],
                "assumptions": _flat(metric["assumptions"]),
                "caveats": _flat(metric["caveats"]),
                "source_count": len(metric.get("sources") or []),
                "top_exemplar": exemplars[0]["headline"] if exemplars else "",
            }


def evidence_rows(report: dict[str, Any], scope_keys: Iterable[str] | None = None):
    scopes = report["scopes"]
    keys = list(scope_keys) if scope_keys is not None else list(scopes)
    for key in keys:
        scope_report = scopes.get(key)
        if scope_report is None:
            continue
        for metric in scope_report["metrics"]:
            for index, source in enumerate(metric.get("sources") or [], start=1):
                yield {
                    "scope_key": key,
                    "metric_id": metric["id"],
                    "metric_label": metric["label"],
                    "role": "source",
                    "rank": index,
                    "kind": source["kind"],
                    "repo": source.get("repo") or "",
                    "ref": source["ref"],
                    "url": source.get("url") or "",
                    "detail": source["detail"],
                    "occurred_at": source.get("occurred_at") or "",
                    "values": _flat(source.get("values")),
                }
            for exemplar in metric.get("exemplars") or []:
                source = exemplar["source"]
                yield {
                    "scope_key": key,
                    "metric_id": metric["id"],
                    "metric_label": metric["label"],
                    "role": "exemplar",
                    "rank": exemplar["rank"],
                    "kind": source["kind"],
                    "repo": source.get("repo") or "",
                    "ref": source["ref"],
                    "url": source.get("url") or "",
                    "detail": source["detail"],
                    "occurred_at": source.get("occurred_at") or "",
                    "weight": exemplar.get("weight") or "",
                    "weight_unit": exemplar.get("weight_unit") or "",
                    "share_of_total_pct": exemplar.get("share_of_total_pct") or "",
                    "headline": exemplar["headline"],
                    "why_this_proves_it": exemplar["why_this_proves_it"],
                    "values": _flat(source.get("values")),
                }


def contributor_rows(report: dict[str, Any]):
    people = {p["key"]: p for p in report["navigation"]["people"]}
    for key, scope_report in report["scopes"].items():
        for row in scope_report["facts"].get("top_contributors", []):
            person_key = f"person:{row['key']}"
            person_scope = report["scopes"].get(person_key, {})
            facts = person_scope.get("facts", {})
            yield {
                "scope_key": key,
                "person_key": row["key"],
                "display_name": row["name"],
                "emails": _flat(facts.get("emails")),
                "github_login": facts.get("github_login") or "",
                "commits": row["commits"],
                "lines_changed": row["lines"],
            }
        if key not in people:
            continue


def glossary_rows(report: dict[str, Any]):
    for definition in report["glossary"]["definitions"]:
        yield {
            "metric_id": definition["id"],
            "label": definition["label"],
            "family": definition["family_label"],
            "unit": definition["unit"],
            "tier": definition["tier"],
            "confidence": definition["confidence"],
            "direction": definition["direction"],
            "also_known_as": _flat(definition["also_known_as"]),
            "plain_english": definition["plain_english"],
            "why_it_matters": definition["why_it_matters"],
            "how_to_read": definition["how_to_read"],
            "formula": definition["formula"],
            "assumptions": _flat(definition["assumptions"]),
            "caveats": _flat(definition["caveats"]),
        }


GLOSSARY_COLUMNS = (
    "metric_id", "label", "family", "unit", "tier", "confidence", "direction",
    "also_known_as", "plain_english", "why_it_matters", "how_to_read", "formula",
    "assumptions", "caveats",
)


def write_csv_bundle(
    report: dict[str, Any], out_dir: Path, scope_keys: Iterable[str] | None = None
) -> dict[str, int]:
    """Write the full CSV bundle and return row counts per file."""
    keys = list(scope_keys) if scope_keys is not None else None
    written = {
        "metrics.csv": _write(out_dir / "metrics.csv", METRIC_COLUMNS, metric_rows(report, keys)),
        "evidence.csv": _write(
            out_dir / "evidence.csv", EVIDENCE_COLUMNS, evidence_rows(report, keys)
        ),
        "contributors.csv": _write(
            out_dir / "contributors.csv", CONTRIBUTOR_COLUMNS, contributor_rows(report)
        ),
        "glossary.csv": _write(out_dir / "glossary.csv", GLOSSARY_COLUMNS, glossary_rows(report)),
    }
    return written
