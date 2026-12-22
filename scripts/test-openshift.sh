#!/bin/sh
# Live OpenShift deployment smoke test (HTTP; no browser needed). Mirrors
# scripts/test-azure.sh against the OpenShift Route.
#
# Usage:  ./scripts/test-openshift.sh
# Env:    OPENSHIFT_BASE_URL       target (default: Route api in fastapi-postgres,
#                                  resolved with oc)
#         OPENSHIFT_ADMIN_ACCOUNT  default 'admin'
#         OPENSHIFT_ADMIN_PASSWORD default 'admin123'
#         OPENSHIFT_INSECURE       default 1 (CRC's router certificate is
#                                  self-signed; set 0 to verify TLS)
#         OPENSHIFT_SMOKE_RETRIES  attempts for the first request (default 20)
#         OPENSHIFT_SMOKE_RETRY_DELAY seconds between attempts (default 3)
#         OPENSHIFT_SMOKE_TIMEOUT  per-request seconds (default 30)
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

if ! command -v curl >/dev/null 2>&1; then
    echo "ERROR: curl not found in PATH" >&2
    exit 1
fi

BASE_URL=${OPENSHIFT_BASE_URL:-}
if [ -z "$BASE_URL" ]; then
    OC_BIN=${OC:-}
    if [ -z "$OC_BIN" ]; then
        if command -v oc >/dev/null 2>&1; then
            OC_BIN=oc
        elif [ -x "$HOME/.crc/bin/oc/oc" ]; then
            OC_BIN="$HOME/.crc/bin/oc/oc"
        elif [ -x "$HOME/.crc/bin/oc/oc.exe" ]; then
            OC_BIN="$HOME/.crc/bin/oc/oc.exe"
        fi
    fi
    if [ -n "$OC_BIN" ]; then
        HOST=$("$OC_BIN" get route api -n fastapi-postgres -o jsonpath='{.spec.host}' 2>/dev/null || true)
        [ -n "$HOST" ] && BASE_URL="https://$HOST"
    fi
fi
if [ -z "$BASE_URL" ]; then
    echo "ERROR: no target. Set OPENSHIFT_BASE_URL or log in with oc so the route can be resolved." >&2
    exit 1
fi
BASE_URL=${BASE_URL%/}
ADMIN_ACCOUNT=${OPENSHIFT_ADMIN_ACCOUNT:-admin}
ADMIN_PASSWORD=${OPENSHIFT_ADMIN_PASSWORD:-admin123}
INSECURE=${OPENSHIFT_INSECURE:-1}
RETRIES=${OPENSHIFT_SMOKE_RETRIES:-20}
RETRY_DELAY=${OPENSHIFT_SMOKE_RETRY_DELAY:-3}
TIMEOUT=${OPENSHIFT_SMOKE_TIMEOUT:-30}
BROWSER_ACCEPT='text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8'

BODY=$(mktemp)
HDRS=$(mktemp)
trap 'rm -f "$BODY" "$HDRS"' EXIT

PASS=0
FAIL=0
CODE=000

pass() {
    PASS=$((PASS + 1))
    echo "    ok   $1"
}

fail() {
    FAIL=$((FAIL + 1))
    echo "    FAIL $1 - $2"
}

fetch() {
    if [ "$INSECURE" = "1" ]; then
        CODE=$(curl -ksS -o "$BODY" -D "$HDRS" -w '%{http_code}' \
            --max-time "$TIMEOUT" "$@" 2>/dev/null) || CODE=000
    else
        CODE=$(curl -sS -o "$BODY" -D "$HDRS" -w '%{http_code}' \
            --max-time "$TIMEOUT" "$@" 2>/dev/null) || CODE=000
    fi
}

check() {
    label=$1
    expected=$2
    shift 2
    fetch "$@"
    if [ "$CODE" = "$expected" ]; then
        pass "$label (HTTP $CODE)"
    else
        fail "$label" "expected HTTP $expected, got $CODE"
    fi
}

