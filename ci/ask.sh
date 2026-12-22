#!/usr/bin/env bash
# Ask Claude one question about the data on stdin and print its answer as JSON.
#
#   bash ci/ask.sh <prompt.md> <schema.json> < data > answer.json
#
# Claude runs with no tools: it can only read the prompt and the data, and
# answer with JSON that matches the schema. Every hardening option lives here,
# in one place, so every workflow and your terminal call Claude the same way.
# Used by claude-gate.yml and claude-ci-doctor.yml.
# Guides: docs/claude-gate-guide.md, docs/claude-ci-doctor-guide.md
#
# Credentials: whatever `claude` finds. In CI, the secret the workflow passes:
# CLAUDE_CODE_OAUTH_TOKEN (Claude subscription) or ANTHROPIC_API_KEY
# (Console); if both are set, Claude Code uses the API key. On your machine,
# your `claude` configuration. --bare is not used on purpose: it ignores
# subscription tokens.
#
# Optional environment:
#   CLAUDE_MODEL      model alias (default: sonnet)
#   CLAUDE_MAX_USD    spending cap per call, in USD (default: 0.50)
#   CLAUDE_MAX_BYTES  largest input accepted (default: 400000)
#
# Exit codes: 0 answer printed, 1 Claude failed or gave no valid answer,
# 2 bad usage or bad input. Anything but 0 must fail the calling step.
set -euo pipefail

if [ "$#" -ne 2 ]; then
  echo "usage: bash ci/ask.sh <prompt.md> <schema.json> < data > answer.json" >&2
  exit 2
fi

# A secret that is not set reaches the step as an empty variable. Drop empty
# credentials, so Claude Code only sees the one that exists.
for credential in ANTHROPIC_API_KEY CLAUDE_CODE_OAUTH_TOKEN; do
  if [ -z "${!credential:-}" ]; then
    unset "$credential"
  fi
done

max_bytes=${CLAUDE_MAX_BYTES:-400000}

# Read both files now: the script leaves the repository before calling Claude.
prompt=$(cat "$1")
schema=$(jq -c . "$2")

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

cat > "$work/data"
bytes=$(wc -c < "$work/data")
if [ "$bytes" -eq 0 ]; then
  echo "ask.sh: the input is empty" >&2
  exit 2
fi
if [ "$bytes" -gt "$max_bytes" ]; then
  echo "ask.sh: the input has $bytes bytes (limit $max_bytes); split the change" >&2
  exit 2
fi

# Run from an empty folder. Claude Code then finds no CLAUDE.md, .claude/ or
# .mcp.json from the repository, which the pull request under review could
# have changed to steer the answer or start a program.
cd "$work"

# Flags:
#   --setting-sources user   ignore project and local settings (hooks, MCP...)
#   --strict-mcp-config      start no MCP server from any config file
#   --tools ""               no tools at all: Claude can only answer
#   --permission-mode        dontAsk: deny anything not approved (nothing is)
#   --max-turns 4            one answer, plus retries if the JSON is invalid
#   --max-budget-usd         cap per call; it can overshoot a little
#   --no-session-persistence leave no session files behind
#   --json-schema            validate the answer; it lands in structured_output
status=0
claude -p "$prompt" \
  --setting-sources user \
  --strict-mcp-config \
  --tools "" \
  --permission-mode dontAsk \
  --model "${CLAUDE_MODEL:-sonnet}" \
  --max-turns 4 \
  --max-budget-usd "${CLAUDE_MAX_USD:-0.50}" \
  --no-session-persistence \
  --output-format json \
  --json-schema "$schema" \
  < data > response.json || status=$?

# Log the outcome and the estimated cost. Everything goes to stderr, so stdout
# holds only the answer. Each line starts with "ask.sh:" (and Claude's own text
# is JSON-encoded), so no line can be read as a GitHub Actions command.
if jq -e 'type == "object"' response.json > /dev/null 2>&1; then
  jq -r '"ask.sh: \(.subtype // "unknown"), \(.num_turns // "?") turns, model \(.modelUsage // {} | keys | join(",")), about USD \(.total_cost_usd // "?")"' response.json >&2
else
  echo "ask.sh: Claude did not return JSON:" >&2
  head -c 2000 response.json | sed 's/^/ask.sh: | /' >&2
  exit 1
fi

if [ "$status" -ne 0 ] || jq -e '.is_error == true' response.json > /dev/null; then
  echo "ask.sh: Claude returned an error (exit status $status)." >&2
  jq -r '"ask.sh: result: " + (.result // "" | tostring | tojson)' response.json >&2
  exit 1
fi

# The golden rule of a gate: when in doubt, fail. No structured answer means
# turns or budget ran out, or the answer never matched the schema.
if ! jq -e '.structured_output | type == "object"' response.json > /dev/null; then
  echo "ask.sh: no structured_output in Claude's answer; failing closed" >&2
  exit 1
fi

jq '.structured_output' response.json
