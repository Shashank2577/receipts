"""
Dashboard bundling: one self-contained HTML file.

Everything is inlined — stylesheet, script, and the report itself. No CDN, no
sibling files, no build step. That is a requirement rather than a preference:
this file gets emailed, dropped into a shared drive, and opened from a laptop on
a plane, and it has to render identically every time. A CDN reference would also
fail under the content policies common on corporate networks.

The report is embedded in a `<script type="application/json">` block rather than
as a JavaScript literal, so no amount of unusual content in a commit message —
`</script>`, a lone surrogate, a quote — can break out of it and corrupt the page.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

#: Dashboard assets live inside the package so they travel in the wheel. A
#: checkout that still keeps them in dashboard/src is supported as a fallback, so
#: editing them during development does not require a reinstall.
_PACKAGED = Path(__file__).resolve().parent.parent / "dashboard"
_CHECKOUT = Path(__file__).resolve().parent.parent.parent / "dashboard" / "src"
SRC_DIR = _CHECKOUT if (_CHECKOUT / "app.js").exists() else _PACKAGED


class BundleError(RuntimeError):
    pass


def _read(name: str) -> str:
    path = SRC_DIR / name
    if not path.exists():
        raise BundleError(
            f"dashboard source {path} is missing. The dashboard/src directory must sit alongside "
            "the receipts package."
        )
    return path.read_text(encoding="utf-8")


def _safe_json(payload: dict[str, Any]) -> str:
    """Serialise the report so it cannot terminate the surrounding script tag.

    `</script>` inside a commit message would otherwise end the block early and
    leave the page half-parsed. Escaping the `<` characters is enough, and keeps
    the payload valid JSON.
    """
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return text.replace("<", "\\u003c").replace(">", "\\u003e")


#: How many cited records to embed per metric in the dashboard. The full set
#: always stays in report.json and evidence.csv, which is what an auditor uses.
SOURCE_CAP = 12
EXEMPLAR_CAP = 5

#: Person scopes are the bulk of the payload — one per contributor, each with a
#: full metric set. They are kept browsable but carry fewer embedded records,
#: because a per-person deep audit is a `verify` or CSV job rather than a
#: click-through one. On a 300-repository run this is the difference between a
#: shareable file and an unopenable one.
PERSON_SOURCE_CAP = 2
PERSON_EXEMPLAR_CAP = 1
PERSON_SERIES_MIN_COMMITS = 25

#: Beyond this the browser starts to struggle and email will reject it.
SIZE_WARN_MB = 45


def prune_for_dashboard(report: dict[str, Any]) -> tuple[dict[str, Any], dict[str, int]]:
    """Trim the embedded evidence to what a browser can hold.

    Returns the pruned report plus a count of what was dropped, which the
    dashboard displays so a reader is never misled into thinking they are seeing
    the complete record set. Nothing is removed from `report.json` itself.
    """
    # Structural copy rather than deepcopy. Only the containers this function
    # rewrites are rebuilt; the source and exemplar dictionaries inside are shared
    # with the original, because they are never mutated here. deepcopy duplicated
    # every one of them and measurably doubled peak memory at the moment the
    # dashboard was written.
    dropped = {"sources": 0, "exemplars": 0, "series": 0, "prose_fields": 0}
    pruned = dict(report)
    pruned["scopes"] = {
        key: {**scope, "metrics": [dict(m) for m in scope["metrics"]]}
        for key, scope in report["scopes"].items()
    }

    # The prose on a metric is identical in every scope — it comes from the
    # glossary, which the page already carries in full. Repeating it across
    # 54 metrics x N scopes is the single largest source of payload bloat, so it
    # is stripped here and rehydrated by the dashboard from the glossary. Only
    # scope-specific caveats, added at computation time, are kept inline.
    definitions = {d["id"]: d for d in report["glossary"]["definitions"]}
    shared_fields = ("plain_english", "why_it_matters", "how_to_read", "family", "direction",
                     "unit", "tier", "label")

    for scope in pruned["scopes"].values():
        for metric in scope["metrics"]:
            definition = definitions.get(metric["id"])
            if definition is None:
                continue
            for field in shared_fields:
                if field in metric and metric[field] == definition.get(field):
                    del metric[field]
                    dropped["prose_fields"] += 1
            base_assumptions = set(definition.get("assumptions") or ())
            base_caveats = set(definition.get("caveats") or ())
            metric["assumptions"] = [
                a for a in (metric.get("assumptions") or []) if a not in base_assumptions
            ]
            metric["caveats"] = [
                c for c in (metric.get("caveats") or []) if c not in base_caveats
            ]

    for scope in pruned["scopes"].values():
        is_person = scope["scope"]["level"] == "person"
        source_cap = PERSON_SOURCE_CAP if is_person else SOURCE_CAP
        exemplar_cap = PERSON_EXEMPLAR_CAP if is_person else EXEMPLAR_CAP

        for metric in scope["metrics"]:
            sources = metric.get("sources") or []
            if len(sources) > source_cap:
                dropped["sources"] += len(sources) - source_cap
                metric["sources"] = sources[:source_cap]
                metric["sources_truncated_from"] = len(sources)
            exemplars = metric.get("exemplars") or []
            if len(exemplars) > exemplar_cap:
                dropped["exemplars"] += len(exemplars) - exemplar_cap
                metric["exemplars"] = exemplars[:exemplar_cap]

        if is_person and scope["facts"].get("commits", 0) < PERSON_SERIES_MIN_COMMITS:
            if scope.get("series"):
                dropped["series"] += len(scope["series"])
            scope["series"] = []
            scope["heatmap"] = {}

    pruned["dashboard_pruning"] = {
        **dropped,
        "source_cap": SOURCE_CAP,
        "person_source_cap": PERSON_SOURCE_CAP,
        "note": (
            "The dashboard embeds a capped number of cited records per metric so the file stays "
            "openable. The complete set — every source behind every number — is in report.json "
            "and csv/evidence.csv, and `receipts verify` prints all of them."
        ),
    }
    return pruned, dropped


def build_dashboard(report: dict[str, Any], out_path: Path, prune: bool = True) -> Path:
    """Write the single-file dashboard."""
    template = _read("index.html")
    styles = _read("styles.css")
    app = _read("app.js")
    if prune:
        report, _ = prune_for_dashboard(report)

    label = report.get("org_label") or "Engineering intelligence"
    title = f"{label} — engineering intelligence"

    # Substituted with a function so a `\g` or `\1` occurring in the payload is
    # never interpreted as a regex backreference.
    html = template
    for token, value in (
        ("__TITLE__", _escape_html(title)),
        ("__STYLES__", styles),
        ("__APP__", app),
        ("__REPORT__", _safe_json(report)),
    ):
        if token not in html:
            raise BundleError(f"dashboard template is missing the {token} placeholder")
        html = html.replace(token, value, 1)

    leftover = re.findall(r"__[A-Z]+__", html)
    if leftover:
        raise BundleError(f"dashboard template has unfilled placeholders: {sorted(set(leftover))}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")

    size_mb = out_path.stat().st_size / 1_048_576
    if size_mb > SIZE_WARN_MB:
        import warnings

        warnings.warn(
            f"{out_path.name} is {size_mb:.0f} MB, which browsers handle poorly and mail systems "
            "reject. For a run this large, produce one dashboard per project "
            "(--repo for that project's repositories) or shorten the window with --since.",
            stacklevel=2,
        )
    return out_path


def subset_report(
    report: dict[str, Any], scope_keys: list[str], root: str, label: str
) -> dict[str, Any]:
    """Build a report containing only the named scopes.

    This is how the system scales past what one file can hold. At 25 projects and
    300 repositories a single bundle would be hundreds of megabytes and unopenable,
    so `--per-project` produces one dashboard per project plus a small org-level
    roll-up. Each file is complete for its own scope, and the full `report.json`
    remains the single source of truth behind all of them.
    """
    import copy

    keep = set(scope_keys)
    subset = copy.deepcopy(report)
    subset["scopes"] = {k: v for k, v in report["scopes"].items() if k in keep}
    subset["root_scope"] = root
    subset["org_label"] = label

    for scope in subset["scopes"].values():
        scope["children"] = [c for c in scope.get("children", []) if c in keep]

    subset["headlines"] = [h for h in report["headlines"] if h["scope_key"] in keep]
    subset["navigation"] = {
        "projects": [
            {
                "key": p["key"],
                "label": p["label"],
                "repos": [r for r in p["repos"] if r["key"] in keep],
            }
            for p in report["navigation"]["projects"]
            if p["key"] in keep
        ],
        "people": [p for p in report["navigation"]["people"] if p["key"] in keep],
    }
    return subset


def build_project_dashboards(report: dict[str, Any], out_dir: Path) -> list[Path]:
    """One dashboard per project, plus a roll-up across projects.

    The roll-up deliberately carries only the org and project scopes: a leadership
    reader starts there, then opens the specific project's own file to drill into
    repositories and people.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    org_key = report["root_scope"]
    project_keys = [k for k in report["scopes"] if k.startswith("project:")]

    for project_key in project_keys:
        project = report["scopes"][project_key]
        repo_keys = [c for c in project.get("children", []) if c.startswith("repo:")]
        repos_in_project = set(project["scope"]["repos"])
        person_keys = [
            key
            for key, scope in report["scopes"].items()
            if key.startswith("person:")
            and repos_in_project.intersection(scope["facts"].get("repos") or [])
        ]
        keys = [org_key, project_key, *repo_keys, *person_keys]
        subset = subset_report(report, keys, project_key, project["scope"]["label"])
        slug = _slug(project["scope"]["label"])
        written.append(build_dashboard(subset, out_dir / f"{slug}.html"))

    rollup = subset_report(report, [org_key, *project_keys], org_key, report["org_label"])
    written.append(build_dashboard(rollup, out_dir / "_all-projects.html"))
    return written


def _slug(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return cleaned or "project"


def _escape_html(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
