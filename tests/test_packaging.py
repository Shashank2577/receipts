"""
Tests for the package metadata.

Small things, but each one is a way a release can embarrass you: a CLI reporting a
version that does not match the wheel, a console script that does not exist, or
dashboard assets that were left out of the build so the tool installs and then
fails on first use.
"""

from __future__ import annotations

from pathlib import Path

import tomllib

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = ROOT / "pyproject.toml"


def metadata() -> dict:
    return tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))


def test_reported_version_matches_the_declared_one():
    import receipts

    declared = metadata()["project"]["version"]
    assert receipts.__version__ == declared, (
        f"receipts.__version__ is {receipts.__version__!r} but pyproject declares {declared!r}"
    )


def test_the_console_script_points_at_something_callable():
    entry = metadata()["project"]["scripts"]["receipts"]
    module_path, _, attr = entry.partition(":")
    module = __import__(module_path, fromlist=[attr])
    assert callable(getattr(module, attr)), f"{entry} is not callable"


def test_dashboard_assets_are_declared_for_the_wheel():
    """They are read at run time, so leaving them out breaks the first run."""
    build = metadata()["tool"]["hatch"]["build"]["targets"]["wheel"]
    assert "receipts" in build["packages"]
    packaged = ROOT / "receipts" / "dashboard"
    for name in ("index.html", "styles.css", "app.js"):
        assert (packaged / name).exists(), (
            f"receipts/dashboard/{name} is missing, so the wheel would install without it"
        )


def test_the_bundler_can_find_its_assets():
    from receipts.export.bundle import _read

    for name in ("index.html", "styles.css", "app.js"):
        assert _read(name).strip(), f"{name} resolved to empty content"


def test_licence_and_the_core_docs_are_present():
    for name in ("LICENSE", "README.md", "CAVEATS.md", "CONTRIBUTING.md",
                 "SECURITY.md", "CODE_OF_CONDUCT.md", "CHANGELOG.md"):
        path = ROOT / name
        assert path.exists(), f"{name} is missing"
        assert path.stat().st_size > 200, f"{name} looks like a stub"


def test_licence_is_apache_2():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "Apache License" in text and "Version 2.0" in text
    assert metadata()["project"]["license"] == "Apache-2.0"


def test_runtime_dependencies_are_declared():
    deps = " ".join(metadata()["project"]["dependencies"]).lower()
    assert "requests" in deps and "yaml" in deps
