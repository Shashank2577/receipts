"""
The evidence pack: a self-contained Markdown review document for one scope.

This is the artefact that gets attached to an email or pasted into a review
meeting. It is deliberately plain text rather than a slide deck, because its job
is to survive scrutiny: every metric appears with its plain-English meaning, its
formula with real numbers, what was sampled and excluded, its assumptions, its
caveats, its strongest exemplar, and links to the underlying records.

A reader who disagrees with a number should be able to find, inside this one
document, either the arithmetic error or the assumption they disagree with.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

_SEVERITY_LABEL = {
    "critical": "Needs attention now",
    "warning": "Worth investigating",
    "info": "For awareness",
}

_TIER_NOTE = {
    "measured": "counted directly from records",
    "proxy": "derived from a stated convention",
    "inferred": "read from optional signals a tool may not leave",
}


def build_pack(report: dict[str, Any], scope_key: str) -> str:
    """Render the evidence pack for one scope as Markdown."""
    scope_report = report["scopes"].get(scope_key)
    if scope_report is None:
        available = ", ".join(sorted(report["scopes"])[:20])
        raise KeyError(f"unknown scope {scope_key!r}. Available include: {available}")

    scope = scope_report["scope"]
    facts = scope_report["facts"]
    lines: list[str] = []
    add = lines.append

    add(f"# Engineering evidence pack — {scope['label']}")
    add("")
    add(f"*{scope['level'].title()} scope · generated {report['generated_at'][:19]} UTC*")
    add("")
    add(
        "Every figure below is followed by the arithmetic that produced it, what was counted, "
        "what was deliberately left out, and links to the specific records it came from. "
        "Numbers you disagree with should be checkable here without this tool."
    )
    add("")

    # ------------------------------------------------------------------ summary
    add("## What was examined")
    add("")
    add("| | |")
    add("|---|---|")
    add(f"| Scope | {scope['label']} ({scope['level']}) |")
    if scope.get("repos"):
        add(f"| Repositories | {len(scope['repos'])}: {', '.join(scope['repos'][:8])}"
            f"{' …' if len(scope['repos']) > 8 else ''} |")
    add(f"| Period observed | {(scope.get('since') or '?')[:10]} to {(scope.get('until') or '?')[:10]}"
        f" ({facts.get('span_weeks', '?')} weeks) |")
    add(f"| Commits | {facts.get('commits', 0):,} (plus {facts.get('merge_commits', 0):,} merge commits, excluded) |")
    add(f"| Lines counted | {facts.get('lines_added', 0):,} added, {facts.get('lines_removed', 0):,} removed |")
    add(f"| Pull requests | {facts.get('pull_requests', 0):,} seen, {facts.get('merged_pull_requests', 0):,} merged, "
        f"{facts.get('reviews', 0):,} reviews recorded |")
    add(f"| Contributors | {facts.get('contributors', 0):,} (bots excluded) |")
    add("")

    # ---------------------------------------------------------------- headlines
    relevant = [h for h in report["headlines"] if h["scope_key"] == scope_key] or report["headlines"]
    if relevant:
        add("## Findings")
        add("")
        for headline in relevant:
            label = _SEVERITY_LABEL.get(headline["severity"], headline["severity"])
            add(f"### [{label}] {headline['title']}")
            add("")
            add(f"**{headline['value_display']}** — {headline['detail']}")
            add("")
            add(f"*What to do:* {headline['action']}")
            add("")
            add(f"*Evidence:* see `{headline['metric_id']}` below.")
            add("")

    # ------------------------------------------------------------------ metrics
    add("## Every metric, with its evidence")
    add("")
    families = report["glossary"]["families"]
    by_family: dict[str, list[dict[str, Any]]] = {}
    for metric in scope_report["metrics"]:
        by_family.setdefault(metric["family"], []).append(metric)

    for family_key, meta in families.items():
        metrics = by_family.get(family_key)
        if not metrics:
            continue
        add(f"### {meta['label']}")
        add("")
        add(f"*{meta['blurb']}*")
        add("")
        for metric in metrics:
            add(_render_metric(metric))

    # ---------------------------------------------------------------- integrity
    add("## Data quality and limits")
    add("")
    quality = report["data_quality"]
    add("**How to read the confidence labels**")
    add("")
    for level, text in quality["confidence_legend"].items():
        add(f"- **{level}** — {text}")
    add("")
    add("**Structural limits of this data**")
    add("")
    for limit in quality["structural_limits"]:
        add(f"- **{limit['title']}.** {limit['detail']}")
    add("")

    coverage = quality["coverage"]
    add("**Coverage of this run**")
    add("")
    add(f"- Repositories collected: {coverage['repos_collected']}, failed: {coverage['repos_failed']}")
    for label, key in (
        ("Pull request history truncated in", "pull_requests_truncated_in"),
        ("Structure scan did not run in", "structure_scan_missing_in"),
        ("No pipeline data in", "no_ci_data_in"),
        ("No review records at all in", "no_review_records_in"),
    ):
        names = coverage.get(key) or []
        if names:
            add(f"- {label}: {', '.join(names[:10])}{' …' if len(names) > 10 else ''}")
    add(
        f"- Lines excluded as generated, vendored or binary: "
        f"{coverage['total_lines_excluded_as_generated']:,}"
    )
    add("")

    exclusions = report["exclusions"]
    if exclusions["lines_by_reason"]:
        add("**What was excluded from line counts, and why**")
        add("")
        add("| Reason | File changes | Lines |")
        add("|---|---:|---:|")
        for reason, excluded_lines in sorted(
            exclusions["lines_by_reason"].items(), key=lambda kv: kv[1], reverse=True
        ):
            count = exclusions["by_reason"].get(reason, 0)
            add(f"| {reason} | {count:,} | {excluded_lines:,} |")
        add("")

    add("**Before circulating this**")
    add("")
    add(quality["governance_note"])
    add("")

    # ------------------------------------------------------------- provenance
    collection = report["collection"]
    add("## How this was collected")
    add("")
    add(f"- Started {collection['started_at'][:19]} UTC, took {collection['duration_seconds']}s")
    add(f"- {collection['graphql_calls']} GraphQL calls, {collection['rest_calls']} REST calls, "
        f"{collection['llm_calls']} language-model calls "
        f"(cost ${collection['llm_cost_usd']:.2f})")
    add(f"- Identity resolution: {collection['identity_resolution'].get('people', 0)} people, "
        f"{collection['identity_resolution'].get('identities_merged', 0)} merged from multiple "
        f"addresses, {collection['identity_resolution'].get('bots_excluded', 0)} bots excluded")
    add("- Repositories were read through bare mirror clones. Nothing was written to any source "
        "repository.")
    if collection.get("warnings"):
        add("")
        add("**Collection warnings**")
        add("")
        for warning in collection["warnings"][:20]:
            add(f"- {warning}")
    add("")
    thresholds = report["thresholds"]
    add("**Thresholds in force for this run**")
    add("")
    add(", ".join(f"`{k}={v}`" for k, v in sorted(thresholds.items())))
    add("")

    return "\n".join(lines)


def _render_metric(metric: dict[str, Any]) -> str:
    lines: list[str] = []
    add = lines.append

    add(f"#### {metric['label']}: **{metric['display']}**")
    add("")
    add(
        f"`{metric['id']}` · confidence **{metric['confidence']}** · "
        f"{metric['tier']} ({_TIER_NOTE.get(metric['tier'], '')})"
    )
    add("")
    add(f"**What this means.** {metric['plain_english']}")
    add("")
    add(f"**Why it matters.** {metric['why_it_matters']}")
    add("")
    add(f"**How to read it.** {metric['how_to_read']}")
    add("")
    add(f"**How it was calculated.** `{metric['formula']}`")
    add("")

    sample = metric["sample"]
    add(
        f"**Sample.** {sample['n']:,} of {sample['population']:,} {sample['unit']} "
        f"({sample['coverage_pct']}% coverage)."
    )
    if sample["excluded"]:
        add("")
        add("Excluded from this metric:")
        add("")
        for reason, count in sample["excluded"].items():
            add(f"- {reason}" + (f" — {count:,}" if count else ""))
    add("")

    if metric["assumptions"]:
        add("**Assumptions.**")
        add("")
        for assumption in metric["assumptions"]:
            add(f"- {assumption}")
        add("")

    if metric["caveats"]:
        add("**Caveats.**")
        add("")
        for caveat in metric["caveats"]:
            add(f"- {caveat}")
        add("")

    if metric["exemplars"]:
        add("**Strongest evidence.**")
        add("")
        for exemplar in metric["exemplars"]:
            source = exemplar["source"]
            link = f"[{source['ref']}]({source['url']})" if source.get("url") else f"`{source['ref']}`"
            weight = ""
            if exemplar.get("weight") is not None:
                weight = f" ({exemplar['weight']:,.0f} {exemplar['weight_unit']}"
                if exemplar.get("share_of_total_pct"):
                    weight += f", {exemplar['share_of_total_pct']}% of the total"
                weight += ")"
            add(f"{exemplar['rank']}. **{exemplar['headline']}**{weight}")
            add(f"   {exemplar['why_this_proves_it']}")
            add(f"   Record: {link} — {source['detail']}")
            add("")

    sources = metric.get("sources") or []
    if sources:
        add(f"**Underlying records ({len(sources)} shown).**")
        add("")
        for source in sources[:12]:
            link = f"[{source['ref']}]({source['url']})" if source.get("url") else f"`{source['ref']}`"
            repo = f"{source['repo']} " if source.get("repo") else ""
            add(f"- {repo}{link} — {source['detail']}")
        add("")
    elif metric.get("no_sources_reason"):
        add(f"**No underlying records.** {metric['no_sources_reason']}")
        add("")

    add("---")
    add("")
    return "\n".join(lines)


def write_pack(report: dict[str, Any], scope_key: str, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(build_pack(report, scope_key), encoding="utf-8")
    return out_path


def write_all_packs(report: dict[str, Any], out_dir: Path, levels: tuple[str, ...] = ("org", "project", "repo")) -> list[Path]:
    """Write one pack per scope at the requested levels.

    Person-level packs are excluded by default. They are trivially producible on
    request, but generating three hundred individual scorecards by default would
    make the sensitive use of this data the easy path, and it should not be.
    """
    written: list[Path] = []
    for key, scope_report in report["scopes"].items():
        level = scope_report["scope"]["level"]
        if level not in levels:
            continue
        safe = key.replace(":", "_").replace("/", "__")
        written.append(write_pack(report, key, out_dir / f"{safe}.md"))
    return written
