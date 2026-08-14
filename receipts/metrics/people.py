"""
People and knowledge metrics.

These are the most sensitive numbers in the report, and the exemplars are written
with that in mind: they name where knowledge is concentrated so it can be spread,
never to rank individuals. Where a metric necessarily identifies a person — the
top-contributor share, for instance — the caveat says plainly what the number is
and is not for.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from ..evidence import Metric, Sample
from .builder import MetricContext, commit_sample
from .stats import safe_pct, smallest_prefix_over


def compute(ctx: MetricContext) -> list[Metric]:
    commits = list(ctx.dataset.non_merge_commits)
    lines_by_person = _lines_by_person(commits)
    return [
        _active_contributors(ctx, commits),
        _bus_factor(ctx, commits, lines_by_person),
        _top_contributor(ctx, commits, lines_by_person),
        _newcomers(ctx, commits),
        _silos(ctx, commits),
        _retention(ctx, commits),
    ]


def _lines_by_person(commits) -> dict[str, int]:
    totals: dict[str, int] = defaultdict(int)
    for commit in commits:
        totals[commit.author_key] += commit.churn
    return dict(totals)


def _active_contributors(ctx: MetricContext, commits) -> Metric:
    people = ctx.dataset.active_people()
    bots = {c.author_key for c in ctx.dataset.commits} - {p.key for p in ctx.dataset.people if not p.is_bot}
    merged = [p for p in people if len(p.emails) > 1]

    per_person: dict[str, int] = defaultdict(int)
    for commit in commits:
        per_person[commit.author_key] += 1

    return ctx.build(
        "people.active_contributors",
        len(people),
        inputs={"n": len(people), "commits": len(commits)},
        sample=Sample(
            n=len(people),
            population=len(people) + len(bots),
            unit="commit authors",
            excluded={"automated accounts (bots, CI, dependency updaters)": len(bots)},
        ),
        sources=tuple(
            ctx.dataset_source(
                f"{person.display_name}: {per_person.get(person.key, 0):,} commits",
                person=person.display_name,
                commits=per_person.get(person.key, 0),
                emails=list(person.emails),
                github_login=person.github_login,
            )
            for person in sorted(people, key=lambda p: per_person.get(p.key, 0), reverse=True)
        )
        or (ctx.dataset_source("no human commit authors in this scope"),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(len(person.emails)),
                    ctx.dataset_source(
                        f"{person.display_name} committed under {len(person.emails)} addresses",
                        person=person.display_name,
                        emails=list(person.emails),
                    ),
                    f"{person.display_name} appears under {len(person.emails)} git addresses, "
                    "merged into one person",
                    "Without this merge the contributor count would be inflated and the bus factor "
                    "would look healthier than it is. The addresses are listed so the merge can be "
                    "checked.",
                )
                for person in sorted(merged, key=lambda p: len(p.emails), reverse=True)[:5]
            ],
            weight_unit="git addresses merged",
        ),
    )


def _bus_factor(ctx: MetricContext, commits, lines_by_person: dict[str, int]) -> Metric:
    total = sum(lines_by_person.values())
    value = smallest_prefix_over(list(lines_by_person.values()), 0.5) or None
    ranked = sorted(lines_by_person.items(), key=lambda kv: kv[1], reverse=True)

    running = 0
    holders: list[tuple[str, int, float]] = []
    for key, lines in ranked:
        running += lines
        holders.append((key, lines, round(100.0 * running / total, 1) if total else 0.0))
        if total and running > 0.5 * total:
            break

    return ctx.build(
        "people.bus_factor",
        value,
        inputs={"total_lines": total, "contributors": len(lines_by_person)},
        sample=Sample(n=len(lines_by_person), population=len(lines_by_person), unit="contributors"),
        sources=tuple(
            ctx.dataset_source(
                f"{ctx.dataset.person_name(key)}: {lines:,} lines "
                f"({safe_pct(lines, total) or 0:.1f}% of the total)",
                person=ctx.dataset.person_name(key),
                lines=lines,
                share_pct=safe_pct(lines, total),
            )
            for key, lines in ranked[:15]
        )
        or (ctx.dataset_source("no contributions in this scope"),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(lines),
                    ctx.dataset_source(
                        f"{ctx.dataset.person_name(key)} holds {safe_pct(lines, total) or 0:.1f}% "
                        f"of the code; cumulative {cumulative}%",
                        person=ctx.dataset.person_name(key),
                        lines=lines,
                        cumulative_share_pct=cumulative,
                    ),
                    f"{ctx.dataset.person_name(key)} wrote {lines:,} lines "
                    f"({safe_pct(lines, total) or 0:.1f}%) — running total {cumulative}%",
                    "These are the specific people whose combined work crosses the halfway mark. "
                    "That makes this a concrete pairing and documentation plan rather than an "
                    "abstract risk score.",
                )
                for key, lines, cumulative in holders[:5]
            ],
            weight_unit="lines written",
            total=float(total) if total else None,
        ),
    )


def _top_contributor(ctx: MetricContext, commits, lines_by_person: dict[str, int]) -> Metric:
    total = sum(lines_by_person.values())
    if not lines_by_person:
        return ctx.build(
            "people.top_contributor_share",
            None,
            inputs={"top_lines": 0, "total_lines": 0, "top_name": "none"},
            sample=Sample(n=0, population=0, unit="contributors"),
            sources=(ctx.dataset_source("no contributions in this scope"),),
        )
    top_key, top_lines = max(lines_by_person.items(), key=lambda kv: kv[1])
    value = safe_pct(top_lines, total)
    top_commits = [c for c in commits if c.author_key == top_key]
    return ctx.build(
        "people.top_contributor_share",
        value,
        inputs={
            "top_lines": top_lines,
            "total_lines": total,
            "top_name": ctx.dataset.person_name(top_key),
        },
        sample=Sample(n=len(lines_by_person), population=len(lines_by_person), unit="contributors"),
        sources=tuple(
            ctx.commit_source(c, f"{c.churn:,} lines")
            for c in sorted(top_commits, key=lambda c: c.churn, reverse=True)[:10]
        ),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(top_lines),
                    ctx.dataset_source(
                        f"{ctx.dataset.person_name(top_key)}: {top_lines:,} of {total:,} lines",
                        person=ctx.dataset.person_name(top_key),
                        lines=top_lines,
                        commits=len(top_commits),
                    ),
                    f"{ctx.dataset.person_name(top_key)} wrote {value or 0:.1f}% of all code in "
                    f"scope across {len(top_commits):,} commits",
                    "Concentration this high means reviews, holidays and handovers all route "
                    "through one person. The remedy is redistributing new work, not measuring them.",
                )
            ],
            weight_unit="lines written",
            total=float(total),
        ),
    )


def _newcomers(ctx: MetricContext, commits) -> Metric:
    threshold = ctx.config.thresholds.newcomer_days
    first_seen: dict[str, object] = {}
    for commit in sorted(ctx.dataset.commits, key=lambda c: c.authored_at):
        first_seen.setdefault(commit.author_key, commit.authored_at)

    newcomer_lines = 0
    total_lines = 0
    newcomers: dict[str, int] = defaultdict(int)
    for commit in commits:
        total_lines += commit.churn
        start = first_seen.get(commit.author_key)
        if start is not None and (commit.authored_at - start) <= timedelta(days=threshold):
            newcomer_lines += commit.churn
            newcomers[commit.author_key] += commit.churn

    value = safe_pct(newcomer_lines, total_lines)
    ranked = sorted(newcomers.items(), key=lambda kv: kv[1], reverse=True)

    return ctx.build(
        "people.newcomer_share",
        value,
        inputs={"newcomer_lines": newcomer_lines, "total_lines": total_lines, "days": threshold},
        sample=commit_sample(ctx.dataset, len(commits)),
        sources=tuple(
            ctx.dataset_source(
                f"{ctx.dataset.person_name(key)}: {lines:,} lines within "
                f"{threshold} days of their first commit",
                person=ctx.dataset.person_name(key),
                lines=lines,
                first_commit=str(first_seen.get(key))[:10],
            )
            for key, lines in ranked[:12]
        )
        or (ctx.dataset_source(
            f"no contributor produced work within {threshold} days of their first commit in this scope"
        ),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(lines),
                    ctx.dataset_source(
                        f"{ctx.dataset.person_name(key)} contributed {lines:,} lines while new",
                        person=ctx.dataset.person_name(key),
                        lines=lines,
                    ),
                    f"{ctx.dataset.person_name(key)} contributed {lines:,} lines in their first "
                    f"{threshold} days",
                    "Expected and healthy on a growing team, but it predicts extra review load and "
                    "extra rework in the same period. Worth reading the rework rate alongside this.",
                )
                for key, lines in ranked[:5]
            ],
            weight_unit="lines while new",
            total=float(total_lines) if total_lines else None,
        ),
    )


def _silos(ctx: MetricContext, commits) -> Metric:
    authors_by_file: dict[tuple[str, str], set[str]] = defaultdict(set)
    churn_by_file: dict[tuple[str, str], int] = defaultdict(int)
    for commit in commits:
        for change in commit.counted_files:
            key = (commit.repo, change.path)
            authors_by_file[key].add(commit.author_key)
            churn_by_file[key] += change.churn

    single = {key for key, authors in authors_by_file.items() if len(authors) == 1}
    value = safe_pct(len(single), len(authors_by_file))

    ranked = sorted(single, key=lambda key: churn_by_file[key], reverse=True)

    return ctx.build(
        "people.knowledge_silo_share",
        value,
        inputs={"single_owner": len(single), "files": len(authors_by_file)},
        sample=Sample(n=len(authors_by_file), population=len(authors_by_file), unit="files touched"),
        sources=tuple(
            ctx.file_source(
                repo,
                path,
                f"only {ctx.dataset.person_name(next(iter(authors_by_file[(repo, path)])))} has "
                f"ever touched this file ({churn_by_file[(repo, path)]:,} lines)",
                sole_author=ctx.dataset.person_name(next(iter(authors_by_file[(repo, path)]))),
                lines_changed=churn_by_file[(repo, path)],
            )
            for repo, path in ranked[:12]
        )
        or (ctx.dataset_source("no single-owner files in this scope"),),
        exemplars=ctx.rank_exemplars(
            [
                (
                    float(churn_by_file[(repo, path)]),
                    ctx.file_source(
                        repo, path,
                        f"single owner: {ctx.dataset.person_name(next(iter(authors_by_file[(repo, path)])))}",
                        lines_changed=churn_by_file[(repo, path)],
                    ),
                    f"{path} — {churn_by_file[(repo, path)]:,} lines, one author ever: "
                    f"{ctx.dataset.person_name(next(iter(authors_by_file[(repo, path)])))}",
                    "The busiest file in scope that nobody else has ever edited. If this person is "
                    "unavailable during an incident here, there is no second reader. This is a "
                    "named, finite list — pairing on these files closes the risk.",
                )
                for repo, path in ranked[:5]
            ],
            weight_unit="lines in a single-owner file",
        ),
    )


def _retention(ctx: MetricContext, commits) -> Metric:
    window = ctx.config.thresholds.recent_activity_days
    _, last = ctx.dataset.date_range()
    reference = last or ctx.now
    cutoff = reference - timedelta(days=window)

    last_seen: dict[str, object] = {}
    for commit in commits:
        current = last_seen.get(commit.author_key)
        if current is None or commit.authored_at > current:  # type: ignore[operator]
            last_seen[commit.author_key] = commit.authored_at

    recent = {key for key, stamp in last_seen.items() if stamp >= cutoff}  # type: ignore[operator]
    value = safe_pct(len(recent), len(last_seen))
    departed = sorted(
        ((key, stamp) for key, stamp in last_seen.items() if key not in recent),
        key=lambda entry: entry[1],  # type: ignore[arg-type,return-value]
        reverse=True,
    )

    return ctx.build(
        "people.contributor_retention",
        value,
        inputs={"recent": len(recent), "total": len(last_seen), "days": window},
        sample=Sample(n=len(last_seen), population=len(last_seen), unit="contributors"),
        sources=tuple(
            ctx.dataset_source(
                f"{ctx.dataset.person_name(key)}: last commit {str(stamp)[:10]}",
                person=ctx.dataset.person_name(key),
                last_commit=str(stamp)[:10],
            )
            for key, stamp in departed[:12]
        )
        or (ctx.dataset_source(
            f"all {len(last_seen)} contributors were active within the last {window} days"
        ),),
        extra_caveats=(
            f"Measured against the most recent commit in scope ({str(reference)[:10]}), not today, "
            "so an inactive repository does not make everyone look departed.",
        ),
    )
