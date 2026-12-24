#!/bin/sh
# OpenShift Pipelines CI driver for fastapi-postgres.
#
# Usage:  ./scripts/openshift-pipeline.sh [all|apply|run|wait|status|verify] [pipelinerun]
#
#   apply    apply openshift/tekton RBAC, Tasks and Pipeline
#   run      create a new PipelineRun from openshift/tekton/60-pipelinerun.yaml
#   wait     wait for a PipelineRun (default: most recent) to finish
#   status   list PipelineRuns and TaskRuns
#   verify   run scripts/test-openshift.sh (full live smoke test)
#   all      apply -> run -> wait -> verify (default)
#
# Env:
#   OC                        oc binary (default: `oc`, falling back to CRC's oc)
#   OPENSHIFT_NAMESPACE       project (default: fastapi-postgres)
#   OPENSHIFT_SKIP_VERIFY=1   skip the live smoke test at the end of `all`
#
# Requires the OpenShift Pipelines operator (openshift/operators/openshift-pipelines.yaml).
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

NS=${OPENSHIFT_NAMESPACE:-fastapi-postgres}
ACTION=${1:-all}
RUN_NAME=${2:-}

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

apply_ci() {
    log "Applying Tekton RBAC, Tasks and Pipeline in $NS"
    "$OC_BIN" apply -n "$NS" -f "$ROOT/openshift/tekton/00-rbac.yaml" >/dev/null
    for _f in \
        10-git-clone-task.yaml \
        20-python-test-task.yaml \
        30-image-build-task.yaml \
        40-deploy-task.yaml \
        50-pipeline.yaml
    do
        "$OC_BIN" apply -n "$NS" -f "$ROOT/openshift/tekton/$_f" >/dev/null
    done
    echo "Pipeline fastapi-ci ready."
}

run_pipeline() {
    log "Creating PipelineRun"
    "$OC_BIN" create -n "$NS" -f "$ROOT/openshift/tekton/60-pipelinerun.yaml"
}

latest_run() {
    "$OC_BIN" get pipelinerun -n "$NS" --sort-by=.metadata.creationTimestamp \
        -o jsonpath='{.items[-1].metadata.name}' 2>/dev/null || true
}

wait_pipeline() {
    _name=${1:-}
    [ -n "$_name" ] || _name=$(latest_run)
    [ -n "$_name" ] || die "no PipelineRun found in $NS"
    log "Waiting for PipelineRun $_name"
    _i=0
    while [ "$_i" -lt 240 ]; do
        _status=$("$OC_BIN" get pipelinerun "$_name" -n "$NS" \
            -o jsonpath='{.status.conditions[?(@.type=="Succeeded")].status}' 2>/dev/null || true)
        if [ "$_status" = "True" ]; then
            "$OC_BIN" get pipelinerun "$_name" -n "$NS"
            "$OC_BIN" get taskrun -n "$NS" -l "tekton.dev/pipelineRun=$_name"
            return 0
        fi
        if [ "$_status" = "False" ]; then
            "$OC_BIN" get pipelinerun "$_name" -n "$NS"
            "$OC_BIN" get taskrun -n "$NS" -l "tekton.dev/pipelineRun=$_name"
            printf 'ERROR: PipelineRun %s failed. Inspect with:\n' "$_name" >&2
            printf '  %s describe pipelinerun %s -n %s\n' "$OC_BIN" "$_name" "$NS" >&2
            return 1
        fi
        _i=$((_i + 1))
        sleep 5
    done
    die "timed out waiting for PipelineRun $_name"
}

route_host() {
    "$OC_BIN" get route api -n "$NS" -o jsonpath='{.spec.host}'
}

verify_live() {
    _host=$(route_host)
    [ -n "$_host" ] || die "Route api was not assigned a host in $NS"
    log "Running live smoke test against https://$_host"
    OPENSHIFT_BASE_URL="https://$_host" sh "$ROOT/scripts/test-openshift.sh"
}

status() {
    "$OC_BIN" get pipelinerun,taskrun -n "$NS"
}

case "$ACTION" in
    apply)
        require_login
        apply_ci
        ;;
    run)
        require_login
        run_pipeline
        ;;
    wait)
        require_login
        wait_pipeline "$RUN_NAME"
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
        apply_ci
        log "Creating PipelineRun"
        _out=$("$OC_BIN" create -n "$NS" -f "$ROOT/openshift/tekton/60-pipelinerun.yaml")
        printf '%s\n' "$_out"
        _name=$(printf '%s\n' "$_out" | sed -n 's/^pipelinerun\.tekton\.dev\/\([^ ]*\) created$/\1/p')
        wait_pipeline "$_name"
        if [ "${OPENSHIFT_SKIP_VERIFY:-0}" = "1" ]; then
            printf '\nPipelineRun %s succeeded (smoke test skipped).\n' "$_name"
        else
            verify_live
        fi
        ;;
esac
