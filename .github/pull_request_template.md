## What this changes

<!-- One or two sentences. -->

## Checklist

- [ ] `pytest -q` passes
- [ ] `ruff check receipts tests` is clean
- [ ] If a metric was added or changed, its glossary definition was updated too
      (all four kinds of prose: plain English, why it matters, how to read it, formula)
- [ ] If a metric was added, it emits `sources` and `exemplars`, or states why it cannot
- [ ] No new runtime dependency (and definitely no AI/model SDK — CI enforces this)
- [ ] If output numbers change, the reason is stated below

## If any number changed, why?

<!-- Numbers changing without explanation is the one thing this project cannot ship.
     If a fix corrects a previously wrong figure, say so and by how much. -->
