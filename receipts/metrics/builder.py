"""
The single constructor for every metric in the system.

Metric modules never build a `Metric` by hand. They call `MetricContext.build()`,
which pulls the prose from the glossary, renders the formula against the real
inputs, validates the citation contract, and fails loudly if anything is missing.

The effect is that "every number is explained and sourced" is enforced by the
type system and the test suite rather than maintained by discipline: a new metric
with no glossary entry raises `KeyError` at construction, and one with no sources
and no stated reason raises `EvidenceError`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from ..config import Config
from ..evidence import (
    Confidence,
    Exemplar,
    Metric,
    Sample,
    Scope,
    Source,
    format_value,
)
from ..glossary import define
from ..model import Commit, Dataset, PullRequest


@dataclass(slots=True)
class MetricContext:
    """Everything a metric function needs: the records, the scope, the settings."""

    dataset: Dataset
    scope: Scope
    config: Config
    now: datetime

    @classmethod
    def create(cls, dataset: Dataset, scope: Scope, config: Config) -> MetricContext:
        """Build a context anchored to the dataset's own collection time.

        "Now" is deliberately the moment the data was collected, not the wall
        clock. Otherwise a report re-rendered from the same dataset next month
        would show different stale-branch and abandoned-change figures, and a
        number that changes without the data changing cannot be defended.
        """
        return cls(
            dataset=dataset,
            scope=scope,
            config=config,
            now=dataset.collected_at or datetime.now(timezone.utc),
        )

    # ------------------------------------------------------------------ builder
    def build(
        self,
        metric_id: str,
        value: float | int | str | None,
        *,
        inputs: dict[str, Any],
        sample: Sample,
        sources: Sequence[Source] = (),
        exemplars: Sequence[Exemplar] = (),
        confidence: Confidence | None = None,
        extra_assumptions: Sequence[str] = (),
        extra_caveats: Sequence[str] = (),
        no_sources_reason: str | None = None,
        display: str | None = None,
    ) -> Metric:
        """Construct a validated metric from its definition plus live numbers."""
        definition = define(metric_id)
        inputs = {**inputs, "value": value if value is not None else "not available"}

        caveats = list(definition.caveats) + [c for c in extra_caveats if c]
        if sample.population and sample.coverage_pct < 90.0:
            caveats.append(
                f"Computed over {sample.n:,} of {sample.population:,} {sample.unit} "
                f"({sample.coverage_pct:.0f}% coverage) — see the exclusion list for what was left out."
            )
        if value is None:
            caveats.append(
                "No value could be computed: the underlying records for this metric are absent in "
                "this scope. Reported as 'not available' rather than zero, because zero would be a "
                "different and false claim."
            )

        metric = Metric(
            id=metric_id,
            label=definition.label,
            value=value,
            unit=definition.unit,
            scope=self.scope,
            formula=definition.render_formula(inputs),
            inputs=inputs,
            sample=sample,
            plain_english=definition.plain_english,
            why_it_matters=definition.why_it_matters,
            how_to_read=definition.how_to_read,
            family=definition.family,
            tier=definition.tier,
            confidence=confidence or definition.confidence,
            direction=definition.direction,
            assumptions=tuple(list(definition.assumptions) + [a for a in extra_assumptions if a]),
            caveats=tuple(caveats),
            sources=tuple(sources),
            exemplars=tuple(exemplars),
            no_sources_reason=no_sources_reason
            or ("no underlying records exist in this scope" if value is None and not sources else None),
            display=display or format_value(value, definition.unit),
        )
        metric.validate()
        return metric

    # ------------------------------------------------------------ source makers
    def commit_source(self, commit: Commit, detail: str, **values: Any) -> Source:
        return Source(
            kind="commit",
            ref=commit.sha[:10],
            detail=detail,
            repo=commit.repo,
            url=commit.url(self.dataset.repo_url(commit.repo)),
            values={
                "author": commit.author_name,
                "date": commit.authored_at.strftime("%Y-%m-%d %H:%M"),
                "subject": commit.subject[:140],
                "lines_added": commit.added,
                "lines_removed": commit.removed,
                "ai_tools": list(commit.ai_tools),
                **values,
            },
            occurred_at=commit.authored_at.isoformat(),
        )

    def pr_source(self, pr: PullRequest, detail: str, **values: Any) -> Source:
        return Source(
            kind="pull_request",
            ref=f"#{pr.number}",
            detail=detail,
            repo=pr.repo,
            url=pr.url,
            values={
                "title": pr.title[:140],
                "author": pr.author,
                "opened": pr.created_at.strftime("%Y-%m-%d %H:%M"),
                "merged": pr.merged_at.strftime("%Y-%m-%d %H:%M") if pr.merged_at else None,
                "lines": pr.size,
                "reviews": len(pr.reviews),
                **values,
            },
            occurred_at=pr.created_at.isoformat(),
        )

    def file_source(self, repo: str, path: str, detail: str, **values: Any) -> Source:
        repo_url = self.dataset.repo_url(repo)
        meta = self.dataset.repo_meta(repo)
        branch = meta.default_branch if meta else "HEAD"
        return Source(
            kind="file",
            ref=path,
            detail=detail,
            repo=repo,
            url=f"{repo_url}/blob/{branch}/{path}" if repo_url else None,
            values=dict(values),
        )

    def dataset_source(self, detail: str, **values: Any) -> Source:
        """A citation pointing at the collection itself rather than one record.

        Used for counts where the evidence is the whole record set — "we read
        1,203 commits" — so that even those metrics carry a traceable statement
        of what was read.
        """
        return Source(
            kind="dataset",
            ref=f"{self.scope.level}:{self.scope.key}",
            detail=detail,
            repo=None,
            url=None,
            values={
                "repos_in_scope": len(self.dataset.repos),
                "collected_at": self.dataset.collected_at.isoformat(),
                **values,
            },
        )

    # --------------------------------------------------------------- exemplars
    def rank_exemplars(
        self,
        items: Sequence[tuple[float, Source, str, str]],
        *,
        weight_unit: str,
        total: float | None = None,
        limit: int = 5,
        descending: bool = True,
    ) -> tuple[Exemplar, ...]:
        """Turn scored records into ranked exemplars.

        Each item is `(weight, source, headline, why_this_proves_it)`. The result
        is what answers "which specific thing proves this number?" — the slowest
        pull request, the most-rewritten file, the largest untested change.
        """
        ordered = sorted(items, key=lambda entry: entry[0], reverse=descending)[:limit]
        exemplars: list[Exemplar] = []
        for rank, (weight, source, headline, why) in enumerate(ordered, start=1):
            share = None
            if total:
                share = round(100.0 * weight / total, 1)
            exemplars.append(
                Exemplar(
                    rank=rank,
                    headline=headline,
                    why_this_proves_it=why,
                    source=source,
                    weight=round(weight, 2),
                    weight_unit=weight_unit,
                    share_of_total_pct=share,
                )
            )
        return tuple(exemplars)


def commit_sample(
    dataset: Dataset,
    used: int,
    *,
    unit: str = "commits",
    extra_excluded: dict[str, int] | None = None,
) -> Sample:
    """Sample record for a commit-based metric, including merge-commit exclusions."""
    merges = sum(1 for c in dataset.commits if c.is_merge)
    excluded: dict[str, int] = {}
    if merges:
        excluded["merge commits (line changes would be double-counted)"] = merges
    if extra_excluded:
        excluded.update({k: v for k, v in extra_excluded.items() if v})
    return Sample(
        n=used,
        population=len(dataset.commits),
        unit=unit,
        excluded=excluded,
    )


def pr_sample(dataset: Dataset, used: int, *, unit: str = "pull requests",
              extra_excluded: dict[str, int] | None = None) -> Sample:
    truncated = sum(1 for r in dataset.repos if r.pr_truncated)
    excluded = dict(extra_excluded or {})
    if truncated:
        excluded[
            f"pull requests beyond the collection window in {truncated} repository/-ies"
        ] = 0
    return Sample(
        n=used,
        population=len(dataset.pull_requests),
        unit=unit,
        excluded=dict(excluded),
    )
