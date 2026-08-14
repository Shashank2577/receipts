"""
The metric registry: look-up, integrity checks, and the exportable glossary.

`define()` is the single door through which metric code obtains its prose. It
raises on an unknown id, which is what makes "every number is explained" an
enforced property rather than an aspiration — a metric that has no definition
cannot be constructed at all.
"""

from __future__ import annotations

from typing import Any

from .definitions import ALL_DEFINITIONS, FAMILIES, Definition

DEFINITIONS: dict[str, Definition] = {d.id: d for d in ALL_DEFINITIONS}

if len(DEFINITIONS) != len(ALL_DEFINITIONS):  # pragma: no cover - import-time guard
    seen: set[str] = set()
    dupes = sorted({d.id for d in ALL_DEFINITIONS if d.id in seen or seen.add(d.id)})  # type: ignore[func-returns-value]
    raise RuntimeError(f"duplicate metric definition ids: {dupes}")


def define(metric_id: str) -> Definition:
    """Look up a definition, failing loudly for an undefined metric."""
    try:
        return DEFINITIONS[metric_id]
    except KeyError:
        raise KeyError(
            f"no glossary definition for metric {metric_id!r}. Add one under "
            "receipts/definitions/ before emitting this metric — a number without a definition "
            "is not allowed to reach a leadership audience."
        ) from None


def definitions_for_family(family: str) -> list[Definition]:
    return [d for d in ALL_DEFINITIONS if d.family == family]


def glossary_payload() -> dict[str, Any]:
    """The whole glossary, for the dashboard's reference tab and for exports."""
    return {
        "families": {
            key: {
                **meta,
                "metric_ids": [d.id for d in definitions_for_family(key)],
            }
            for key, meta in FAMILIES.items()
        },
        "definitions": [d.to_dict() for d in ALL_DEFINITIONS],
    }