body_contains() {
    if grep -q "$2" "$BODY"; then
        pass "$1"
    else
        fail "$1" "response body does not contain '$2'"
    fi
}

header_absent() {
    if grep -qi "^$2:" "$HDRS"; then
        fail "$1" "unexpected '$2' header present: $(grep -i "^$2:" "$HDRS" | tr -d '\r')"
    else
        pass "$1"
    fi
}

header_starts_with() {
    value=$(grep -i "^$2:" "$HDRS" | head -1 | tr -d '\r' | sed "s/^[^:]*:[[:space:]]*//")
    case "$value" in
        "$3"*) pass "$1" ;;
        *) fail "$1" "expected $2 to start with '$3', got '$value'" ;;
    esac
}

echo "==> OpenShift smoke test against $BASE_URL"

echo "==> waiting for the app ($RETRIES attempt(s) x ${RETRY_DELAY}s)"
attempt=1
while [ "$attempt" -le "$RETRIES" ]; do
    fetch -H "Accept: $BROWSER_ACCEPT" "$BASE_URL/"
    [ "$CODE" = "200" ] && break
    echo "        attempt $attempt/$RETRIES -> HTTP $CODE"
    sleep "$RETRY_DELAY"
    attempt=$((attempt + 1))
done
if [ "$CODE" != "200" ]; then
    echo "ERROR: $BASE_URL/ never became reachable (last HTTP $CODE)" >&2
    exit 1
fi
pass "SPA reachable (HTTP $CODE)"

ASSET=$(grep -o '/assets/[A-Za-z0-9._-]*\.js' "$BODY" | head -1 || true)
if [ -n "$ASSET" ]; then
    check "SPA bundle $ASSET" 200 "$BASE_URL$ASSET"
else
    fail "SPA bundle" "index.html references no /assets/*.js"
fi

check "runtime config" 200 "$BASE_URL/config.json"
body_contains "runtime config defines API_BASE_URL" 'API_BASE_URL'

check "swagger ui" 200 -H "Accept: $BROWSER_ACCEPT" "$BASE_URL/docs"
body_contains "swagger ui serves Swagger, not the SPA shell" 'swagger-ui-bundle'
check "redoc" 200 -H "Accept: $BROWSER_ACCEPT" "$BASE_URL/redoc"
check "openapi schema" 200 "$BASE_URL/openapi.json"
body_contains "openapi schema is not null" '"openapi"'
body_contains "openapi schema declares BearerAuth" 'BearerAuth'

check "GET /news serves directly" 200 "$BASE_URL/news"
header_absent "GET /news does not redirect" 'location'
check "GET /news/ also serves" 200 "$BASE_URL/news/"
check "GET /news?force=true" 200 "$BASE_URL/news?force=true"
header_absent "force refresh does not redirect" 'location'

check "slash-less path redirects" 307 "$BASE_URL/roles"
header_starts_with "redirect keeps the https scheme (Route edge TLS + proxy-headers)" 'location' 'https://'

check "unauthenticated /events is rejected" 401 "$BASE_URL/events"

check "admin login" 200 -X POST -H 'Content-Type: application/json' \
    -d "{\"account\":\"$ADMIN_ACCOUNT\",\"password\":\"$ADMIN_PASSWORD\"}" \
    "$BASE_URL/auth/token"
body_contains "login returns a bearer token" '"access_token"'

TOKEN=$(sed -n 's/.*"access_token"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$BODY")
if [ -n "$TOKEN" ]; then
    check "authenticated read" 200 -H "Authorization: Bearer $TOKEN" "$BASE_URL/users/"
    body_contains "authenticated read returns data for $ADMIN_ACCOUNT" "$ADMIN_ACCOUNT"
else
    fail "authenticated read" "could not extract access_token - login likely failed"
fi

echo "==> $PASS passed, $FAIL failed"
if [ "$FAIL" -gt 0 ]; then
    echo "FAIL: OpenShift deployment smoke test found $FAIL problem(s)" >&2
    exit 1
fi
echo "PASS: OpenShift deployment smoke test succeeded"
