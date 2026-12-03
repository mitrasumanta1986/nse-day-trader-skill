#!/usr/bin/env bash
# Dispatch a workflow from outside GitHub.
#
# GitHub's own `schedule:` trigger is best-effort: during load it delays runs and
# silently drops them, so the 5-minute feed can go hours without running. Any
# cron you control (cloud scheduler, a VPS, Windows Task Scheduler via
# dispatch_workflow.bat) can call this instead and the workflow runs on time.
#
# Usage:  GH_DISPATCH_TOKEN=... ./tools/dispatch_workflow.sh [live.yml] [master]
#
# The token is a fine-grained PAT for this repository with
# "Actions: Read and write". Nothing else is needed - the workflow itself still
# uses the repo's own GITHUB_TOKEN.

set -euo pipefail

workflow=${1:-live.yml}
ref=${2:-master}
repo=${GITHUB_REPOSITORY:-mitrasumanta1986/nse-day-trader-skill}
token=${GH_DISPATCH_TOKEN:?set GH_DISPATCH_TOKEN to a fine-grained PAT with Actions: write on $repo}

curl -fsS -X POST \
  -H "Authorization: Bearer $token" \
  -H "Accept: application/vnd.github+json" \
  -H "X-GitHub-Api-Version: 2022-11-28" \
  "https://api.github.com/repos/$repo/actions/workflows/$workflow/dispatches" \
  -d "{\"ref\":\"$ref\"}" \
  -o /dev/null -w "dispatched $workflow on $ref (%{http_code})\n"
