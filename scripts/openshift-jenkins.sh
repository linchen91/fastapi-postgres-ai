#!/bin/sh
# OpenShift Jenkins CI/CD driver for fastapi-postgres.
#
# Usage:  ./scripts/openshift-jenkins.sh [all|apply|run|wait|status|verify]
#
#   apply    apply openshift/jenkins/ (namespace, RBAC, config, Jenkins, Route)
#            and wait for the Jenkins rollout/Route
#   run      trigger the `fastapi-ci` Jenkins job (REST API, admin credentials)
#   wait     wait for the Jenkins build triggered by `run` to finish
#   status   show Jenkins pods/Route/PVC and the last job result
#   verify   run scripts/test-openshift.sh (full live smoke test)
#   all      apply -> run -> wait -> verify (default)
#
# Env:
#   OC                        oc binary (default: `oc`, falling back to CRC's oc)
#   JENKINS_NAMESPACE         Jenkins project (default: jenkins)
#   JENKINS_JOB               Jenkins job name (default: fastapi-ci)
#   OPENSHIFT_NAMESPACE       app project (default: fastapi-postgres)
#   JENKINS_URL               Jenkins base URL (default: https://<Route host>)
#   JENKINS_ADMIN_USER        Jenkins admin user (default: from Secret or admin)
#   JENKINS_ADMIN_PASSWORD    Jenkins admin password (default: from Secret)
#   JENKINS_WAIT_TIMEOUT      seconds to wait for a build (default: 1800)
#   OPENSHIFT_SKIP_VERIFY=1   skip the live smoke test at the end of `all`
#
# Requires the application project to exist first (./scripts/openshift-deploy.sh apply).
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

JENKINS_NS=${JENKINS_NAMESPACE:-jenkins}
JOB=${JENKINS_JOB:-fastapi-ci}
APP_NS=${OPENSHIFT_NAMESPACE:-fastapi-postgres}
ACTION=${1:-all}

case "$ACTION" in
    -h|--help|help)
        sed -n '2,/^set -eu/p' "$0" | sed -e '/^set -eu/d' -e 's/^# \{0,1\}//'
        exit 0
        ;;
    apply|run|wait|status|verify|all) ;;
    *)
        echo "ERROR: unknown action '$ACTION' (expected all|apply|run|wait|status|verify)" >&2
        exit 2
        ;;
esac

log() { printf '\n==> %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

if [ -n "${OC:-}" ]; then
    OC_BIN=$OC
elif command -v oc >/dev/null 2>&1; then
    OC_BIN=oc
elif [ -x "$HOME/.crc/bin/oc/oc" ]; then
    OC_BIN="$HOME/.crc/bin/oc/oc"
elif [ -x "$HOME/.crc/bin/oc/oc.exe" ]; then
    OC_BIN="$HOME/.crc/bin/oc/oc.exe"
else
    die "oc not found on PATH (OpenShift Local ships it at ~/.crc/bin/oc/oc; set OC=/path/to/oc)"
fi

require_login() {
    "$OC_BIN" whoami >/dev/null 2>&1 || die "not logged in to OpenShift. Run 'oc login' or set KUBECONFIG."
}

require_curl() {
    command -v curl >/dev/null 2>&1 || die "curl not found in PATH"
}

apply_stack() {
    "$OC_BIN" get namespace "$APP_NS" >/dev/null 2>&1 \
        || die "namespace $APP_NS does not exist. Deploy the app first: ./scripts/openshift-deploy.sh apply"
    log "Applying Jenkins CI/CD manifests from openshift/jenkins/"
    "$OC_BIN" apply -k "$ROOT/openshift/jenkins/"
    log "Waiting for Jenkins rollout"
    "$OC_BIN" rollout status deployment/jenkins -n "$JENKINS_NS" --timeout=600s
    _i=0
    while [ "$_i" -lt 30 ]; do
        _host=$("$OC_BIN" get route jenkins -n "$JENKINS_NS" -o jsonpath='{.spec.host}' 2>/dev/null || true)
        [ -n "$_host" ] && break
        _i=$((_i + 1))
        sleep 2
    done
    [ -n "${_host:-}" ] || die "Route jenkins has no host in $JENKINS_NS"
    printf '\nJenkins CI/CD\n'
    printf '  URL:    https://%s\n' "$_host"
    printf '  Job:    https://%s/job/%s/\n' "$_host" "$JOB"
    printf '  Login:  %s / (Secret jenkins-secrets in %s; default admin123)\n' \
        "$(jenkins_user)" "$JENKINS_NS"
    printf '  Build:  ./scripts/openshift-jenkins.sh run\n'
}

jenkins_url() {
    if [ -n "${JENKINS_URL:-}" ]; then
        printf '%s' "${JENKINS_URL%/}"
        return 0
    fi
    _host=$("$OC_BIN" get route jenkins -n "$JENKINS_NS" -o jsonpath='{.spec.host}' 2>/dev/null || true)
    [ -n "$_host" ] || die "Route jenkins has no host in $JENKINS_NS (run apply first)"
    printf 'https://%s' "$_host"
}

secret_value() {
    "$OC_BIN" get secret jenkins-secrets -n "$JENKINS_NS" -o jsonpath="{.data.$1}" 2>/dev/null \
        | base64 -d 2>/dev/null || true
}

jenkins_user() {
    if [ -n "${JENKINS_ADMIN_USER:-}" ]; then
        printf '%s' "$JENKINS_ADMIN_USER"
    else
        _u=$(secret_value JENKINS_ADMIN_USER)
        printf '%s' "${_u:-admin}"
    fi
}

jenkins_password() {
    if [ -n "${JENKINS_ADMIN_PASSWORD:-}" ]; then
        printf '%s' "$JENKINS_ADMIN_PASSWORD"
    else
        _p=$(secret_value JENKINS_ADMIN_PASSWORD)
        [ -n "$_p" ] || die "could not read JENKINS_ADMIN_PASSWORD from Secret jenkins-secrets in $JENKINS_NS"
        printf '%s' "$_p"
    fi
}

job_api() {
    curl -ksSf -u "$(jenkins_user):$(jenkins_password)" "$(jenkins_url)$1"
}

last_build_number() {
    _json=$(job_api "/job/$JOB/lastBuild/api/json?tree=number" 2>/dev/null || true)
    printf '%s' "$_json" | sed -n 's/.*"number":\([0-9][0-9]*\).*/\1/p'
}

trigger_build() {
    require_curl
    _url=$(jenkins_url)
    _user=$(jenkins_user)
    _pass=$(jenkins_password)
    _jar=$(mktemp)
    _crumb=$(curl -ksS -c "$_jar" -u "$_user:$_pass" "$_url/crumbIssuer/api/json" 2>/dev/null || true)
    _field=$(printf '%s' "$_crumb" | sed -n 's/.*"crumbRequestField"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')
    _value=$(printf '%s' "$_crumb" | sed -n 's/.*"crumb"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')
    [ -n "$_field" ] && [ -n "$_value" ] || { rm -f "$_jar"; die "could not get a Jenkins CSRF crumb (check URL/credentials: $_url)"; }
    _code=$(curl -ksS -o /dev/null -w '%{http_code}' \
        -b "$_jar" -c "$_jar" -u "$_user:$_pass" \
        -H "$_field: $_value" -X POST "$_url/job/$JOB/build")
    rm -f "$_jar"
    case "$_code" in
        201|302) echo "Triggered Jenkins job $JOB (HTTP $_code)" ;;
        *) die "Jenkins build trigger failed (HTTP $_code) at $_url/job/$JOB/build" ;;
    esac
}

