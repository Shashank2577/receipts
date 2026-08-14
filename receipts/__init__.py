"""
receipts — engineering intelligence for leadership, with evidence attached.

The organising principle: no number reaches a slide without the arithmetic that
produced it, the records it came from, the sample it covers, and a plain-English
explanation a non-technical reader can follow. That constraint is enforced in
`evidence.py` and tested, rather than left to discipline.

Layout:

    evidence.py     the citation contract every metric must satisfy
    definitions/    plain-English prose for every metric, one file per family
    glossary.py     the metric registry
    model.py        normalised records; drill-down is filtering, never averaging
    pathrules.py    which lines count and which are somebody else's
    identity.py     merging one person's several git addresses
    collect/        read-only git and GitHub acquisition
    metrics/        one module per family, all returning cited metrics
    report.py       the scope tree, headline findings, and data-quality statement
    export/         dashboard, CSV, and Markdown evidence packs
    cli.py          the command line
"""

# Kept in step with pyproject.toml by tests/test_packaging.py. Read from installed
# metadata when available, so a `pip install` reports what was actually installed.
try:  # pragma: no cover - depends on install state
    from importlib.metadata import version as _version

    __version__ = _version("repo-receipts")
except Exception:  # pragma: no cover
    __version__ = "0.1.0"
__all__ = ["__version__"]
