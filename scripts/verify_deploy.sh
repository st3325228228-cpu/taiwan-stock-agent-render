#!/usr/bin/env bash
# Verify a running deployment without touching real market data.
#
#   scripts/verify_deploy.sh https://taiwan-stock-agent.onrender.com
#
# Checks the three things that break after a refactor: the app factory boots,
# the health path the platform checks answers, and the error contract still
# returns a code plus a request id. Every request is cheap and offline-safe:
# the invalid /analyze payload is rejected before any provider is built.

set -euo pipefail

BASE_URL="${1:?usage: scripts/verify_deploy.sh https://<service>.onrender.com}"
BASE_URL="${BASE_URL%/}"
TMP_BODY="$(mktemp)"
TMP_HEADERS="$(mktemp)"
trap 'rm -f "$TMP_BODY" "$TMP_HEADERS"' EXIT

failures=0

request() {
  # request <method> <path> [json-body]
  local method="$1" path="$2" body="${3:-}"
  local args=(-s -o "$TMP_BODY" -D "$TMP_HEADERS" -w '%{http_code}' --max-time 60 -X "$method")
  if [[ -n "$body" ]]; then
    args+=(-H 'Content-Type: application/json' -d "$body")
  fi
  curl "${args[@]}" "$BASE_URL$path"
}

expect() {
  # expect <label> <actual> <wanted>
  if [[ "$2" == "$3" ]]; then
    printf '  ok   %-38s %s\n' "$1" "$2"
  else
    printf '  FAIL %-38s got %s, want %s\n' "$1" "$2" "$3"
    failures=$((failures + 1))
  fi
}

echo "Target: $BASE_URL"

code="$(request GET /healthz)"
expect "GET /healthz status" "$code" "200"
if grep -q '"status": *"ok"' "$TMP_BODY"; then
  printf '  ok   %-38s\n' "GET /healthz body"
else
  printf '  FAIL %-38s %s\n' "GET /healthz body" "$(head -c 120 "$TMP_BODY")"
  failures=$((failures + 1))
fi

code="$(request GET /health)"
expect "GET /health (alias) status" "$code" "200"

code="$(request GET /)"
expect "GET / status" "$code" "200"

code="$(request POST /analyze '{}')"
expect "POST /analyze without symbol" "$code" "400"
if grep -qi '^x-request-id:' "$TMP_HEADERS"; then
  printf '  ok   %-38s\n' "X-Request-ID header present"
else
  printf '  FAIL %-38s\n' "X-Request-ID header missing"
  failures=$((failures + 1))
fi

if [[ "$failures" -gt 0 ]]; then
  echo "$failures check(s) failed"
  exit 1
fi

echo "all checks passed"
