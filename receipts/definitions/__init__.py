"""
The metric dictionary, assembled from one module per family.

Split by family so each file stays short enough to actually be read and
reviewed by the people who will be asked to defend these numbers in a meeting.
`ALL_DEFINITIONS` is the only export other code needs.
"""

from __future__ import annotations

from . import ai, ci, delivery, people, process, quality, temporal, velocity
from .base import FAMILIES, Definition

#: Family modules in navigation order. Adding a family means adding it here.
_FAMILY_MODULES = (delivery, velocity, quality, ai, people, process, temporal, ci)

#: Metrics that only exist when a tool's own analytics were imported. Kept out of
#: ALL_DEFINITIONS so the core suite is not required to emit them, but exported so
#: the glossary and the dashboard can explain them when they are present.
NATIVE_DEFINITIONS: tuple[Definition, ...] = ai.NATIVE_DEFS

ALL_DEFINITIONS: tuple[Definition, ...] = tuple(
    definition for module in _FAMILY_MODULES for definition in module.DEFS
) + NATIVE_DEFINITIONS

__all__ = ["ALL_DEFINITIONS", "FAMILIES", "NATIVE_DEFINITIONS", "Definition"]
