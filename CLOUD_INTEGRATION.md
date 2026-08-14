# Cloud Integration & AI-Assisted Analysis

This guide explains how to integrate `receipts` with Claude API (via Codex or direct API) to add AI-powered insights on top of the evidence-backed metrics.

## Overview

While `receipts` deliberately computes all metrics without language models (zero AI calls, zero cost), you can optionally layer AI analysis on top:

- **Static metrics** (computed by receipts): delivery flow, code health, test coverage, team patterns
- **AI insights** (optional layer): context-aware findings, anomaly explanations, recommended actions, narrative summaries

The AI layer reads the **static report** (`report.json`) and generates insights — no access to source code, no re-analysis of git history.

## Architecture

### Local (Offline)

```
User → receipts CLI → report.json → dashboard.html
       (all metrics from git + GitHub API only)
```

### With Claude API (Cloud-Enabled)

```
User → receipts CLI → report.json → API request to Claude → insights → enhanced dashboard/export
                     (static metrics)              (context analysis)
```

## Setup

### Prerequisites

1. **receipts installed**: `pip install repo-receipts`
2. **Claude API key**: Get from [Anthropic Console](https://console.anthropic.com)
3. **Python 3.10+**

### Environment Configuration

```bash
export ANTHROPIC_API_KEY="sk-ant-..."
```

Or set in your shell profile:

```bash
# ~/.zshrc or ~/.bashrc
export ANTHROPIC_API_KEY="sk-ant-..."
```

## Usage Patterns

### Pattern 1: Generate Narrative Summaries

Explain findings to non-technical stakeholders:

```bash
receipts collect --repo your-org/service --out out/
receipts insights --report out/report.json --mode narrative --output out/summary.md
```

Output: Markdown document with human-readable context, recommended actions, and anomaly explanations.

### Pattern 2: Risk Assessment

Identify key risks and hotspots with AI context:

```bash
receipts insights --report out/report.json --mode risk-assessment \
  --scope repo:your-org/service
```

Output: Prioritized risk list with explanations and suggested mitigations.

### Pattern 3: Trend Analysis

Explain metric changes over time:

```bash
receipts insights --report out/report.json \
  --split-at 2024-01-01 \
  --mode trend-analysis
```

Compare before/after with AI-generated explanations for changes.

### Pattern 4: Batch Organization Analysis

Generate insights for an entire organization at scale:

```bash
receipts collect --org your-org --config config/ --out out/ --per-project

# Generate insights for each project
for report in out/*/report.json; do
  receipts insights --report "$report" --mode summary --output "${report%/*}/summary.md"
done
```

## Integration with Codex / Claude Code

### Via Claude Code MCP (Recommended)

If you're using Claude Code or the Claude IDE extension, `receipts` can be integrated as an MCP server:

```bash
# In your Claude Code settings (~/.claude/settings.json or .claude/settings.json)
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
@receipts analyze org:your-org-name
@receipts find-risks metric:quality.rework_rate threshold:20%
@receipts compare --before 2024-01-01 --after 2024-06-01
```

### Via Codex API (Direct)

Use the Claude API directly in custom scripts:

```python
import anthropic
import json

client = anthropic.Anthropic(api_key="sk-ant-...")

# Read the receipts report
with open("out/report.json") as f:
    report = json.load(f)

# Ask Claude for insights
message = client.messages.create(
    model="claude-opus-5",  # or claude-sonnet-5
    max_tokens=2048,
    messages=[
        {
            "role": "user",
            "content": f"""
            Analyze this engineering metrics report and provide actionable insights:
            
            {json.dumps(report['findings'], indent=2)}
            
            Focus on:
            1. Top 3 risks
            2. Recommended actions
            3. Positive trends
            """
        }
    ]
)

print(message.content[0].text)
```

## Advanced: Custom Insight Plugins

Create custom analysis using receipts + Claude:

```python
from receipts.model import Report
import anthropic

def analyze_team_patterns(report_path: str):
    """Generate team dynamic insights from a receipts report."""
    
    report = Report.load(report_path)
    client = anthropic.Anthropic()
    
    # Extract relevant metrics
    team_data = {
        "contributors": report.team_metrics(),
        "working_patterns": report.pattern_metrics(),
        "bus_factor": report.bus_factor(),
    }
    
    # Ask Claude for context
    response = client.messages.create(
        model="claude-opus-5",
        max_tokens=1024,
        messages=[
            {
                "role": "user",
                "content": f"What does this team composition tell us about risk and resilience? {team_data}"
            }
        ]
    )
    
    return response.content[0].text
```

## Deployment Options

### Option 1: Local Only (Recommended for Privacy)

All metrics computed locally. Optionally send only the **report.json** to Claude for insights.

**Pros:**
- All source code stays local
- Zero git history sent to cloud
- One API call per insight request
- Pay only for insights you ask for

**Cons:**
- Need to manage API keys locally
- No real-time streaming

### Option 2: Cloud Worker (for Scale)

Deploy receipts collection to a cloud service, insights generated by Claude:

```bash
# On a server or CI runner
docker run -e GITHUB_TOKEN -e ANTHROPIC_API_KEY \
  receipts:latest \
  collect --org your-org --out /output/

# Results pushed to S3 / database
```

**Pros:**
- Runs on schedule
- Scales to large orgs
- Results centrally stored

**Cons:**
- Requires infrastructure
- GitHub tokens need rotation

### Option 3: Hybrid (Recommended for Teams)

- Developers run `receipts collect` locally (all metrics computed locally)
- Team lead runs `receipts insights` to generate summaries
- Results stored in shared drive / Slack channel

```bash
# Developer: generate local report
receipts collect --repo my-service --out out/

# Team lead: add insights
receipts insights --report out/report.json --output insights.md
```

## Cost Estimation

Assuming Claude Opus 5 pricing (~$15 / 1M input tokens):

| Scenario | Tokens | Cost |
|----------|--------|------|
| Single repo narrative | ~2k input | ~$0.03 |
| Org risk assessment (100 repos) | ~50k input | ~$0.75 |
| Trend analysis (quarterly) | ~5k input | ~$0.08 |
| Monthly team insights | ~10k input/mo | ~$0.15/mo |

**Compare to**: $300 traditional metrics platform subscriptions. Receipts reduces per-run costs from $300 to $0.03.

## Privacy & Security

### What Claude Sees

When using `receipts insights`:
- ✅ **Visible**: Aggregated metrics (lead times, code health scores, contributor counts)
- ✅ **Visible**: Metric definitions and thresholds
- ❌ **Never sent**: Source code
- ❌ **Never sent**: Git history or commit messages
- ❌ **Never sent**: Private repository names (unless you include them)

### Token Management

```bash
# Best practice: use environment variables
export ANTHROPIC_API_KEY="sk-ant-..."

# Verify no keys in output
receipts collect --repo org/service --out out/
grep -r "sk-ant" out/ || echo "✓ No keys in output"
```

### Audit Trail

All API calls are logged:

```bash
receipts collect --repo org/service --out out/ --log-level debug
# See requests/responses in ~/.receipts/logs/
```

## Examples

### Example 1: Executive Summary

Generate a one-page summary for leadership:

```bash
receipts collect --org my-org --config config/ --out out/ --per-project --packs

receipts insights --report out/report.json \
  --mode executive-summary \
  --audience leadership \
  --output out/executive-summary.md
```

### Example 2: Performance Improvement Plan

Identify specific improvements with Claude:

```bash
receipts verify --report out/report.json \
  --metric quality.rework_rate \
  --scope org:my-org > rework.txt

cat rework.txt | \
  receipts insights --mode improvement-plan --input-file rework.txt
```

### Example 3: Team Health Check

Monthly check-in with AI context:

```bash
#!/bin/bash
# run monthly
receipts collect --org my-org --out out/monthly-$(date +%Y-%m)
receipts insights --report out/monthly-*/report.json --mode team-health
```

## Troubleshooting

### "No module named anthropic"

```bash
pip install anthropic
```

### API key not found

```bash
# Check environment variable
echo $ANTHROPIC_API_KEY

# If empty, set it
export ANTHROPIC_API_KEY="sk-ant-..."
```

### Rate limits

Anthropic API rate limits: 50 requests/minute for most accounts.

```bash
# Add delay between requests
for report in reports/*.json; do
  receipts insights --report "$report" --output "${report%.json}.md"
  sleep 2  # 2 second delay
done
```

## Next Steps

1. **Try local first**: `receipts demo` → see static metrics
2. **Get API key**: [Anthropic Console](https://console.anthropic.com)
3. **Run a single insight**: `receipts insights --report <report.json>`
4. **Integrate into your workflow**: Add to weekly reports, CI/CD, dashboards

## Questions?

- API docs: [Anthropic Docs](https://docs.anthropic.com/)
- receipts docs: See README.md and MAINTENANCE.md
- Issues: [GitHub Issues](https://github.com/OWNER/receipts/issues)
