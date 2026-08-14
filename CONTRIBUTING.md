# Contributing to receipts

Thanks for considering it. This project has one unusual rule, and everything else
follows from it.

## The one rule

**No number ships without its evidence.**

Concretely, a metric must carry: a formula a reviewer can re-check by hand, the named
inputs that formula consumed, the sample it covers (including what was excluded and
why), plain-English prose a non-technical reader can follow, and either records a
human can open or an explicit statement of why there are none.

This is enforced by `receipts/evidence.py` and asserted over live output in
`tests/test_metrics.py`. A metric that forgets part of its citation fails the tests
rather than reaching someone's slide. Please do not work around that.

## Getting set up

```bash
git clone https://github.com/OWNER/receipts && cd receipts
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q          # ~700 tests, a few seconds
.venv/bin/receipts demo      # see the output with no token and no network
```

The test suite builds **real git repositories** and runs the real parser against them.
That is deliberate: the failure modes that matter — rename notation, merge commits,
multi-line commit bodies, binary files — are exactly the ones a mocked `git log` would
happily agree with.

## Adding a metric

1. **Write the definition first**, in the right file under `receipts/definitions/`.
   All four kinds of prose are required:
   - `plain_english` — no jargon at all. A test greps for terms like "churn", "p90"
     and "DORA" and rejects them here; put those in `also_known_as` instead.
   - `why_it_matters` — the business consequence.
   - `how_to_read` — what good, bad and *suspicious* values look like.
   - `formula` — a template with named placeholders.
2. **Compute it** in the matching module under `receipts/metrics/`, via `ctx.build(...)`,
   supplying `inputs`, `sample`, `sources` and `exemplars`.
3. **Pick the right tier.** `measured` means counted directly. `proxy` means a stated
   convention stands in for the real thing. `inferred` means it rests on optional
   signals. Anything that is not `measured` must list at least one caveat — the tests
   enforce this.
4. Run `pytest -q`.

An exemplar is not decoration. It is the answer to "which specific thing proves this
number?", and its `why_this_proves_it` should survive being read aloud in a meeting.

## Things that will be declined

- **Any dependency on a language model.** `receipts` never sends your code, commit
  messages or metrics to a model. There is a dedicated CI job
  (`tests/test_no_ai_dependency.py`) that fails the build if an AI SDK, a provider
  hostname, or an inference API key appears anywhere in the package. If you want richer
  AI attribution, add an importer alongside `receipts/collect/native_analytics.py` —
  that reads exports the user already has, and costs nothing.
- **New runtime dependencies**, unless there is no reasonable alternative. There are
  currently two (`requests`, `PyYAML`), and a small list is what lets companies clear
  this through a security review.
- **A metric presented as a measurement when it is an inference.** In particular,
  nothing may imply that git can tell you who wrote a line. It cannot. See
  [CAVEATS.md](CAVEATS.md).
- **Per-person productivity scoring** as a headline feature. The tool does break down
  by individual, because key-person risk is real and useful, but every people metric
  says plainly what it is not for, and per-person evidence packs are not written by
  default. Please keep it that way.

## If your change alters a number

Say so in the pull request, and say by how much. A silent change to an output figure is
the one thing this project cannot ship — someone may already have shown the old number
to their leadership team. If you are correcting a genuine error, that is welcome; just
make the correction visible. (There is a worked example in `CAVEATS.md`: a detection
pattern that silently missed 82% of AI-traced commits.)

## Style

`ruff check receipts tests` should be clean. Match the surrounding code. Comments
explain *why*, not *what* — the existing code leans heavily on that, especially where a
decision looks odd until you know what it is defending against.
