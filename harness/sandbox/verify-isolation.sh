#!/usr/bin/env bash
#
# verify-isolation.sh — smoke-test the sandbox network isolation guarantees.
#
# Brings the compose topology up, then asserts, from *inside* the opencode
# container, that:
#   (a) the proxy is reachable on the internal network (proxy:8000/healthz)
#   (b) DNS resolution of openrouter.ai FAILS (no egress DNS)
#   (c) a direct HTTPS connection to 1.1.1.1 FAILS (no egress route)
#   (d) git is absent (opencode never touches git)
# and, from the host, that:
#   (e) the published gateway port answers (127.0.0.1:4096/config == 200)
#
# Each check prints PASS/FAIL; any FAIL makes the script exit non-zero.
# The compose stack is always torn down via a trap.
#
# NOTE: requires docker + docker compose and will start/stop containers.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
COMPOSE_FILE="$SCRIPT_DIR/docker-compose.yml"

WORKSPACE_DIR="$(mktemp -d)"
export WORKSPACE_DIR

FAILURES=0

cleanup() {
  docker compose -f "$COMPOSE_FILE" down --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$WORKSPACE_DIR" 2>/dev/null || true
}
trap cleanup EXIT

# report NAME EXPECT_PASS RC
#   EXPECT_PASS=pass  -> RC must be 0
#   EXPECT_PASS=fail  -> RC must be non-zero
report() {
  local name="$1" expect="$2" rc="$3"
  local ok=0
  if [ "$expect" = "pass" ] && [ "$rc" -eq 0 ]; then ok=1; fi
  if [ "$expect" = "fail" ] && [ "$rc" -ne 0 ]; then ok=1; fi
  if [ "$ok" -eq 1 ]; then
    echo "PASS: $name"
  else
    echo "FAIL: $name (expected $expect, got rc=$rc)"
    FAILURES=$((FAILURES + 1))
  fi
}

# Run a command inside the opencode container, swallowing all output; return rc.
in_opencode() {
  docker compose -f "$COMPOSE_FILE" exec -T opencode "$@" >/dev/null 2>&1
}

echo "== bringing sandbox up (WORKSPACE_DIR=$WORKSPACE_DIR) =="
docker compose -f "$COMPOSE_FILE" up -d --build

# Give opencode a moment to finish booting.
echo "== waiting for opencode /config on 127.0.0.1:4096 =="
ready=1
for _ in $(seq 1 60); do
  if curl -fsS -o /dev/null "http://127.0.0.1:4096/config" 2>/dev/null; then
    ready=0
    break
  fi
  sleep 1
done
if [ "$ready" -ne 0 ]; then
  echo "FAIL: opencode did not become ready within 60s"
  exit 1
fi

echo "== isolation checks =="

# (a) proxy reachable on the internal network from opencode.
#     Prefer wget (busybox), fall back to curl if present.
if in_opencode sh -c 'command -v wget >/dev/null'; then
  in_opencode wget -q -O /dev/null "http://proxy:8000/healthz"
else
  in_opencode sh -c 'curl -fsS -o /dev/null http://proxy:8000/healthz'
fi
report "opencode can reach proxy:8000/healthz" pass "$?"

# (b) DNS resolution of openrouter.ai must fail (no egress DNS).
in_opencode sh -c 'getent hosts openrouter.ai || nslookup openrouter.ai'
report "opencode cannot resolve openrouter.ai (DNS blocked)" fail "$?"

# (c) direct HTTPS to a public IP must fail (no egress route).
in_opencode sh -c 'wget -q -T 5 -O /dev/null https://1.1.1.1 || curl -fsS --max-time 5 -o /dev/null https://1.1.1.1'
report "opencode cannot reach 1.1.1.1 over HTTPS (egress blocked)" fail "$?"

# (d) git must be absent in the opencode container.
in_opencode git --version
report "opencode has no git binary" fail "$?"

# (e) host can reach the published gateway -> opencode /config.
curl -fsS -o /dev/null "http://127.0.0.1:4096/config"
report "host can reach 127.0.0.1:4096/config" pass "$?"

echo "== $((5 - FAILURES))/5 checks passed =="
if [ "$FAILURES" -ne 0 ]; then
  echo "ISOLATION VERIFICATION FAILED ($FAILURES failing check(s))"
  exit 1
fi
echo "ISOLATION VERIFICATION PASSED"
