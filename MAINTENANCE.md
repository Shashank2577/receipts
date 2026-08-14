# Maintenance & Development

## Project Status

`receipts` is actively maintained. The project focuses on:
- Accurate, evidence-backed engineering metrics
- Honest representation of limitations
- Zero external AI dependencies
- Maintainability and clarity over feature bloat

## Maintenance Team

Currently maintained by [Shashank Saxena](https://github.com/shashank2577).

Community contributions are welcome and valued. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Release Process

### Versioning

Follows [Semantic Versioning](https://semver.org/):
- `MAJOR`: breaking changes to metrics, CLI interface, or output format
- `MINOR`: new metrics, new commands, new output formats (backward compatible)
- `PATCH`: bug fixes, documentation, performance improvements

### Release Steps

1. Update version in `pyproject.toml`
2. Update `CHANGELOG.md` with summary of changes
3. Create a git tag: `git tag vX.Y.Z`
4. Push tag to GitHub: `git push origin vX.Y.Z`
5. CI/CD builds and publishes to PyPI automatically

### CI/CD Pipeline

`.github/workflows/ci.yml` runs:
- Unit tests (575 tests, ~2.5s)
- Zero-AI enforcement test (`tests/test_no_ai_dependency.py`)
- Linting and type checking
- Glossary validation
- Publish to PyPI on tag

## Architecture

### Core Components

| Module | Purpose |
|--------|---------|
| `receipts/evidence.py` | Citation contract: every metric must carry evidence |
| `receipts/model.py` | Normalized records and drill-down filtering |
| `receipts/collect/` | Read-only git + GitHub API acquisition |
| `receipts/metrics/` | Metric computation (8 families, 54 metrics) |
| `receipts/definitions/` | Plain-English metric definitions |
| `receipts/export/` | Dashboard, CSV, Markdown evidence pack generation |
| `receipts/cli.py` | Command-line interface |
| `dashboard/src/` | Dashboard UI (bundled into HTML) |

### Design Decisions

**Why no language model?**
- Metrics must be defensible and reproducible
- No per-run cost or vendor lock-in
- No token consumption tracking overhead

**Why filter-based drill-down?**
- A median of medians is not a median
- Org-wide numbers must re-run the same metric code over filtered records
- This prevents the cascade of approximation errors

**Why real git repositories in tests?**
- Failure modes matter: rename notation, merge commits, binary files, multi-line bodies
- Mocking would let false assumptions slip through

## Development Workflow

### Local Setup

```bash
git clone https://github.com/OWNER/receipts && cd receipts
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q          # run all tests
.venv/bin/receipts demo      # see live output
```

### Adding a Metric

1. Write the `Definition` in `receipts/definitions/` (all four prose types required)
2. Compute in `receipts/metrics/` using `ctx.build(...)` with `inputs`, `sample`, `sources`
3. Add test cases in `tests/test_metrics.py`
4. Run tests — they will fail if evidence is missing

### Code Style

- Python 3.10+
- Type hints required for public functions
- No external model SDKs (enforced by CI)
- Prioritize clarity over cleverness
- Comment only non-obvious decisions

## Testing

### Test Coverage

- **Unit tests**: Individual metrics, computation, edge cases
- **Integration tests**: Real git repositories, live GitHub API (with fixtures)
- **Zero-AI enforcement**: Prevents model SDK imports and API keys in the codebase
- **Glossary validation**: Plain-English definitions checked for jargon

### Running Tests

```bash
.venv/bin/pytest -q              # all tests
.venv/bin/pytest tests/test_metrics.py -v    # verbose
.venv/bin/pytest -k "rework"     # filter by name
.venv/bin/pytest --lf            # last failed
```

### Benchmarking

```bash
bash scripts/bench.sh             # measure real performance
```

## Known Limitations

**Deliberately not implemented** (see `README.md`):
- Issue-tracker linkage (story points, defect reopen rate)
- Incident-system linkage (real DORA failure/recovery)
- Cursor/Copilot native analytics import
- Stylometric AI-authorship detection

**Structural constraints** (see `README.md`):
- Structure analysis is brace-and-indent scanner, not parser
- Rework is file-level, not line-level
- Only GitHub Actions for pipeline metrics
- Git records *who committed*, not *who wrote each line*

## Performance & Scaling

See `README.md` for measured costs and projections.

**Key constraint**: Memory. The whole record set is held in one process so any scope can be recomputed from raw records (what makes drill-down defensible).

- 1 project (12 repos): 399 MB, 12 min
- 10 projects: 3.5 GB, 1.6 h
- 25 projects: **8.7 GB**, 4.1 h

**Recommended approach**: Run per-project, or on a server for org-wide passes.

## Dependencies

### Core Dependencies

Keep minimal. Current dependencies:
- `PyYAML` — config parsing
- `requests` — GitHub API
- `jinja2` — dashboard template rendering

No language model SDKs. Zero external AI dependencies (enforced).

### Development Dependencies

- `pytest` — testing
- `pytest-cov` — coverage
- `hatch` — build

## Security Considerations

See [SECURITY.md](SECURITY.md) for full details.

**What receipts touches:**
- Reads bare mirror clones (never writes to remote)
- Reads GitHub API (read-only)
- Writes only to output and cache directories

**What it sends:**
- Nothing leaves your machine except authenticated read requests

**What it does NOT do:**
- No language model calls (enforced by CI)
- No telemetry or analytics
- No phone-home
- Never writes tokens to output

## Deprecation Policy

Breaking changes are marked `MAJOR` version bumps and should be rare.

If a metric or command is deprecated:
1. Announce in `CHANGELOG.md`
2. Print a deprecation warning when used
3. Keep working for at least 2 minor releases
4. Remove in the next `MAJOR` version

## Roadmap

**Not planned** (see `README.md` Known limits):
- Stylometric AI detection
- Per-line rework tracking (too expensive at scale)
- Non-GitHub platforms (currently GitHub only)

**Possible future work**:
- Cloud integration for large-scale orgs
- Real-time metrics streaming
- Integration with incident-tracking systems
- Better support for monorepos

See GitHub issues for community-requested features.

## Questions?

- **Usage**: See `README.md` and `receipts verify --help`
- **Contributing**: See `CONTRIBUTING.md`
- **Security**: See `SECURITY.md`
- **Issues**: [GitHub Issues](https://github.com/OWNER/receipts/issues)
