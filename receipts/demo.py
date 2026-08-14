"""
A self-contained demo, so the first run needs nothing.

The adoption problem for a tool like this is that seeing any output normally
requires a GitHub token, a repository you are allowed to analyse, and a config
file. Most people will not do that to evaluate something. So `receipts demo`
synthesises a small but realistic repository on disk and analyses it: no network,
no credentials, no configuration, deterministic, about five seconds.

The generated history deliberately contains the situations the metrics exist to
find, so the demo dashboard is not a page of zeroes:

  * six contributors, one of whom commits under two email addresses, plus a bot
  * AI commit trailers appearing part-way through and rising, so the adoption
    curve and the before/after comparison both have something to show
  * tests that lag behind product code
  * a dependency lock file, to demonstrate the exclusion rules
  * a file everyone edits, to produce a hotspot
  * work rewritten days later, to produce rework
  * a revert paired to the commit it undoes
  * some evening and weekend commits

Everything here is generated from a fixed seed, so two people running the demo
see the same numbers and can compare notes.
"""

from __future__ import annotations

import random
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

#: Fixed so the demo is reproducible for everyone.
SEED = 20260814

AUTHORS = [
    ("Priya Raman", "priya@example.com"),
    ("Priya Raman", "priya@users.noreply.github.com"),  # same person, second address
    ("Tomas Novak", "tomas@example.com"),
    ("Amara Okafor", "amara@example.com"),
    ("Wei Chen", "wei@example.com"),
    ("Sam Fletcher", "sam@example.com"),
]
BOT = ("dependabot[bot]", "49699333+dependabot[bot]@users.noreply.github.com")

AI_TRAILER = "\n\nCo-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>\n"

MODULES = [
    ("billing", ["invoice", "tax", "credit_note", "dunning", "pricing"]),
    ("accounts", ["user", "session", "permissions", "org", "invite"]),
    ("api", ["routes", "schema", "errors", "pagination", "auth"]),
    ("reporting", ["export", "ledger", "summary", "scheduler"]),
    ("platform", ["queue", "cache", "config", "metrics", "retry"]),
]
SOURCE_FILES = [f"src/{pkg}/{mod}.py" for pkg, mods in MODULES for mod in mods]

#: Everything routes through the API layer, so these become genuine hotspots
#: rather than the whole codebase being one.
HOT_FILES = ["src/api/routes.py", "src/api/schema.py"]

TEST_FILES = {
    path: f"tests/test_{Path(path).stem}.py"
    for path in SOURCE_FILES
    if Path(path).stem in {"invoice", "tax", "user", "session", "routes", "export", "queue",
                           "pricing", "permissions", "ledger"}
}

SUBJECTS = [
    ("feat", "add {thing} handling"),
    ("feat", "support {thing} in the export"),
    ("fix", "correct {thing} rounding"),
    ("fix", "handle missing {thing}"),
    ("refactor", "simplify {thing} lookup"),
    ("chore", "tidy up {thing} imports"),
    ("test", "cover {thing} edge cases"),
    ("docs", "document {thing} behaviour"),
]
THINGS = ["invoice", "tax", "session", "export", "schema", "user", "webhook", "retry"]


def _module_source(path: str, functions: int) -> str:
    """Plausible Python, so the structure scanner has real functions to measure.

    Each function's body is derived from a seed fixed by its path and position, so
    regenerating a module with one more function reproduces the earlier ones byte
    for byte. That matters: without it, every commit would rewrite the whole file
    and git would report a few hundred changed lines for what should be a small
    addition — which would wreck the commit-size, rework and test-ratio numbers
    the demo is meant to illustrate.

    A few functions are deliberately long and deeply nested. A demo where every
    quality metric reads "perfect" teaches the reader nothing.
    """
    stem = Path(path).stem
    lines = [f'"""{stem} handling."""', "", "from __future__ import annotations", ""]
    verbs = ["load", "build", "apply", "check", "render", "sync", "resolve"]
    for index in range(functions):
        local = random.Random(f"{path}:{index}")
        name = f"{stem}_{verbs[index % len(verbs)]}_{index}"
        long_one = local.random() < 0.16
        body_len = local.randint(28, 70) if long_one else local.randint(4, 16)
        lines += [f"def {name}(record, options=None):",
                  f'    """{name.replace("_", " ").capitalize()}."""',
                  "    total = 0"]
        for i in range(body_len):
            depth = 1
            if long_one and i % 7 == 0:
                lines.append("    " * depth + f"if record.get('flag_{i}'):")
                depth += 1
                lines.append("    " * depth + f"for item in record['items_{i}']:")
                depth += 1
                lines.append("    " * depth + "if item.valid:")
                depth += 1
            # Varied statements: identical generated lines would be picked up by the
            # duplication detector and the demo would report copy-paste that is an
            # artefact of this generator rather than a property worth showing.
            stmt = local.choice([
                f"total += record.get('amount_{i}', {i})",
                f"total = max(total, {i} * options.get('scale', 1)) if options else total",
                f"value_{i} = record['field_{i}'].strip() if record.get('field_{i}') else None",
                f"if value_{i} := record.get('opt_{i}'): total += len(str(value_{i}))",
                f"total -= {i} // 3 if total > {i} else 0",
                f"record.setdefault('seen_{i}', []).append({i})",
            ])
            lines.append("    " * depth + stmt)
        lines += ["    return total", ""]
    return "\n".join(lines) + "\n"


