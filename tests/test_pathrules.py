"""
Tests for file classification.

These rules are the difference between a credible line count and a meaningless
one. A single `package-lock.json` refresh is tens of thousands of lines nobody
wrote; left in, it silently dominates every chart in the report.
"""

from __future__ import annotations

import pytest

from receipts.pathrules import PathClassifier


@pytest.fixture
def classifier() -> PathClassifier:
    return PathClassifier()


@pytest.mark.parametrize(
    "path",
    [
        "package-lock.json",
        "frontend/yarn.lock",
        "poetry.lock",
        "Gemfile.lock",
        "go.sum",
        "src/Cargo.lock",
        "api/packages.lock.json",
    ],
)
def test_dependency_locks_are_excluded(classifier: PathClassifier, path: str):
    result = classifier.classify(path)
    assert result.excluded is True
    assert "lock" in result.reason


@pytest.mark.parametrize(
    "path",
    [
        "node_modules/react/index.js",
        "vendor/github.com/pkg/errors/errors.go",
        "third_party/zlib/zlib.c",
        "ios/Pods/Alamofire/Source/Alamofire.swift",
    ],
)
def test_vendored_trees_are_excluded(classifier: PathClassifier, path: str):
    assert classifier.classify(path).excluded is True


@pytest.mark.parametrize(
    "path",
    [
        "dist/main.js",
        "target/classes/App.class",
        "build/outputs/app.apk",
        "src/obj/Debug/App.dll",
        "static/js/app.min.js",
        "api/proto/service.pb.go",
        "Forms/MainForm.Designer.cs",
        "db/migrations/0001_init.sql",
        "__pycache__/module.pyc",
    ],
)
def test_generated_and_build_output_is_excluded(classifier: PathClassifier, path: str):
    assert classifier.classify(path).excluded is True


@pytest.mark.parametrize("path", ["assets/logo.png", "docs/manual.pdf", "fonts/Inter.woff2"])
def test_binary_assets_are_excluded(classifier: PathClassifier, path: str):
    assert classifier.classify(path).excluded is True


@pytest.mark.parametrize(
    "path",
    [
        "src/test/java/app/BillingTest.java",
        "tests/test_service.py",
        "src/__tests__/App.test.tsx",
        "spec/models/user_spec.rb",
        "e2e/checkout.spec.ts",
        "features/login.feature",
        "internal/service_test.go",
        "Api.Tests/OrderServiceTests.cs",
    ],
)
def test_test_files_are_recognised_across_languages(classifier: PathClassifier, path: str):
    result = classifier.classify(path)
    assert result.kind == "test", f"{path} classified as {result.kind}"
    assert result.excluded is False


@pytest.mark.parametrize(
    "path",
    [
        "src/main/java/app/Billing.java",
        "Services/OrderService.cs",
        "src/components/Cart.tsx",
        "internal/server/handler.go",
        "app/models/user.rb",
        "lib/parser.py",
    ],
)
def test_ordinary_source_files_are_counted(classifier: PathClassifier, path: str):
    result = classifier.classify(path)
    assert result.kind == "source"
    assert result.excluded is False


def test_config_and_docs_are_counted_but_distinguished(classifier: PathClassifier):
    assert classifier.classify("deploy/values.yaml").kind == "config"
    assert classifier.classify("README.md").kind == "docs"
    assert classifier.classify("docs/architecture.md").kind == "docs"
    assert classifier.classify("deploy/values.yaml").excluded is False


def test_data_files_are_excluded_so_dumps_cannot_dominate(classifier: PathClassifier):
    result = classifier.classify("fixtures/seed_data.json")
    assert result.excluded is True
    assert "data" in result.reason


def test_extensionless_files_are_excluded(classifier: PathClassifier):
    assert classifier.classify("Dockerfile").excluded is True


def test_exclusion_rules_win_over_test_naming(classifier: PathClassifier):
    """A generated test in a build directory is still generated."""
    assert classifier.classify("build/tests/GeneratedTest.java").excluded is True


def test_configured_extra_excludes_are_applied():
    classifier = PathClassifier(extra_excludes=[r"legacy/.*"])
    result = classifier.classify("legacy/OldThing.java")
    assert result.excluded is True
    assert "configuration" in result.reason


def test_source_like_detection_drives_structure_scanning(classifier: PathClassifier):
    assert classifier.is_source_like("src/App.java") is True
    assert classifier.is_source_like("README.md") is False
    assert classifier.is_source_like("values.yaml") is False


def test_classification_is_cached_and_stable(classifier: PathClassifier):
    first = classifier.classify("src/App.java")
    second = classifier.classify("src/App.java")
    assert first is second


def test_windows_path_separators_are_handled(classifier: PathClassifier):
    assert classifier.classify(r"src\test\java\AppTest.java").kind == "test"
