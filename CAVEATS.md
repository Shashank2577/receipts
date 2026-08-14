# Read this before you show anyone an "AI %"

This is the most important document in the repository. It exists because the single number
a leadership room will remember and repeat — *"AI writes X% of our code"* — is a number
this data cannot support, and the gap between what is measurable and what people assume is
measurable is where projects like this lose their credibility.

---

## The one thing to understand

**Git records who committed a change. It does not record who or what wrote each line.**

There is no field, no header, no hidden metadata. A developer who accepted a single
autocomplete suggestion and a developer who generated an entire file are, in git, identical.
Every AI figure in this report is therefore an *inference from an optional side effect*,
not a measurement.

### The defensible sentence

> "At least 35% of commits carry a detectable AI-tool trace."

### The sentence this data cannot support

> "AI wrote 35% of our code."

The first is a floor with a known method behind it. The second is a claim about authorship
that nothing in git can establish. The metric labels in this system are deliberately worded
— "Commits carrying an AI-tool trace (floor)" — so that quoting them out of context still
produces a true statement. A test enforces this
(`tests/test_glossary.py::test_ai_metrics_are_never_presented_as_measurements`).

---

## Three tiers of AI evidence, in order of trustworthiness

### Tier 1 — Commit trace detection (what this tool does: free, full history)

Detects fingerprints that tools leave in commit metadata:

- Claude Code's `Co-Authored-By: Claude <noreply@anthropic.com>` trailer and
  `Generated with Claude Code` marker
- Copilot, Cursor, Aider, Windsurf, Devin, Codex and Gemini CLI attribution patterns
- Any custom `AI-Assisted: <tool>` trailer the organisation chooses to mandate

**This is a floor, and every signal in it is opt-out:**

- Claude Code's trailer is disabled with one setting, or stripped by a git hook. Plenty of
  engineers do exactly that, because they do not want a bot listed as a co-author.
- Cursor and Copilot do not reliably tag commits at all in their default configurations.
- A developer can accept 100% AI-suggested code and commit it with no trace whatsoever.

The gap between the floor and reality is unknown and probably large. Report the floor as a
floor.

#### The detection patterns themselves drift, and that is a live maintenance risk

Worth knowing, because it bit this tool during development. The trailer's *display name*
carries the model, and it changes every time a model ships. All of these appear in the
history of a single repository analysed here:

```
Co-Authored-By: Claude <noreply@anthropic.com>
Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
Co-Authored-By: Claude Opus 4.8 (1M context) <noreply@anthropic.com>
```

The first version of the pattern set required the address to follow "Claude" immediately.
It matched only the first form and **silently missed 623 of 764 AI-traced commits — 82%**.
One repository's figure read 16.7% when the correct answer was 52.7%.

Nothing failed; the number was simply wrong and looked entirely plausible. That is the
characteristic failure mode of fingerprint detection, and the reason to treat a *falling*
AI figure as a possible detection bug before treating it as a change in behaviour.

The patterns now anchor on the email **domain** (`@anthropic.com`), which does not drift,
and `tests/test_config.py` pins every observed real variant plus the human pair-programming
trailers that must never be counted as AI. When a new tool appears in the organisation, add
its pattern and a test alongside it — and re-run history, because the floor moves.

**One useful cross-check:** the tool also scans for AI configuration files committed to the
repository — `CLAUDE.md`, `.cursorrules`, `.github/copilot-instructions.md`, `AGENTS.md`.
Unlike a commit trailer these cannot be switched off without deleting them. A repository
with a tool config file and a near-zero trace rate is strong evidence that **traces are
being suppressed, not that the tool is unused** — and the dashboard raises exactly that
contradiction as a caveat on the headline metric.

### Tier 2 — Tool-native analytics (accurate, but not retroactive)

- **Cursor** (Team/Enterprise) stamps AI-suggested lines locally and matches them against
  committed code, giving a genuine "% of committed code that is AI" per repository and per
  user. Enterprise can map this to specific commits.
- **GitHub Copilot** (Business/Enterprise seats plus the org metrics policy enabled) gives
  suggestion, acceptance and active-user counts at org or team level — good adoption
  signal, not commit-level attribution.

**Neither is retroactive.** They report only from the day telemetry was switched on. There
is no way to reconstruct 2022–2024 usage after the fact: that data was never generated. This
is a hard property of the world, not a gap this tool can close.

**This is the actual lever.** Licensing Cursor or Copilot Business analytics org-wide, or
mandating a commit-trailer standard through a `commit-msg` hook or CI check, converts the
going-forward half of the problem from inference into ground truth. It is a policy and
procurement decision, not an engineering one.

### Tier 3 — Asking a model to classify diffs (deliberately not implemented)

You can feed diffs to a language model and ask "does this look AI-generated". This tool
does not, and the reason is credibility rather than cost: models are not reliably accurate
at this task, least of all on 2022–2023 code written before today's tools and styles
existed. A number that cannot be defended when questioned is worse than no number, because
it spends trust you will need later.

