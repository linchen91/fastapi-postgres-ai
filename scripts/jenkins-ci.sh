#!/bin/sh
# In-cluster CI steps executed by the Jenkins pipeline (Jenkinsfile). Mirrors
# the Tekton pipeline stages (tests -> build -> rollout/deploy -> verify) so
# both in-cluster CI paths run the same commands.
#
# Usage:  sh scripts/jenkins-ci.sh <login|test|build|deploy|verify|all>
#
# Env:
#   OC                      oc binary (default: Jenkins tools copy at
#                           /var/jenkins_home/tools/oc, falling back to `oc`)
#   OPENSHIFT_NAMESPACE     app project (default: fastapi-postgres)
#   KUBECONFIG              kubeconfig written by `login`
#                           (default: /tmp/jenkins-ci-kubeconfig)
#   OPENSHIFT_SKIP_VERIFY=1 skip the live smoke test in `all`
#
# The Jenkins pod mounts a ServiceAccount token at
# /var/run/secrets/kubernetes.io/serviceaccount/token; `login` exchanges it
# for a short-lived kubeconfig. No static kubeconfig or password is stored.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

ACTION=${1:-all}

case "$ACTION" in
    -h|--help|help)
        sed -n '2,/^set -eu/p' "$0" | sed -e '/^set -eu/d' -e 's/^# \{0,1\}//'
        exit 0
        ;;
    login|test|build|deploy|verify|all) ;;
    *)
        echo "ERROR: unknown action '$ACTION' (expected login|test|build|deploy|verify|all)" >&2
        exit 2
        ;;
esac

log() { printf '\n==> %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

NS=${OPENSHIFT_NAMESPACE:-fastapi-postgres}
export KUBECONFIG=${KUBECONFIG:-/tmp/jenkins-ci-kubeconfig}

if [ -n "${OC:-}" ]; then
    OC_BIN=$OC
elif [ -x /var/jenkins_home/tools/oc ]; then
    OC_BIN=/var/jenkins_home/tools/oc
else
    OC_BIN=oc
fi

require_oc() {
    command -v "$OC_BIN" >/dev/null 2>&1 || [ -x "$OC_BIN" ] \
        || die "oc not found (expected /var/jenkins_home/tools/oc in Jenkins or set OC)"
}

login() {
    require_oc
    _token_file=/var/run/secrets/kubernetes.io/serviceaccount/token
    [ -r "$_token_file" ] || die "ServiceAccount token not mounted at $_token_file (run inside the OpenShift Jenkins pod)"
    log "Logging in to OpenShift as the Jenkins ServiceAccount"
    rm -f "$KUBECONFIG"
    "$OC_BIN" login --server=https://kubernetes.default.svc \
        --token="$(cat "$_token_file")" \
        --insecure-skip-tls-verify=true >/dev/null
    "$OC_BIN" project "$NS" >/dev/null
    echo "Logged in: $("$OC_BIN" whoami) (project $NS)"
}

app_pod() {
    "$OC_BIN" get pod -n "$NS" -l app=api \
        --field-selector=status.phase=Running \
        -o jsonpath='{.items[0].metadata.name}' 2>/dev/null || true
}

run_tests() {
    require_oc
    log "Running pytest in the running API image (source from this workspace)"
    _pod=$(app_pod)
    [ -n "$_pod" ] || die "no Running pod with label app=api in $NS (deploy the app first)"
    _remote=/tmp/jenkins-ci-src-${BUILD_NUMBER:-local}
    # Copy only the checked-out source into the API pod's /tmp (same image
    # dependencies as Tekton's python-test task; no extra image/pod needed).
    tar -czf - \
        --exclude='./.git' \
        --exclude='./.env' \
        --exclude='./.kubeconfig' \
        --exclude='./logs' \
        --exclude='./.venv' \
        --exclude='./.pytest_cache' \
        --exclude='./__pycache__' \
        --exclude='*/__pycache__' \
        --exclude='./frontend/node_modules' \
        . \
        | "$OC_BIN" exec -i -n "$NS" "$_pod" -- sh -c \
            "rm -rf '$_remote' && mkdir -p '$_remote' && tar -xzf - -C '$_remote'"
    "$OC_BIN" exec -n "$NS" "$_pod" -- sh -c \
        "cd '$_remote' && python -m pip install --quiet --disable-pip-version-check --no-cache-dir --target /tmp/pytest-deps -r requirements-dev.txt && PYTHONPATH=/tmp/pytest-deps POSTGRES_HOST=localhost POSTGRES_PORT=5432 python -m pytest tests -q"
    "$OC_BIN" exec -n "$NS" "$_pod" -- sh -c "rm -rf '$_remote'" >/dev/null 2>&1 || true
    echo "Python tests passed"
}

build_image() {
    require_oc
    log "Building the API image in OpenShift (binary Docker build)"
    OC="$OC_BIN" OPENSHIFT_SKIP_SCC=1 sh "$ROOT/scripts/openshift-deploy.sh" build
}

deploy_app() {
    require_oc
    log "Rolling out the freshly built image"
    OC="$OC_BIN" OPENSHIFT_SKIP_SCC=1 sh "$ROOT/scripts/openshift-deploy.sh" rollout
    log "Running in-pod gRPC smoke test"
    "$OC_BIN" exec -n "$NS" deployment/api -- \
        python scripts/grpc_smoke.py --target 127.0.0.1:50051
}

verify_live() {
    require_oc
    log "Running the live OpenShift Route smoke test"
    OC="$OC_BIN" sh "$ROOT/scripts/openshift-deploy.sh" verify
}

case "$ACTION" in
    login)
        login
        ;;
    test)
        require_oc
        run_tests
        ;;
    build)
        require_oc
        build_image
        ;;
    deploy)
        require_oc
        deploy_app
        ;;
    verify)
        require_oc
        verify_live
        ;;
    all)
        login
        run_tests
        build_image
        deploy_app
        if [ "${OPENSHIFT_SKIP_VERIFY:-0}" = "1" ]; then
            echo "Skipping live smoke test (OPENSHIFT_SKIP_VERIFY=1)"
        else
            verify_live
        fi
        ;;
esac
