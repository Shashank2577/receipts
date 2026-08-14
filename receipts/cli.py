"""
Command line interface.

Five commands, each doing one thing:

  collect   read repositories, compute everything, write every artefact
  render    rebuild the dashboard and exports from a saved report, no network
  export    write CSV / Markdown evidence packs for a chosen scope
  verify    print the full derivation of one metric, for auditing a number
  glossary  print the plain-English definition of every metric
  demo      generate a realistic repository and analyse it, with no setup at all

`collect` and `render` are deliberately separate so the dashboard can be
iterated on without re-reading three hundred repositories, and so a saved
`report.json` is a durable, re-renderable record of a point in time.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .config import Config, load_config
from .export import bundle, pack, tables
from .glossary import DEFINITIONS, glossary_payload
from .pipeline import collect as run_collection
from .report import build_report


def _log(message: str) -> None:
    print(f"  {message}", file=sys.stderr, flush=True)


def _headline(message: str) -> None:
    print(f"\n{message}", file=sys.stderr, flush=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="receipts",
        description=(
            "Engineering intelligence for leadership, where every number carries its evidence."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  receipts collect --repo org/service --out out/\n"
            "  receipts collect --org myorg --config config/ --out out/\n"
            "  receipts render --report out/report.json --out out/\n"
            "  receipts verify --report out/report.json --metric quality.rework_rate \\\n"
            "      --scope repo:org/service\n"
            "  receipts export --report out/report.json --scope project:Billing --format md\n"
        ),
    )
    parser.add_argument("--version", action="version", version=f"receipts {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    collect = sub.add_parser("collect", help="collect repositories and build every artefact")
    target = collect.add_mutually_exclusive_group(required=True)
    target.add_argument("--repo", action="append", default=[],
                        help="repository as owner/name; repeatable")
    target.add_argument("--org", help="collect every repository the token can see in this org")
    collect.add_argument("--out", type=Path, default=Path("out"), help="output directory")
    collect.add_argument("--config", type=Path, help="configuration directory")
    collect.add_argument("--token", help="GitHub token (defaults to GITHUB_TOKEN, then `gh auth token`)")
    collect.add_argument("--cache", type=Path, default=Path(".receipts-cache"),
                         help="where to keep bare mirror clones")
    collect.add_argument("--since", help="shallow-clone from this date, e.g. 2023-01-01. "
                                        "Faster, but truncates all history before it.")
    collect.add_argument("--split-at", help="compare periods either side of this date "
                                           "(e.g. an AI tool rollout date)")
    collect.add_argument("--org-label", default=None, help="label for the top-level scope")
    collect.add_argument("--max-pr-pages", type=int, default=8,
                         help="pull request pages per repository (25 per page)")
    collect.add_argument("--max-structure-files", type=int, default=1500,
                         help="cap on files scanned for structure per repository")
    collect.add_argument("--skip-structure", action="store_true",
                         help="skip static analysis (faster)")
    collect.add_argument("--no-refresh", action="store_true",
                         help="use cached mirrors without fetching updates")
    collect.add_argument("--native-analytics", type=Path, metavar="DIR",
                         help="directory of exported Cursor or GitHub Copilot analytics "
                              "JSON. Turns the AI figures from an inferred floor into a "
                              "measurement for the period the export covers.")
    collect.add_argument("--no-api", action="store_true",
                         help="do not contact GitHub at all. History, branches and releases "
                              "come from the mirror; pull request, review and pipeline "
                              "metrics are reported as not available.")
    collect.add_argument("--include-archived", action="store_true",
                         help="include archived repositories in --org mode")
    collect.add_argument("--packs", action="store_true",
                         help="also write a Markdown evidence pack per scope")
    collect.add_argument("--per-project", action="store_true",
                         help="write one dashboard per project plus a roll-up, instead of a "
                              "single file. Use this beyond ~25 repositories.")

    render = sub.add_parser("render", help="rebuild artefacts from a saved report")
    render.add_argument("--report", type=Path, required=True)
    render.add_argument("--out", type=Path, default=Path("out"))
    render.add_argument("--packs", action="store_true")
    render.add_argument("--per-project", action="store_true")

    export = sub.add_parser("export", help="export one scope for review")
    export.add_argument("--report", type=Path, required=True)
    export.add_argument("--scope", required=True, help="scope key, e.g. repo:org/name")
    export.add_argument("--format", choices=("md", "csv", "json"), default="md")
    export.add_argument("--out", type=Path, help="output file or directory")

    verify = sub.add_parser("verify", help="print the full derivation of one metric")
    verify.add_argument("--report", type=Path, required=True)
    verify.add_argument("--metric", required=True)
    verify.add_argument("--scope", default="org:all")

    demo = sub.add_parser(
        "demo",
        help="generate a realistic repository and analyse it — no token, no config, no network",
    )
    demo.add_argument("--out", type=Path, default=Path("receipts-demo"),
                      help="where to write the generated repository and the report")
    demo.add_argument("--months", type=int, default=8,
                      help="how much history to generate")
    demo.add_argument("--keep", action="store_true",
                      help="keep the generated repository afterwards")

    glossary = sub.add_parser("glossary", help="print every metric definition")
    glossary.add_argument("--format", choices=("text", "json", "md"), default="text")
    glossary.add_argument("--family", help="restrict to one family")

    return parser


# --------------------------------------------------------------------------- #
# collect
# --------------------------------------------------------------------------- #


def cmd_collect(args: argparse.Namespace) -> int:
    config = load_config(args.config) if args.config else Config()
    if args.config and not config.sources:
        _log(f"warning: no configuration files found in {args.config}")

    if args.org and args.no_api:
        print("--org needs the GitHub API to list repositories; drop --no-api or name "
              "repositories with --repo", file=sys.stderr)
        return 1

    if args.org:
        from .collect.github import GitHubClient, resolve_token

        token = resolve_token(args.token)
        client = GitHubClient(token)
        _headline(f"Listing repositories in {args.org}")
        repos = client.list_org_repos(args.org, include_archived=args.include_archived)
        _log(f"{len(repos)} repositories visible to this token")
    else:
        repos = list(dict.fromkeys(args.repo))

    if not repos:
        print("no repositories to collect", file=sys.stderr)
        return 1

    _headline(f"Collecting {len(repos)} repositor{'y' if len(repos) == 1 else 'ies'}")
    dataset, collection = run_collection(
        repos,
        config,
        cache_dir=args.cache,
        token=args.token,
        since=args.since,
        refresh_cache=not args.no_refresh,
        skip_structure=args.skip_structure,
        max_pr_pages=args.max_pr_pages,
        max_structure_files=args.max_structure_files,
        use_api=not args.no_api,
        native_analytics_dir=args.native_analytics,
        progress=_log,
    )

    _log(
        f"collected {collection.repos_ok} of {len(repos)} repositories in "
        f"{collection.duration_seconds}s "
        f"({collection.graphql_calls} GraphQL, {collection.rest_calls} REST calls, "
        f"0 language-model calls)"
    )
    for warning in collection.warnings:
        _log(f"warning: {warning}")

    if dataset.is_empty():
        print("no data collected — every repository failed. See warnings above.", file=sys.stderr)
        return 2

    split_at = _parse_date(args.split_at)
    _headline("Computing metrics for every scope")
    report = build_report(
        dataset,
        config,
        collection,
        org_label=args.org_label or (args.org or (repos[0] if len(repos) == 1 else "All repositories")),
        split_at=split_at,
    )
    _log(f"{len(report['scopes'])} scopes, {len(DEFINITIONS)} metrics each")

    return _write_artefacts(
        report, args.out, write_packs=args.packs, per_project=args.per_project
    )


# --------------------------------------------------------------------------- #
# render / export / verify / glossary
# --------------------------------------------------------------------------- #


def cmd_render(args: argparse.Namespace) -> int:
    report = _load_report(args.report)
    _headline(f"Rendering from {args.report}")
    return _write_artefacts(
        report, args.out, write_packs=args.packs, per_project=args.per_project
    )


def cmd_export(args: argparse.Namespace) -> int:
    report = _load_report(args.report)
    if args.scope not in report["scopes"]:
        print(f"unknown scope {args.scope!r}. Known scopes:", file=sys.stderr)
        for key in sorted(report["scopes"]):
            print(f"  {key}", file=sys.stderr)
        return 1

    safe = args.scope.replace(":", "_").replace("/", "__")
    if args.format == "md":
        out = args.out or Path(f"{safe}.md")
        pack.write_pack(report, args.scope, out)
        print(out)
    elif args.format == "json":
        out = args.out or Path(f"{safe}.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(report["scopes"][args.scope], indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(out)
    else:
        out = args.out or Path(f"export_{safe}")
        written = tables.write_csv_bundle(report, out, scope_keys=[args.scope])
        for name, rows in written.items():
            print(f"{out / name} ({rows} rows)")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    """Print a metric's full derivation, so a disputed number can be settled."""
    report = _load_report(args.report)
    scope = report["scopes"].get(args.scope)
    if scope is None:
        print(f"unknown scope {args.scope!r}", file=sys.stderr)
        return 1
    metric = next((m for m in scope["metrics"] if m["id"] == args.metric), None)
    if metric is None:
        print(f"unknown metric {args.metric!r} in scope {args.scope!r}", file=sys.stderr)
        return 1

    width = 78
    print("=" * width)
    print(f"{metric['label']}: {metric['display']}")
    print(f"{metric['id']}  ·  scope {args.scope}  ·  confidence {metric['confidence']}"
          f"  ·  {metric['tier']}")
    print("=" * width)
    print()
    print("WHAT IT MEANS")
    print(_wrap(metric["plain_english"]))
    print()
    print("WHY IT MATTERS")
    print(_wrap(metric["why_it_matters"]))
    print()
    print("HOW TO READ IT")
    print(_wrap(metric["how_to_read"]))
    print()
    print("ARITHMETIC")
    print(f"  {metric['formula']}")
    print()
    print("INPUTS")
    for key, value in metric["inputs"].items():
        print(f"  {key} = {value}")
    print()
    sample = metric["sample"]
    print("SAMPLE")
    print(f"  {sample['n']:,} of {sample['population']:,} {sample['unit']} "
          f"({sample['coverage_pct']}% coverage)")
    for reason, count in sample["excluded"].items():
        print(f"  excluded: {reason}" + (f" ({count:,})" if count else ""))
    print()
    if metric["assumptions"]:
        print("ASSUMPTIONS")
        for item in metric["assumptions"]:
            print(_wrap(item, bullet="  - "))
        print()
    if metric["caveats"]:
        print("CAVEATS")
        for item in metric["caveats"]:
            print(_wrap(item, bullet="  - "))
        print()
    if metric["exemplars"]:
        print("STRONGEST EVIDENCE")
        for exemplar in metric["exemplars"]:
            print(f"  {exemplar['rank']}. {exemplar['headline']}")
            print(_wrap(exemplar["why_this_proves_it"], bullet="     "))
            source = exemplar["source"]
            print(f"     record: {source['ref']}  {source.get('url') or ''}")
            print()
    sources = metric.get("sources") or []
    if sources:
        print(f"UNDERLYING RECORDS ({len(sources)})")
        for source in sources:
            repo = f"{source['repo']} " if source.get("repo") else ""
            print(f"  {repo}{source['ref']}: {source['detail']}")
            if source.get("url"):
                print(f"    {source['url']}")
    elif metric.get("no_sources_reason"):
        print(f"NO UNDERLYING RECORDS: {metric['no_sources_reason']}")
    print()
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    """Generate a repository and analyse it, so a first run needs nothing at all."""
    from .demo import build_demo_repo, demo_repo_metadata

    out = args.out
    out.mkdir(parents=True, exist_ok=True)

    _headline("Generating a demo repository (no network, no credentials)")
    repo_path = build_demo_repo(out, months=args.months)
    facts = demo_repo_metadata(repo_path)
    _log(f"built {repo_path} — {facts['commits']} commits, {facts['branches']} branches")

    name = "demo/billing-service"
    config = Config()
    config.projects = {"Demo project": [name]}

    _headline("Analysing it")
    dataset, collection = run_collection(
        [name], config,
        cache_dir=out / ".cache",
        use_api=False,
        local_paths={name: repo_path},
        progress=_log,
    )
    if dataset.is_empty():
        print("the demo repository produced no data, which is a bug — please open an issue",
              file=sys.stderr)
        return 2

    report = build_report(dataset, config, collection, org_label="Demo project")
    _log(f"{len(report['scopes'])} scopes, {len(DEFINITIONS)} metrics each")
    code = _write_artefacts(report, out, write_packs=False)

    if not args.keep:
        import shutil

        shutil.rmtree(repo_path, ignore_errors=True)
        shutil.rmtree(out / ".cache", ignore_errors=True)
        _log("removed the generated repository (pass --keep to retain it)")

    _headline("This used 0 GitHub API calls and 0 language-model calls.")
    _log("Everything you see was computed from git alone.")
    _log(f"Point it at your own code next:  receipts collect --repo owner/name --out {out}")
    return code