If a sanity check on the floor is genuinely wanted, the right shape is a small stratified
sample with a reported confidence interval — not a full historical sweep. That remains
future work, and it is absent from the report rather than estimated.

---

## Limits that apply to the rest of the report

### Lines of code measure volume, not value

A hard-won hundred-line fix and a thousand lines of boilerplate are indistinguishable here.
Nothing in this report is a basis for comparing individuals' productivity, and every people
metric carries that warning inline.

### Generated and vendored code would otherwise dominate everything

A single `package-lock.json` refresh is tens of thousands of lines nobody wrote. Left in, it
silently swamps every LOC chart, every per-person total and every test ratio. This tool
excludes lock files, vendored trees, build output, generated code, migrations and binaries —
and publishes **the full exclusion list with line counts and reasons** on the Evidence &
limits tab, so a reader who thinks a number looks low can disagree with the rules rather
than with the number.

*Real example from the repositories this was built against:* a repository showed 80,144
additions across four commits. That was an initial platform import, not four days of work.
The exclusion rules and the exemplar links surface that immediately, instead of letting it
read as extraordinary velocity.

### Several delivery metrics are proxies, and are labelled as such

With no deployment or incident system connected:

- **Release cadence** is inferred from landings on the default branch. A team that batches
  merges and releases weekly is over-counted.
- **Change failure rate** and **recovery time** are inferred from how commits are *worded*.
  A team that never writes "fix" looks artificially healthy; a disciplined team that writes
  `fix:` on small corrections looks worse than it is. This is a conversation starter, not a
  reliability measurement.

Each of these is marked `proxy` with reduced confidence, and says so on its own evidence panel.

### Review metrics only see GitHub's review feature

Approval given in a plain comment, over chat, or in person is invisible. A team with a
different review habit scores unfairly low. **Check two or three of the named example pull
requests before treating a low coverage figure as a control failure** — the dashboard
provides them for exactly this reason.

### Squash merges, rebases and force-pushes distort history

Squashing collapses many commits into one and destroys individual authorship inside the
change. Rebases and force-pushes rewrite hashes and dates, so old history can look tidier
or more recent than it was. Squash merges can also make properly reviewed work appear as a
direct push.

### Structure analysis is a scanner, not a parser

Function length, nesting depth and duplication come from a character-level scan that
understands strings and both comment styles, not from a language parser. Reliable for
ordinary code; defeated by macros, generated code and unusual formatting. Treat the trend
as the signal and any single file as a lead to verify.

### Rework is attributed at file level

A file touched again within 21 days counts as rework in proportion to the lines changed on
the second visit. Line-level `git blame` per revision would be more precise and is orders
of magnitude more expensive across four years and hundreds of repositories. The consequence:
legitimate iteration across successive days reads as rework. The 21-day window follows the
published code-churn convention and is configurable.

### Pull request history can be truncated

Pull requests are fetched newest-first up to a page limit. On very busy repositories the
oldest fall outside the window. Every affected repository is named on the Evidence & limits
tab, and every pull-request metric states how many it actually read.

### Only GitHub Actions is read for pipeline metrics

Jenkins, GitLab CI, Azure Pipelines and CircleCI produce nothing. Recorded as
"not measured", never as a clean build record.

---

## This report measures people

At 500 developers, a per-person view of lines, commits and AI usage reads very differently
to the people on it than to the people building it.

Two things are worth acting on before this goes live:

1. **Agree the purpose with HR and legal.** Adoption tracking and performance management
   need different audiences and different access. The distinction is much harder to make
   after the first person has seen themselves ranked.
2. **Expect measurement to change behaviour.** The specific risk here is self-defeating: if
   engineers learn that AI traces are being counted and compared, the rational response is
   to disable the trailer — which destroys the only retrospective AI signal that exists.
   Publishing individual AI leaderboards would quietly dismantle the dataset this report
   depends on.

This tool does not write per-person evidence packs by default, so the sensitive use is not
the easy path. It remains one flag away, and that is a decision worth making deliberately.

---

## What to actually tell leadership

**On the last three or four years.** "We can show excellent, fully sourced analytics on
delivery flow, code health, review process and key-person risk across the whole history. On
AI involvement specifically we can give a defensible *lower bound* from commit traces. The
true figure is almost certainly higher, and no tool can close that gap retrospectively —
the data was never recorded."

**On going forward.** "If we license Cursor or Copilot Business analytics org-wide, or
mandate a commit trailer through CI, we get accurate AI attribution from that date onward.
That is a licensing and policy decision. It is the only thing that converts this from
inference into measurement."

**On everything else in the report.** "These numbers are not estimates. Every one shows its
arithmetic, its sample, what was excluded and why, and links to the specific commits and
pull requests behind it. If you disagree with a figure, the panel behind it will show you
either the arithmetic error or the assumption you disagree with — and the assumptions are
all listed and configurable."