def _test_source(stem: str, cases: int) -> str:
    """Test modules with realistic bulk: setup, several assertions, a failure case.

    Real tests are not one-liners, and a generator that writes them as one-liners
    makes the test-to-code ratio look far worse than any real codebase would.
    """
    lines = [f"from src import {stem}  # noqa", "import pytest", "", ""]
    for i in range(cases):
        local = random.Random(f"{stem}:test:{i}")
        lines += [
            f"def test_{stem}_case_{i}():",
            f"    record = {{'amount_{i}': {local.randint(1, 500)}, 'flag_{i}': True,",
            f"              'items_{i}': [], 'field_{i}': 'value-{i}'}}",
            f"    result = {stem}.{stem}_load_0(record)",
            "    assert result is not None",
            f"    assert result >= {local.randint(0, 5)}",
            "    assert isinstance(result, int)",
            "",
            f"def test_{stem}_case_{i}_rejects_missing_input():",
            "    with pytest.raises((KeyError, AttributeError, TypeError)):",
            f"        {stem}.{stem}_load_0(None)",
            "",
        ]
    return "\n".join(lines) + "\n"


def _run(repo: Path, *args: str, env: dict[str, str] | None = None) -> None:
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True,
                            check=False, env=env)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr[:300]}")


def _commit(repo: Path, message: str, author: tuple[str, str], when: datetime) -> str:
    import os

    env = dict(os.environ)
    stamp = when.strftime("%Y-%m-%dT%H:%M:%S%z")
    env.update({
        "GIT_AUTHOR_NAME": author[0], "GIT_AUTHOR_EMAIL": author[1],
        "GIT_COMMITTER_NAME": author[0], "GIT_COMMITTER_EMAIL": author[1],
        "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp,
    })
    _run(repo, "add", "-A", env=env)
    _run(repo, "commit", "-m", message, "--no-verify", "--allow-empty", env=env)
    out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True,
                         text=True, check=True)
    return out.stdout.strip()