def cmd_glossary(args: argparse.Namespace) -> int:
    payload = glossary_payload()
    definitions = payload["definitions"]
    if args.family:
        definitions = [d for d in definitions if d["family"] == args.family]
        if not definitions:
            print(f"no such family {args.family!r}. Known: "
                  f"{', '.join(payload['families'])}", file=sys.stderr)
            return 1

    if args.format == "json":
        print(json.dumps({**payload, "definitions": definitions}, indent=2, ensure_ascii=False))
        return 0

    for definition in definitions:
        if args.format == "md":
            print(f"### {definition['label']}")
            print()
            print(f"`{definition['id']}` · {definition['family_label']} · {definition['tier']}")
            print()
            print(definition["plain_english"])
            print()
            print(f"**Why it matters.** {definition['why_it_matters']}")
            print()
            print(f"**How to read it.** {definition['how_to_read']}")
            print()
            if definition["also_known_as"]:
                print(f"*Also called:* {', '.join(definition['also_known_as'])}")
                print()
        else:
            print(f"{definition['label']}  [{definition['id']}]")
            print(_wrap(definition["plain_english"]))
            if definition["also_known_as"]:
                print(f"    also called: {', '.join(definition['also_known_as'])}")
            print()
    return 0


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #


def _write_artefacts(
    report: dict[str, Any], out_dir: Path, write_packs: bool, per_project: bool = False
) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)

    report_path = out_dir / "report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, separators=(",", ":")),
                           encoding="utf-8")
    _log(f"wrote {report_path} ({report_path.stat().st_size / 1_048_576:.1f} MB)")

    if per_project:
        written = bundle.build_project_dashboards(report, out_dir / "dashboards")
        total_mb = sum(p.stat().st_size for p in written) / 1_048_576
        _log(
            f"wrote {len(written)} dashboards to {out_dir / 'dashboards'} "
            f"({total_mb:.1f} MB total; start at _all-projects.html)"
        )
        dashboard_path = next(p for p in written if p.name == "_all-projects.html")
    else:
        dashboard_path = bundle.build_dashboard(report, out_dir / "dashboard.html")
        _log(f"wrote {dashboard_path} ({dashboard_path.stat().st_size / 1_048_576:.1f} MB)")

    csv_dir = out_dir / "csv"
    written = tables.write_csv_bundle(report, csv_dir)
    _log("wrote " + ", ".join(f"csv/{name} ({rows} rows)" for name, rows in written.items()))

    if write_packs:
        packs = pack.write_all_packs(report, out_dir / "evidence-packs")
        _log(f"wrote {len(packs)} Markdown evidence packs to {out_dir / 'evidence-packs'}")
    else:
        root = report["root_scope"]
        pack.write_pack(report, root, out_dir / "evidence-pack.md")
        _log(f"wrote {out_dir / 'evidence-pack.md'} (use --packs for one per scope)")

    critical = [h for h in report["headlines"] if h["severity"] == "critical"]
    _headline(f"Done. Open {dashboard_path}")
    if critical:
        _log(f"{len(critical)} finding(s) flagged as needing attention now:")
        for headline in critical:
            _log(f"  • {headline['title']} — {headline['value_display']} ({headline['scope_key']})")
    return 0


def _load_report(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise SystemExit(f"report not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_date(value: str | None):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise SystemExit(f"could not read date {value!r}; use YYYY-MM-DD") from None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _wrap(text: str, width: int = 76, bullet: str = "  ") -> str:
    import textwrap

    return textwrap.fill(
        text, width=width, initial_indent=bullet, subsequent_indent=" " * len(bullet)
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handlers = {
        "collect": cmd_collect,
        "render": cmd_render,
        "export": cmd_export,
        "verify": cmd_verify,
        "demo": cmd_demo,
        "glossary": cmd_glossary,
    }
    try:
        return handlers[args.command](args)
    except KeyboardInterrupt:  # pragma: no cover
        print("\ninterrupted", file=sys.stderr)
        return 130


def run() -> None:  # pragma: no cover
    """Console-script entry point, so `receipts` works after pip install."""
    raise SystemExit(main())


if __name__ == "__main__":  # pragma: no cover
    run()
