#!/bin/sh
# Canonical OpenShift deployment entrypoint (OpenShift Local / CRC or any
# OpenShift 4/5 cluster with the `oc` CLI).
#
# Usage:  ./scripts/openshift-deploy.sh [all|apply|build|rollout|verify|status]
#
#   apply    create project, SCC binding, Secret + apply openshift/ manifests
#   build    binary build the API image from this repo inside OpenShift
#   rollout  restart/wait for postgres and api Deployments, print Route URL
#   verify   live smoke test of the Route (wraps scripts/test-openshift.sh)
#   status   show pods/services/route/builds in the project
#   all      apply -> build -> rollout -> verify (default)
#
# Env:
#   OC                        oc binary (default: `oc`, falling back to CRC's
#                             ~/.crc/bin/oc/oc[.exe])
#   OPENSHIFT_SKIP_SCC=1      skip `oc adm policy add-scc-to-user` (already bound,
#                             or a cluster admin did it separately)
#   OPENSHIFT_SKIP_VERIFY=1   skip the smoke test at the end of `all`
#   OPENSHIFT_* (smoke test)  forwarded to scripts/test-openshift.sh
#
# Application secrets are read from the environment, with .env loaded first when
# present (POSTGRES_USER, POSTGRES_PASSWORD, SECRET_KEY, LLM_API_KEY,
# LLM_BASE_URL, LLM_BASE_MODEL, TAVILY_API_KEY). Existing values are kept when
# neither .env nor any secret variable is provided.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

NS=fastapi-postgres
ACTION=${1:-all}

case "$ACTION" in
    -h|--help|help)
        sed -n '2,/^set -eu/p' "$0" | sed -e '/^set -eu/d' -e 's/^# \{0,1\}//'
        exit 0
        ;;
    apply|build|rollout|verify|status|all) ;;
    *)
        echo "ERROR: unknown action '$ACTION' (expected all|apply|build|rollout|verify|status)" >&2
        exit 2
        ;;
esac

