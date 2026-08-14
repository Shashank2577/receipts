# Security

## What receipts touches

- **Reads** your repositories through bare mirror clones in a local cache directory.
  It never writes to a remote: `receipts/collect/clone.py` refuses to run `git push`,
  `git remote add` or `git remote set-url`, and `tests/test_clone.py` asserts it.
- **Reads** the GitHub API for pull requests, reviews, branches and Actions runs.
  Read-only calls only. `--no-api` skips this entirely.
- **Writes** only inside the output directory you name and the mirror cache.

## What it sends, and where

Nothing leaves your machine except authenticated read requests to your own git host.

There is **no language model, no telemetry, no analytics, and no phone-home**. This is
enforced rather than promised: `tests/test_no_ai_dependency.py` fails the build if any
model SDK, inference hostname or AI API key appears in the package, and it runs as its
own CI job.

## Tokens

Resolved in order: `--token`, `$GITHUB_TOKEN` / `$GH_TOKEN`, then `gh auth token`. A
token needs only `repo` (read) and `read:org`. Tokens are never written to output and
are redacted from error messages before they are shown or logged.

## The output contains sensitive material

A generated report includes repository names, commit subjects, file paths, author names
and email addresses, and links to private repositories. `dashboard.html` and
`report.json` should be treated as confidential to the same degree as the source code
they describe. Think before attaching one to an email thread.

## Reporting a vulnerability

Please use GitHub's private vulnerability reporting on this repository rather than
opening a public issue. A response can be expected within a week.

Particularly interested in: any path where a token could be written to output, any way
a crafted commit message or file path could inject script into the generated dashboard
(the payload is JSON-encoded inside a `<script type="application/json">` block and
tested for exactly this), and anything that causes writes to a source repository.
