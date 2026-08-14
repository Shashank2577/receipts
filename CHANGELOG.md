# Changelog

Notable changes, newest first. Because this tool produces figures people put in front of
leadership, **any release that changes an output number says so explicitly and by how
much.**

## [Unreleased]

### Added
- `receipts demo` — generates a realistic repository and analyses it with no token, no
  configuration and no network. About ten seconds, deterministic from a fixed seed.
- `--no-api` — collect from the mirror alone. History, branches, landings, reverts and
  all git-derived metrics still work; pull request, review and pipeline metrics report
  "not available" rather than zero. Useful offline, on GitLab or Bitbucket, and without
  a token.
- `--native-analytics DIR` — import Cursor or GitHub Copilot analytics exports. Adds
  three genuinely *measured* AI metrics (`ai.native_acceptance_rate`,
  `ai.native_lines_accepted`, `ai.floor_understatement`) alongside the inferred floor,
  and quantifies how far the floor understates recorded usage.
- `--per-project` — one dashboard per project plus a roll-up, for organisations past
  about 25 repositories.
- A CI job that fails the build if any AI/model dependency, provider hostname or
  inference API key enters the package.

### Changed — **numbers moved**
- **AI trace detection corrected.** The previous pattern required the email address to
  follow "Claude" immediately, so it matched `Co-Authored-By: Claude <...>` but missed
  `Co-Authored-By: Claude Sonnet 5 <...>` and every other form that names the model.
  On a real 903-commit repository it found 141 of 476 AI-traced commits — **it was
  missing 82%**. One repository's figure read 16.7% when the correct answer was 53.8%.
  Patterns now anchor on the `@anthropic.com` domain, which does not drift. If you have
  quoted an AI figure from an earlier run, re-run it.
- **Period comparisons of percentage metrics now report percentage points, not relative
  percent.** A metric moving 0.2% → 27.6% previously displayed "+13,700%", which was
  arithmetically true and useless. It now reads "+27.4 pts".
- **Staleness is measured against the collection timestamp**, not the wall clock, so
  re-rendering a saved report no longer changes the stale-branch and abandoned-change
  figures.
- **Per-scope exclusion totals.** A repository's "what was excluded" statement
  previously quoted organisation-wide totals.

### Fixed
- Test-file detection for .NET and JVM conventions (`Api.Tests/OrderServiceTests.cs`),
  without misclassifying `Latest.java` or `Manifest.java`.
- Methods with no access modifier (`void run()`) were not detected by the structure
  scanner, understating function counts.
- Identity resolution merged a corporate address and a GitHub noreply address into two
  people when it should have been one, inflating contributor counts and flattering the
  bus factor.
- Chart axes no longer render five identical labels on a flat series; a constant series
  states its value instead of drawing an empty box.

### Performance
- Peak memory down **46%** on raw records (10 KB → 4.6 KB per commit): the git log is
  now streamed rather than buffered whole, repeated strings are interned, commits are
  built in a single pass, and dashboard pruning no longer deep-copies the report.
  Verified output-identical across 1,260 git-derived metrics.