log() { printf '\n==> %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

# --- oc binary --------------------------------------------------------------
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

# --- application secrets (env wins; .env fills in when present) -------------
SECRET_FROM_ENV=0
for _k in POSTGRES_PASSWORD SECRET_KEY LLM_API_KEY TAVILY_API_KEY; do
    eval "_v=\${$_k:-}"
    [ -n "$_v" ] && SECRET_FROM_ENV=1
done
ENV_LOADED=0
if [ -f "$ROOT/.env" ]; then
    log "Loading application secrets from .env"
    set -a
    # shellcheck disable=SC1091
    . "$ROOT/.env"
    set +a
    ENV_LOADED=1
fi

require_login() {
    "$OC_BIN" whoami >/dev/null 2>&1 || die "not logged in to OpenShift. Run 'oc login' (CRC: see 'crc console --credentials') or set KUBECONFIG."
}

ensure_project() {
    if ! "$OC_BIN" get namespace "$NS" >/dev/null 2>&1; then
        log "Creating OpenShift project $NS"
        "$OC_BIN" new-project "$NS" \
            --display-name="FastAPI + PostgreSQL + AI" \
            --description="FastAPI REST API with PostgreSQL and React frontend" >/dev/null \
            || die "could not create/access project $NS (is the project owned by another user, or is self-provisioning disabled?)"
    fi
}

ensure_scc() {
    [ "${OPENSHIFT_SKIP_SCC:-0}" = "1" ] && return 0
    log "Ensuring anyuid SCC for service account postgres (required by postgres:16-alpine)"
    if ! "$OC_BIN" adm policy add-scc-to-user anyuid -z postgres -n "$NS" >/dev/null 2>&1; then
        echo "WARN: could not grant the anyuid SCC (needs cluster-admin). If the postgres pod is" >&2
        echo "      stuck, have an administrator run:" >&2
        echo "        oc adm policy add-scc-to-user anyuid -z postgres -n $NS" >&2
    fi
}

apply_secret() {
    if [ "$ENV_LOADED" != "1" ] && [ "$SECRET_FROM_ENV" != "1" ] \
        && "$OC_BIN" get secret app-secrets -n "$NS" >/dev/null 2>&1; then
        log "Keeping existing Secret app-secrets (no .env / secret env vars provided)"
        return 0
    fi

    log "Applying Secret app-secrets"
    _pg_user=${POSTGRES_USER:-postgres}
    _pg_password=${POSTGRES_PASSWORD:-123456}
    _secret_key=${SECRET_KEY:-REPLACE_WITH_YOUR_JWT_SECRET_KEY}
    _llm_api_key=${LLM_API_KEY:-REPLACE_WITH_YOUR_LLM_API_KEY}
    _llm_base_url=${LLM_BASE_URL:-https://openrouter.ai/api/v1}
    _llm_base_model=${LLM_BASE_MODEL:-openrouter/free}
    _tavily_api_key=${TAVILY_API_KEY:-REPLACE_WITH_YOUR_TAVILY_API_KEY}

    "$OC_BIN" create secret generic app-secrets -n "$NS" \
        --from-literal=POSTGRES_USER="$_pg_user" \
        --from-literal=POSTGRES_PASSWORD="$_pg_password" \
        --from-literal=SECRET_KEY="$_secret_key" \
        --from-literal=LLM_API_KEY="$_llm_api_key" \
        --from-literal=LLM_BASE_URL="$_llm_base_url" \
        --from-literal=LLM_BASE_MODEL="$_llm_base_model" \
        --from-literal=TAVILY_API_KEY="$_tavily_api_key" \
        --dry-run=client -o yaml | "$OC_BIN" apply -n "$NS" -f - >/dev/null
}

apply_manifests() {
    log "Applying OpenShift manifests from openshift/"
    for _m in \
        configmap.yml \
        postgres-serviceaccount.yml \
        postgres-deployment.yml \
        postgres-service.yml \
        postgres-exporter.yml \
        api-imagestream.yml \
        api-buildconfig.yml \
        api-deployment.yml \
        api-service.yml \
        api-route.yml
    do
        "$OC_BIN" apply -n "$NS" -f "$ROOT/openshift/$_m" >/dev/null
    done
}

prune_build_pods() {
    # Builder pods keep multi-GB writable layers (npm/pip caches, build
    # context) until deleted; on single-node CRC a couple of completed builder
    # pods can trigger kubelet DiskPressure and block all new pods. Builder
    # pods are labeled only with openshift.io/build.name=<build>, so resolve
    # build names from the BuildConfig and delete <build>-build.
    _builds=$("$OC_BIN" get builds -n "$NS" -l "buildconfig=api" \
        -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}' 2>/dev/null || true)
    for _b in $_builds; do
        [ -n "$_b" ] || continue
        "$OC_BIN" delete pod "${_b}-build" -n "$NS" --ignore-not-found >/dev/null 2>&1 || true
    done
}

build_image() {
    log "Building API image in OpenShift (binary Docker build from repo root)"
    # Skip local artifacts that would only bloat the upload and are excluded
    # from the Docker build context anyway (.dockerignore).
    _exclude='(^|/)(\.git|\.github|node_modules|logs|\.codegraph|\.pytest_cache|__pycache__|test-results|playwright-report|terraform|helm|k8s|openshift|ansible)(/|$)'
    prune_build_pods
    "$OC_BIN" start-build api -n "$NS" \
        --from-dir="$ROOT" \
        --exclude="$_exclude" \
        --follow
    # `--follow` can return while the Build phase is still Running (or after a
    # build pod was evicted), so wait for the Build object's final phase.
    _build=$("$OC_BIN" get builds -n "$NS" -l "buildconfig=api" \
        --sort-by=.metadata.creationTimestamp \
        -o jsonpath='{.items[-1].metadata.name}')
    _phase=""
    _i=0
    while [ "$_i" -lt 45 ]; do
        _phase=$("$OC_BIN" get build "$_build" -n "$NS" -o jsonpath='{.status.phase}')
        case "$_phase" in
            Complete|Failed|Error|Cancelled) break ;;
        esac
        _i=$((_i + 1))
        sleep 2
    done
    echo "Build $_build phase: $_phase"
    if [ "$_phase" != "Complete" ]; then
        echo "ERROR: build $_build did not complete (phase=$_phase)" >&2
        "$OC_BIN" describe build "$_build" -n "$NS" | tail -n 30 >&2 || true
        prune_build_pods
        exit 1
    fi
    prune_build_pods
}

wait_rollout() {
    log "Waiting for PostgreSQL rollout"
    "$OC_BIN" rollout status deployment/postgres -n "$NS" --timeout=300s
    log "Restarting and waiting for API rollout (picks up the new :latest image)"
    "$OC_BIN" rollout restart deployment/api -n "$NS" >/dev/null
    "$OC_BIN" rollout status deployment/api -n "$NS" --timeout=600s
}

route_host() {
    _i=0
    while [ "$_i" -lt 30 ]; do
        _host=$("$OC_BIN" get route api -n "$NS" -o jsonpath='{.spec.host}' 2>/dev/null || true)
        if [ -n "$_host" ]; then
            printf '%s\n' "$_host"
            return 0
        fi
        sleep 2
        _i=$((_i + 1))
    done
    return 1
}

print_summary() {
    _host=$(route_host) || die "Route api was not assigned a host in namespace $NS"
    _url="https://$_host"
    printf '\nOpenShift deployment\n'
    printf '  Project:   %s\n' "$NS"
    printf '  Route URL: %s\n' "$_url"
    printf '  Docs:      %s/docs\n' "$_url"
    printf '  Console:   oc get route api -n %s\n' "$NS"
    printf '  App login: admin / admin123 (seeded on startup; change it)\n'
}

verify_deployment() {
    _host=$(route_host) || die "Route api was not assigned a host in namespace $NS"
    _url="https://$_host"
    log "Running OpenShift smoke test against $_url"
    OPENSHIFT_BASE_URL="$_url" sh "$ROOT/scripts/test-openshift.sh"
}

status() {
    "$OC_BIN" get deployment,replicaset,pods,service,route,imagestream,buildconfig,pvc -n "$NS"
}

case "$ACTION" in
    apply)
        require_login
        ensure_project
        ensure_scc
        apply_secret
        apply_manifests
        ;;
    build)
        require_login
        build_image
        ;;
    rollout)
        require_login
        wait_rollout
        print_summary
        ;;
    verify)
        require_login
        verify_deployment
        ;;
    status)
        require_login
        status
        ;;
    all)
        require_login
        ensure_project
        ensure_scc
        apply_secret
        apply_manifests
        build_image
        wait_rollout
        if [ "${OPENSHIFT_SKIP_VERIFY:-0}" = "1" ]; then
            print_summary
        else
            print_summary
            verify_deployment
        fi
        ;;
esac
