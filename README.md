# receipts

> Show me the receipts.

**Engineering metrics for leadership, where every number ships with the evidence behind it.**

[![CI](https://github.com/OWNER/receipts/actions/workflows/ci.yml/badge.svg)](https://github.com/OWNER/receipts/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/downloads/)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-green)](LICENSE)
[![AI calls: zero](https://img.shields.io/badge/AI%20calls-zero-brightgreen)](#zero-ai-and-that-is-enforced)

Point it at one repository or three hundred. It reads git and your host's API — no
language model, no API key, nothing leaving your machine — and produces a dashboard,
CSV tables and Markdown evidence packs covering delivery flow, code health, AI-tool
adoption, key-person risk, review process, working patterns and pipeline health.

Try it right now, with no token, no config and no network:

```bash
pip install repo-receipts
receipts demo
```

That generates a realistic repository, analyses it, and opens a dashboard in about ten
seconds. Then point it at your own code:

```bash
receipts collect --repo your-org/your-service --out out/
```

## Why another engineering-metrics tool

Because the usual failure is not bad maths, it is unfalsifiable numbers. A dashboard
says "churn is 24%" and nobody in the room can tell whether that is real, what it
counted, or what it excluded — so either everyone nods, or nobody believes any of it.

In `receipts`, every figure carries the arithmetic that produced it, the specific
commits and pull requests behind it, the sample it covers, its assumptions, its
caveats, and a plain-English explanation written for someone who has never opened a
terminal. Click any number and you get all of it, with links straight to the records.

That is not a convention maintainers try to follow. It is enforced in
`receipts/evidence.py` and asserted over live output in the test suite: a metric that
forgets part of its citation fails the tests instead of reaching a slide.

## Zero AI, and that is enforced

`receipts` never sends your code, commit messages or metrics to a language model.
Every number comes from `git log` and your host's API. No API key, no per-run cost, no
inference traffic, nothing to clear with a security review beyond two ordinary
dependencies.

That promise is a CI job, not a sentence: [`tests/test_no_ai_dependency.py`](tests/test_no_ai_dependency.py)
fails the build if any model SDK, provider hostname or inference API key appears
anywhere in the package. Runs report `0 language-model calls, $0.00` because it is
literally true.

If you *do* have real AI telemetry, `--native-analytics` imports Cursor or GitHub
Copilot exports you already have, and tells you how far the inferred floor was
understating reality. Still zero model calls.

---

## Installing

```bash
pip install repo-receipts        # the command is `receipts`
```

From a checkout, for development:

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
```

The distribution is called `repo-receipts` because the bare `receipts` name on PyPI was
taken in 2014 by an unrelated, long-abandoned project. The command, the import name and
the repository are all `receipts`.

## Quick start

```bash
receipts demo                                          # no token, no network
receipts collect --repo your-org/your-service --out out/
receipts collect --org your-org --config config/ --out out/ --per-project --packs
```

Then open `out/dashboard.html`. It is a single self-contained file — no server, no CDN,
no sibling assets. Email it, drop it in a shared drive, open it on a plane.

Authentication resolves in this order: `--token`, then `$GITHUB_TOKEN` / `$GH_TOKEN`,
then whatever `gh auth token` returns. If you already use the `gh` CLI, there is nothing
to set up.

### A whole organisation, grouped into projects

```bash
receipts collect \
  --org your-org \
  --config config/ \
  --out out/ \
  --per-project \
  --packs
```

`--per-project` writes one dashboard per project plus a roll-up. Use it beyond about 25
repositories: a single file covering 300 repositories would be hundreds of megabytes and
would not open.

---

## The commands

| Command | What it does |
|---|---|
| `collect` | Read repositories, compute every metric for every scope, write every artefact. |
| `render` | Rebuild the dashboard and exports from a saved `report.json`. No network. |
| `export` | Write the CSV bundle or a Markdown evidence pack for one chosen scope. |
| `verify` | Print one metric's complete derivation — formula, inputs, sample, assumptions, caveats, and every underlying record. |
| `glossary` | Print the plain-English definition of every metric. |
| `demo` | Generate a realistic repository and analyse it. No token, no network. |

`verify` is the command that settles arguments:

```bash
receipts verify \
  --report out/report.json \
  --metric quality.rework_rate \
  --scope repo:your-org/your-service
```

```
Rework rate: new code rewritten within 21 days: 14.1%
quality.rework_rate  ·  confidence medium  ·  proxy

ARITHMETIC
  51,456 lines rewritten within 21 days / 364,128 lines added = 14.1%

STRONGEST EVIDENCE
  1. PlatformArchitecture.md: 1,069 lines written on 29 May were rewritten
     5 days later
     Both commits are named and linkable: "feat: initial platform drop"
     (4382c3ee, A. Developer) put the lines in, and "chore: remove unused
     scaffolding" (e046bb61) took them out again.
```

---

## What you get

### Four levels of drill-down, all arithmetically sound

```
organisation  →  project  →  repository  →  individual
```

Drill-down is implemented as **filtering the raw record set**, never as averaging other
scopes' results. A median of medians is not a median, and a leadership number built that
way collapses the moment someone recomputes it. Every scope re-runs the same metric code
over its own commits, so a repository's figure is the identical calculation to the org
figure above it. `tests/test_report.py` asserts this directly.

### 54 metrics across 8 families

| Family | Covers |
|---|---|
| **Delivery flow** | Lead time (p50/p90), time to first review, release cadence, change failure rate, recovery time, work in progress, stalled changes |
| **Output and activity** | Commits, lines added/removed/net, active days, commit size, work composition (feature/fix/refactor/chore), trivial-change share |
| **Code health** | Rework rate, test ratio, test coupling, hotspot concentration, oversized changes, long functions, nesting depth, duplication, comment density |
| **AI adoption** | Traced-commit share, traced-line share, adopter share, tool concentration, rework gap, test-ratio gap, size gap, tool config files present |
| **People and knowledge** | Active contributors, bus factor, top-contributor share, newcomer share, single-owner files, retention |
| **Review and process** | Review coverage, self-merge share, change size, reviewer load, direct pushes, stale branches, branch count |
| **Working patterns** | Out-of-hours share, weekend share, peak hour, burstiness |
| **Build and pipeline** | Check failure rate, pipeline duration, runs per week |

### The evidence drawer

Every tile on the dashboard is a button. Pressing it opens a panel containing:

- **What this number means** — no jargon at all.
- **Why it matters** — the business consequence.
- **How to read it** — what good, bad and *suspicious* values look like.
- **The arithmetic, with the real numbers** — e.g. `0 merged pull requests with a review / 180 merged = 0%`.
- **What was counted** — sample size, coverage percentage, and every exclusion with its reason.
- **Strongest evidence** — the heaviest actual records, ranked, each with a sentence explaining *why it proves the number* and a link straight to the commit, pull request or file on GitHub.
- **Assumptions** and **what this number cannot tell you**.
- **Take this away** — copy the metric as JSON, or the exact `verify` command.

### Findings, chosen by rule

The Overview tab leads with findings selected by fixed thresholds (visible on the
Evidence & limits tab), so the same data always yields the same findings and nobody has
to wonder whether one appeared because the report was regenerated. Each names the
narrowest scope where it is true — a repository someone can act on, not "the org" — and
each carries a recommended action.

### Before / after comparison

Splits the window at the median commit (or at `--split-at YYYY-MM-DD`, e.g. an AI tool
rollout date) and compares both halves using the same code over filtered records.
Deliberately shows velocity **next to** rework, test ratio and review coverage, because
velocity alone is the half-truth an AI-productivity case usually rests on.

### Exports

| Artefact | Purpose |
|---|---|
| `dashboard.html` | Single self-contained file. Light and dark. Prints to PDF. |
| `report.json` | Complete, re-renderable record of a point in time. |
| `csv/metrics.csv` | One row per metric per scope, with formula, inputs, sample and coverage. |
| `csv/evidence.csv` | One row per cited record, with its link. "Show me the commits behind that number" is a filter. |
| `csv/contributors.csv` | Per-person commit and line totals. |
| `csv/glossary.csv` | All 54 definitions as a standalone reference. |
| `evidence-packs/*.md` | Per-scope Markdown review document, designed to survive scrutiny in a meeting. |

---

## Configuration

Everything has a working default; a run with no config at all produces correct output.
Config files supply the parts that are genuinely local knowledge.

```
config/
  projects.yaml        repo → project mapping (GitHub has no such concept on Team plan)
  identities.yaml      force-merge one person's git addresses when inference can't
  path_rules.yaml      extra path patterns to exclude from line counts
  thresholds.yaml      override any judgement call (rework window, size limits, …)
  ai_signatures.yaml   extra AI-tool fingerprints, e.g. a mandated AI-Assisted: trailer
  licensed_seats.yaml  who holds which AI licence, to compare seats against adoption
```

`projects.yaml` is the important one — it is what creates the project layer GitHub does
not give you:

```yaml
projects:
  Billing platform:
    description: Customer billing and invoicing.
    owner: Payments group
    repos:
      - yourorg/billing-api
      - yourorg/billing-worker
```

Repositories not listed still appear, grouped under "Unassigned repositories", so a stale
mapping is visible rather than silently shrinking the report.

Every threshold in force is printed on the Evidence & limits tab and in every evidence
pack, so a reader can disagree with a number by disagreeing with the setting behind it.

---

## Cost and runtime

- **No language model is used at all.** Every metric comes from `git log` and the GitHub
  API. The dashboard reports `0 language-model calls, $0.00` because that is the truth.
- Line-level history comes from a **bare mirror clone** plus one `git log --numstat` pass,
  not the API. The API has no efficient endpoint for "lines per author per month across
  full history" — you would need one request per commit, which does not survive 500
  developers × 4 years × 300 repositories.
- The three real repositories used to build this (≈98 MB, 5,597 commits, 38 contributors)
  collected in **196 seconds** using 27 GraphQL and 6 REST calls.
- Mirrors are cached, so re-runs fetch only what is new. `--no-refresh` skips fetching
  entirely; `--since 2023-01-01` shallow-clones for a much faster first run at the cost
  of truncating older history (which is then stated in the report).
- Scaling levers: `--skip-structure`, `--max-pr-pages`, `--max-structure-files`,
  `--per-project`.

---

## Read this before showing anyone an "AI %"

`CAVEATS.md` is the most important document here. The short version:

Git records **who committed a change, not who or what wrote each line.** Every AI figure
in this report counts only work where a tool chose to leave a trace in commit metadata,
and every one of those traces can be switched off in a single setting. The true figure is
higher by an unknown margin.

So the defensible sentence is *"at least 35% of commits carry a detectable AI-tool
trace"*. The sentence this data cannot support — and the one a room will remember — is
*"AI wrote 35% of our code"*. The metric labels, the plain-English text and the caveats
are all worded so that quoting any of them out of context still produces a true statement.
A test enforces it (`tests/test_glossary.py::test_ai_metrics_are_never_presented_as_measurements`).

---

## Safety and privacy

- **Source repositories are never modified.** Only bare mirror clones in a local cache
  directory are created, and `receipts/collect/clone.py` refuses to run any git command
  that writes to a remote.
- Tokens are never written to output and are redacted from error messages.
- Bot accounts are excluded from every people metric. Identity merging is conservative:
  a distinctive full name merges two addresses, a bare first name does not, because
  collapsing every "chris" in a 500-person organisation would understate key-person risk.
- The report breaks down to individual contributors, and every people metric says
  plainly what it is not for. `data_quality.governance_note` — shown on the People tab
  and in every evidence pack — recommends agreeing the audience with HR and legal before
  publishing. Per-person evidence packs are **not** written by default, so the sensitive
  use is not the easy path.

---

## Development

```bash
.venv/bin/pip install pytest
.venv/bin/python -m pytest -q          # 575 tests, ~2.5s
```

The suite builds **real git repositories** and runs the real parser against them, because
the failure modes that matter — rename notation, merge commits, multi-line commit bodies,
binary files — are exactly the ones a mocked `git log` would happily agree with.

Structure:

```
receipts/
  evidence.py       the citation contract every metric must satisfy
  definitions/      plain-English prose, one file per family
  glossary.py       metric registry
  model.py          normalised records; drill-down is filtering
  pathrules.py      which lines count and which are somebody else's
  identity.py       merging one person's several git addresses
  collect/          read-only git + GitHub acquisition, static analysis
  metrics/          one module per family, all returning cited metrics
  report.py         scope tree, findings, data-quality statement
  export/           dashboard bundle, CSV, Markdown packs
  cli.py            the command line
dashboard/src/      styles.css, app.js, index.html (inlined at build time)
```

### Adding a metric

1. Add a `Definition` to the right file in `receipts/definitions/` — all four kinds of
   prose are required, and the tests check the plain-English field for jargon.
2. Compute it in the matching `receipts/metrics/` module via `ctx.build(...)`, supplying
   `inputs`, `sample`, `sources` and `exemplars`.
3. Run the tests. `test_metrics.py` will fail if the metric has no definition, no sources,
   no stated reason for having none, or is a proxy with no caveats.

---

## Known limits

- **Roadmap, deliberately not faked.** Issue-tracker linkage (story points, defect reopen
  rate), Cursor/Copilot native analytics import, and incident-system linkage for real DORA
  failure and recovery rates are all specified but not collected. They are absent from the
  report rather than estimated.
- Only GitHub Actions is read for pipeline metrics. Jenkins, GitLab CI, Azure Pipelines
  and CircleCI show nothing — recorded as "not measured", never as a clean build record.
- Structure analysis is a brace-and-indent scanner, not a language parser. Reliable for
  ordinary code, defeated by macros and unusual formatting; labelled `proxy` throughout.
- Rework is attributed at file level, not line level. Line-level `git blame` per revision
  is orders of magnitude more expensive across four years and hundreds of repositories.
  The consequence is stated in the metric's caveats.
- Stylometric AI-authorship detection is intentionally **not** implemented. It is
  research-grade, fragile, and would not survive scrutiny in a leadership meeting.

---

## Measured cost

Benchmarked with `scripts/bench.sh` on an Apple Silicon laptop. Peak memory is the real
high-water mark from `/usr/bin/time -l`, not what the process reports about itself.

### Adding one repository

A small service repository (408 KB, 68 commits, 24 pull requests):

| | Cold cache | Warm cache (re-run) |
|---|---|---|
| Wall clock | **7.8 s** | **5.6 s** |
| Peak memory | 62 MB | 62 MB |
| GitHub API | 2 GraphQL + 1 REST | 2 GraphQL + 1 REST |
| Model tokens | **0** | **0** |
| Mirror on disk | 532 KB | reused |

Marginal cost against the existing three: **+8 seconds**. Time tracks repository *history*,
not file count — the three larger repositories (20–46 MB, 1.5–4.8k commits) take roughly
50–60 s each.

### All four together

| | |
|---|---|
| Wall clock | 195 s |
| Peak memory | 163 MB |
| GitHub API | 29 GraphQL + 7 REST |
| Model tokens | **0** |
| Mirror cache | 104 MB |
| Output | 32 MB (12 MB `report.json`, 5.9 MB dashboard, CSVs, packs) |

**No language model is used anywhere.** Every metric comes from `git log` and the GitHub
API, so the AI-token cost of any run, at any scale, is zero. The dashboard prints
`0 language-model calls, $0.00` because that is literally true.

### Projected to your scale

Derived from the measured 12.7 KB of retained data per commit and ~49 s per repository:

| Scale | Commits | Peak memory | Time (single process) | Mirror disk |
|---|---:|---:|---:|---:|
| 1 project (12 repos) | 28k | 399 MB | 12 min | 0.3 GB |
| 10 projects (120 repos) | 285k | 3.5 GB | 1.6 h | 3.0 GB |
| 25 projects (300 repos) | 712k | **8.7 GB** | 4.1 h | 7.6 GB |

**The memory figure is the real constraint, and it is a genuine limit.** The whole record
set is held in one process so that any scope can be recomputed from raw records rather than
from summaries — the design decision that makes drill-down defensible. At 300 repositories
that costs roughly 9 GB.

Three honest options:

1. **Run per project** (recommended). One `collect` per project is ~400 MB and ~12 minutes,
   and gives each project owner their own dashboard and evidence pack. This is how the tool
   is meant to be used day to day.
2. **Run the org-wide pass on a server.** 9 GB is unremarkable for a build agent, and it is
   an overnight batch, incremental afterwards.
3. **Bound the window** with `--since 2024-01-01`. Memory falls roughly in proportion to the
   commits retained, and the truncation is stated in the report rather than hidden.

What will *not* work is merging per-project `report.json` files into an org roll-up: org
figures like a median lead time or a bus factor cannot be reconstructed from project
summaries without becoming a median of medians, which is exactly the error this system is
built to avoid. An org number requires an org-wide pass.
