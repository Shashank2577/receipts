"""
The zero-AI guarantee, enforced.

`receipts` makes a specific promise: it never sends your code, commit messages or
metrics to a language model. No API key, no per-run cost, nothing leaving the
machine except authenticated calls to your own git host.

That promise is worth exactly as much as its enforcement, so it is a test rather
than a sentence in the README. If someone adds an AI SDK, hard-codes a model
provider's hostname, or introduces a paid inference dependency, this fails.

Deliberately kept broad: the point is to catch a well-meaning contributor adding
"just a small summarisation step", which is precisely how a tool like this loses
the property that makes it adoptable inside a security-conscious company.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest
import tomllib

PACKAGE = Path(__file__).resolve().parent.parent / "receipts"
PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"

#: Import roots that would mean a model is being called.
FORBIDDEN_IMPORTS = {
    "anthropic", "openai", "google.generativeai", "google.genai", "cohere",
    "mistralai", "replicate", "together", "groq", "ollama", "llama_cpp",
    "transformers", "sentence_transformers", "torch", "tensorflow", "onnxruntime",
    "langchain", "langchain_core", "langchain_openai", "llama_index", "haystack",
    "litellm", "instructor", "dspy", "guidance", "vllm", "tiktoken",
}

#: Hostnames that would mean inference traffic, even without an SDK.
FORBIDDEN_HOSTS = (
    "api.anthropic.com", "api.openai.com", "generativelanguage.googleapis.com",
    "api.cohere.ai", "api.mistral.ai", "api.groq.com", "api.together.xyz",
    "api.replicate.com", "openrouter.ai", "api.deepseek.com",
    "bedrock-runtime", "openai.azure.com", "api.perplexity.ai",
)

#: Environment variables that only exist to hold an inference credential.
FORBIDDEN_ENV_VARS = (
    "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY",
    "COHERE_API_KEY", "GROQ_API_KEY", "MISTRAL_API_KEY", "TOGETHER_API_KEY",
    "OPENROUTER_API_KEY", "HUGGINGFACEHUB_API_TOKEN",
)


def python_files() -> list[Path]:
    return sorted(PACKAGE.rglob("*.py"))


def test_there_are_python_files_to_check():
    """Guard against the test silently passing because the glob broke."""
    files = python_files()
    assert len(files) > 20, f"expected the whole package, found {len(files)} files"


@pytest.mark.parametrize("path", python_files(), ids=lambda p: p.name)
def test_no_module_imports_a_model_sdk(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)

    for name in imported:
        root = name.split(".")[0]
        assert root not in FORBIDDEN_IMPORTS, (
            f"{path.name} imports {name!r}. receipts must never call a language model — "
            "see the zero-AI guarantee in README.md. If you need richer AI attribution, "
            "add an importer under receipts/collect/native_analytics.py instead."
        )
        assert name not in FORBIDDEN_IMPORTS, f"{path.name} imports {name!r}"


@pytest.mark.parametrize("path", python_files(), ids=lambda p: p.name)
def test_no_module_references_an_inference_endpoint(path: Path):
    text = path.read_text(encoding="utf-8")
    # The test file listing the hostnames is naturally exempt.
    for host in FORBIDDEN_HOSTS:
        assert host not in text, (
            f"{path.name} references {host!r}, which would mean sending data to a model provider."
        )


@pytest.mark.parametrize("path", python_files(), ids=lambda p: p.name)
def test_no_module_reads_an_inference_api_key(path: Path):
    text = path.read_text(encoding="utf-8")
    for var in FORBIDDEN_ENV_VARS:
        assert var not in text, (
            f"{path.name} reads {var!r}. receipts requires no AI credentials of any kind."
        )


def test_declared_dependencies_contain_no_model_sdk():
    data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    declared = list(data["project"].get("dependencies") or [])
    for group in (data["project"].get("optional-dependencies") or {}).values():
        declared += list(group)

    for spec in declared:
        name = re.split(r"[<>=!~\[\s;]", spec, maxsplit=1)[0].strip().lower()
        normalised = name.replace("-", "_")
        assert normalised not in FORBIDDEN_IMPORTS, (
            f"pyproject.toml declares {spec!r}, which is a model/inference dependency."
        )


def test_the_runtime_dependency_list_stays_small():
    """A tool that companies run on their own source should be easy to audit."""
    data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    runtime = data["project"].get("dependencies") or []
    assert len(runtime) <= 4, (
        f"receipts has {len(runtime)} runtime dependencies. Keep this small: every addition is "
        "something a security review has to clear before the tool can be used."
    )


def test_reports_state_zero_model_cost():
    """The collection report must always claim zero, because it is always zero."""
    from datetime import datetime, timezone

    from receipts.pipeline import CollectionReport

    payload = CollectionReport(started_at=datetime.now(timezone.utc)).to_dict()
    assert payload["llm_calls"] == 0
    assert payload["llm_cost_usd"] == 0.0
