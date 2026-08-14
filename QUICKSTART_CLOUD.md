# Quick Start: Cloud & AI Integration

**TL;DR** — receipts computes metrics locally (zero AI), then optionally sends the report to Claude for insights.

## 30 Second Setup

```bash
# 1. Install
pip install repo-receipts

# 2. Get API key from https://console.anthropic.com
export ANTHROPIC_API_KEY="sk-ant-..."

# 3. Analyze a repo
receipts demo                         # see static metrics
receipts collect --repo org/service --out out/

# 4. (Optional) Add AI insights
receipts insights --report out/report.json --output insights.md
```

Then open `out/dashboard.html` or `insights.md`.

## What Gets Sent to Claude?

❌ **Never**: Source code, git history, commit messages  
✅ **Only if you ask**: Aggregated metrics from `report.json`

## Cost

- **metrics**: Free (100% local)
- **insights**: ~$0.03–$0.75 depending on size

## Common Workflows

### Local Team Dashboard (Free)

```bash
receipts collect --org my-org --config config/ --out out/ --per-project
# Open out/*/dashboard.html
```

**Cost**: $0 | **Privacy**: All local

### Add Leadership Summary (Cloud)

```bash
receipts insights --report out/report.json \
  --mode narrative \
  --audience leadership \
  --output summary.md
```

**Cost**: ~$0.10 | **Privacy**: Only aggregated metrics sent

### Monthly Risk Assessment (Cloud)

```bash
receipts insights --report out/report.json \
  --mode risk-assessment \
  --output risks.md
```

**Cost**: ~$0.20 | **Privacy**: Only metrics and findings sent

## Integration with Claude Code

Add to `.claude/settings.json`:

```json
{
  "mcpServers": {
    "receipts": {
      "command": "receipts",
      "args": ["mcp-server"]
    }
  }
}
```

Then in Claude Code:

```
@receipts analyze --org my-org
```

## Documentation

- **Getting started**: See `README.md`
- **Cloud integration**: See `CLOUD_INTEGRATION.md`
- **Development**: See `MAINTENANCE.md`
- **Contributing**: See `CONTRIBUTING.md`
- **Security**: See `SECURITY.md`

## Next Steps

1. ✅ Run `receipts demo` (no setup)
2. ✅ Generate your first report locally
3. ✅ Try `receipts insights` with your API key
4. ✅ Share dashboard with your team

See `CLOUD_INTEGRATION.md` for advanced usage, deployment options, and cost estimates.