wait_build() {
    _prev=${1:-0}
    _timeout=${JENKINS_WAIT_TIMEOUT:-1800}
    _waited=0
    log "Waiting for Jenkins build (job $JOB, after #$_prev)"
    while [ "$_waited" -lt "$_timeout" ]; do
        _json=$(job_api "/job/$JOB/lastBuild/api/json?tree=building,result,number" 2>/dev/null || true)
        _num=$(printf '%s' "$_json" | sed -n 's/.*"number":\([0-9][0-9]*\).*/\1/p')
        _building=$(printf '%s' "$_json" | sed -n 's/.*"building":\(true\|false\).*/\1/p')
        _result=$(printf '%s' "$_json" | sed -n 's/.*"result":"\([^"]*\)".*/\1/p')
        if [ -n "$_num" ] && [ "$_num" -gt "$_prev" ] && [ "$_building" = "false" ] && [ -n "$_result" ]; then
            if [ "$_result" = "SUCCESS" ]; then
                printf '\nJenkins build #%s succeeded.\n' "$_num"
                return 0
            fi
            printf '\nERROR: Jenkins build #%s finished with result %s. Console tail:\n' "$_num" "$_result" >&2
            job_api "/job/$JOB/$_num/consoleText" 2>/dev/null | tail -n 40 >&2 || true
            return 1
        fi
        _waited=$((_waited + 5))
        sleep 5
    done
    die "timed out after ${_timeout}s waiting for Jenkins build"
}

status() {
    "$OC_BIN" get deployment,pod,svc,route,pvc -n "$JENKINS_NS"
    if command -v curl >/dev/null 2>&1; then
        _json=$(job_api "/job/$JOB/lastBuild/api/json?tree=number,result,building,url" 2>/dev/null || true)
        if [ -n "$_json" ]; then
            printf 'Jenkins last build: %s\n' "$_json"
        fi
    fi
}

verify_live() {
    OC="$OC_BIN" sh "$ROOT/scripts/test-openshift.sh"
}

case "$ACTION" in
    apply)
        require_login
        apply_stack
        ;;
    run)
        require_login
        require_curl
        trigger_build
        ;;
    wait)
        require_login
        require_curl
        wait_build "${2:-0}"
        ;;
    status)
        require_login
        status
        ;;
    verify)
        require_login
        verify_live
        ;;
    all)
        require_login
        require_curl
        apply_stack
        _prev=$(last_build_number)
        _prev=${_prev:-0}
        trigger_build
        wait_build "$_prev"
        if [ "${OPENSHIFT_SKIP_VERIFY:-0}" = "1" ]; then
            printf '\nJenkins build succeeded (smoke test skipped).\n'
        else
            verify_live
        fi
        ;;
esac