def build_demo_repo(destination: Path, months: int = 8) -> Path:
    """Generate the demo repository. Returns the path to it."""
    rng = random.Random(SEED)
    repo = destination / "demo-billing-service"
    if repo.exists():
        import shutil

        shutil.rmtree(repo)
    repo.mkdir(parents=True)

    _run(repo, "init", "--initial-branch=main")
    _run(repo, "config", "commit.gpgsign", "false")
    _run(repo, "config", "user.name", "demo")
    _run(repo, "config", "user.email", "demo@example.com")

    start = datetime.now(timezone.utc).replace(
        hour=10, minute=0, second=0, microsecond=0
    ) - timedelta(days=months * 30)

    # Seed the tree, including a lock file the exclusion rules must ignore.
    (repo / "README.md").write_text("# Demo billing service\n\nGenerated by `receipts demo`.\n")
    (repo / "package-lock.json").write_text(
        "{\n" + "".join(f'  "dep{i}": "1.0.{i}",\n' for i in range(4000)) + "}\n"
    )
    fn_counts: dict[str, int] = {}
    for path in SOURCE_FILES:
        target = repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        fn_counts[path] = rng.randint(3, 7)
        target.write_text(_module_source(path, fn_counts[path]))
    _commit(repo, "feat: initial service skeleton", AUTHORS[0], start)

    day = 0
    line_counter = 0
    test_sizes: dict[str, int] = {}
    recent: list[tuple[str, datetime]] = []
    revert_target: str | None = None
    total_days = months * 30

    while day < total_days:
        day += rng.choice([1, 1, 1, 2, 2, 3])
        if day >= total_days:
            break
        when = start + timedelta(days=day)

        # A handful of evenings and weekends, so the working-pattern metrics have signal.
        hour = rng.choice([9, 10, 11, 11, 14, 15, 16, 16, 17, 21, 22])
        if when.weekday() >= 5 and rng.random() > 0.25:
            continue
        when = when.replace(hour=hour, minute=rng.randint(0, 59))

        author = AUTHORS[rng.randrange(len(AUTHORS))]

        # AI trailers start around a third of the way in and become common, so the
        # adoption curve rises and the before/after split has a real contrast.
        progress = day / total_days
        ai_chance = 0.0 if progress < 0.35 else min(0.62, (progress - 0.35) * 1.7)
        is_ai = rng.random() < ai_chance

        # The API layer is edited far more often than anything else, which is what
        # produces a hotspot rather than uniformly spread change.
        path = rng.choice(HOT_FILES) if rng.random() < 0.22 else rng.choice(SOURCE_FILES)
        prefix, template = SUBJECTS[rng.randrange(len(SUBJECTS))]
        subject = f"{prefix}: " + template.format(thing=rng.choice(THINGS))

        fn_counts[path] = fn_counts.get(path, 4) + rng.randint(1, 2)
        (repo / path).write_text(_module_source(path, fn_counts[path]))
        line_counter += 1

        # Tests, but not on every change — so the test ratio and the coupling metric
        # both have room to move, and AI-traced commits carry slightly fewer.
        test_path = TEST_FILES.get(path)
        if test_path and rng.random() < (0.62 if not is_ai else 0.34):
            target = repo / test_path
            target.parent.mkdir(parents=True, exist_ok=True)
            stem = Path(path).stem
            test_sizes[test_path] = test_sizes.get(test_path, 0) + rng.randint(1, 3)
            target.write_text(_test_source(stem, test_sizes[test_path]))

        message = subject + (AI_TRAILER if is_ai else "")
        _commit(repo, message, author, when)
        recent.append((path, when))

        # Rework: occasionally a module written days ago gets cut back after review.
        # Kept modest on purpose — a demo showing 68% rework would just look broken.
        if len(recent) > 4 and rng.random() < 0.11:
            old_path, old_when = recent[-rng.randint(2, 4)]
            if (when - old_when).days <= 14 and fn_counts.get(old_path, 0) > 3:
                fn_counts[old_path] = max(2, fn_counts[old_path] - rng.randint(1, 2))
                (repo / old_path).write_text(_module_source(old_path, fn_counts[old_path]))
                _commit(repo, f"refactor: simplify {Path(old_path).stem} after review",
                        AUTHORS[rng.randrange(len(AUTHORS))],
                        when + timedelta(hours=rng.randint(1, 6)))

        # One dependency bump by a bot, to prove bots are excluded from people metrics.
        if day > total_days * 0.5 and revert_target is None:
            (repo / "package-lock.json").write_text(
                "{\n" + "".join(f'  "dep{i}": "2.0.{i}",\n' for i in range(4000)) + "}\n"
            )
            _commit(repo, "chore(deps): bump dependencies", BOT, when + timedelta(hours=2))

            # A risky change, reverted two days later, so recovery time is measurable.
            (repo / "src/billing/aggressive_cache.py").write_text(
                _module_source("src/billing/aggressive_cache.py", 6)
            )
            revert_target = _commit(repo, "feat: add aggressive invoice cache",
                                    AUTHORS[2], when + timedelta(hours=4))
            (repo / "src/billing/aggressive_cache.py").unlink()
            _commit(
                repo,
                f'Revert "feat: add aggressive invoice cache"\n\n'
                f"This reverts commit {revert_target}.\n",
                AUTHORS[2],
                when + timedelta(days=2),
            )

        # A couple of feature branches, some left to go stale.
        if rng.random() < 0.06:
            branch = f"feature/{rng.choice(THINGS)}-{day}"
            _run(repo, "branch", branch)

    return repo


def demo_repo_metadata(repo: Path) -> dict[str, str]:
    """Facts about the generated repository, for the run summary."""
    def count(*args: str) -> str:
        out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True,
                             text=True, check=False)
        return str(len(out.stdout.strip().splitlines()))

    return {
        "commits": count("log", "--all", "--format=%H"),
        "branches": count("branch", "--format=%(refname:short)"),
        "authors": count("log", "--all", "--format=%ae"),
    }
