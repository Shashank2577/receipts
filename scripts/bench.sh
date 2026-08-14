#!/usr/bin/env bash
# Resource benchmark: what does adding a repository actually cost?
#
# Measures wall-clock, peak resident memory and API calls for:
#   1. one new repository on its own, from a cold cache (the marginal cost)
#   2. the full set, so the per-repo cost can be separated from fixed overhead
#
# Usage:  scripts/bench.sh owner/new-repo [owner/existing ...]
#
# Peak memory comes from /usr/bin/time -l (macOS), which reports the real
# high-water mark rather than what the process reports about itself.
set -uo pipefail
cd "$(dirname "$0")/.."

PY=.venv/bin/python
NEW_REPO="${NEW_REPO:-${1:?usage: scripts/bench.sh owner/new-repo [owner/other ...]}}"
shift || true
OTHER_REPOS=("$@")
BENCH_CACHE=".bench-cache"
BENCH_OUT=".bench-out"

rm -rf "$BENCH_CACHE" "$BENCH_OUT"
mkdir -p "$BENCH_OUT"

echo "############ 1. NEW REPO ALONE, COLD CACHE ############"
/usr/bin/time -l $PY -m receipts.cli collect \
  --repo "$NEW_REPO" \
  --cache "$BENCH_CACHE" \
  --out "$BENCH_OUT/single" \
  --org-label "UserService only" \
  2>&1

echo
echo "############ 2. NEW REPO ALONE, WARM CACHE (re-run) ############"
/usr/bin/time -l $PY -m receipts.cli collect \
  --repo "$NEW_REPO" \
  --cache "$BENCH_CACHE" \
  --out "$BENCH_OUT/single-warm" \
  --no-refresh \
  --org-label "UserService only" \
  2>&1

echo
echo "############ 3. ALL REPOS TOGETHER, COLD CACHE ############"
rm -rf "$BENCH_CACHE"
REPO_ARGS=()
for r in "${OTHER_REPOS[@]}" "$NEW_REPO"; do REPO_ARGS+=(--repo "$r"); done
/usr/bin/time -l $PY -m receipts.cli collect \
  "${REPO_ARGS[@]}" \
  --repo "$NEW_REPO" \
  --cache "$BENCH_CACHE" \
  --out "$BENCH_OUT/all" \
  --org-label "Benchmark" \
  2>&1

echo
echo "############ DISK ############"
du -sh "$BENCH_CACHE" "$BENCH_OUT"/* 2>/dev/null
echo
echo "############ CACHE PER REPO ############"
du -sh "$BENCH_CACHE"/* 2>/dev/null
