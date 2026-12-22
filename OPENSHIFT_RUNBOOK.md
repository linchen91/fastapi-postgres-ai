# OpenShift Deployment Runbook

Live deployment on **OpenShift Local (CRC)** at `https://console-openshift-console.apps-crc.testing`
(OpenShift 5.0.3, single node `crc`, ingress domain `apps-crc.testing`).

All manifests live in [openshift/](openshift/). The `oc` CLI shipped with CRC is at
`~/.crc/bin/oc/oc` (`%USERPROFILE%\.crc\bin\oc\oc.exe` on Windows) — it is not on `PATH`;
the deploy/smoke scripts find it automatically when `OC` is unset.

## Live URL

| | |
|---|---|
| **App** | https://api-fastapi-postgres.apps-crc.testing |
| **Swagger** | https://api-fastapi-postgres.apps-crc.testing/docs |
| **Login** | `admin` / `admin123` (seeded on startup — change `ADMIN_PWD_HASH` in [main.py](main.py)) |
| **OpenShift console** | https://console-openshift-console.apps-crc.testing |
| **Project** | `fastapi-postgres` |

The Route uses **edge TLS** with the router's self-signed certificate, so browsers warn until the
router CA is trusted, and `curl` needs `-k` ([scripts/test-openshift.sh](scripts/test-openshift.sh)
does this by default).

## Prerequisites

1. CRC is running (`crc start`, `crc status`). If `oc` is not installed, log in with CRC's binary:
   ```bash
   ~/.crc/bin/oc/oc login -u kubeadmin -p "$(crc console --credentials | sed -n 's/.*kubeadmin.*-p \([^ ]*\).*/\1/p')" \
     https://api.crc.testing:6443
   ```
   Or use the developer user: `oc login -u developer -p developer https://api.crc.testing:6443`.
   The console shows the credentials via `crc console --credentials` (do not commit them).
2. Cluster-admin rights are needed once to bind the `anyuid` SCC to the `postgres` service account
   (the official `postgres:16-alpine` image starts as root and drops privileges via `gosu`).
   The deploy script attempts this and warns if the current user cannot. To let the `developer`
   user see the project in the web console, grant it admin on the project once:
   ```bash
   oc adm policy add-role-to-user admin developer -n fastapi-postgres
   ```
3. Repo `.env` present locally with the real values for `POSTGRES_USER`, `POSTGRES_PASSWORD`,
   `SECRET_KEY`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_BASE_MODEL`, `TAVILY_API_KEY`. The script reads
   them into the in-cluster Secret `app-secrets`; they are never baked into the image or committed.

## Deploy

From the repo root (Git Bash on Windows):

```bash
./scripts/openshift-deploy.sh all
```

`all` runs `apply` → `build` → `rollout` → `verify`:

| Step | What it does |
|---|---|
| `apply` | Creates project `fastapi-postgres` if missing, binds `anyuid` to `postgres`, creates/updates Secret `app-secrets` from `.env`/environment, applies the manifests in `openshift/` (skipping the placeholder `secret.yml`) |
| `build` | `oc start-build api --from-dir=. --follow` — binary Docker build of the multi-stage [Dockerfile](Dockerfile) inside OpenShift, pushing `api:latest` to the internal registry ImageStream `api` (no local Docker/Helm needed) |
| `rollout` | Waits for `postgres`, restarts `api` so it picks up `:latest` (also wired via an ImageStream trigger), waits for rollout, prints the Route URL |
| `verify` | Runs [scripts/test-openshift.sh](scripts/test-openshift.sh) against the Route |
| `status` | Lists deployments, pods, services, routes, builds, ImageStreams and PVCs |

Individual steps can be run separately, e.g. `./scripts/openshift-deploy.sh build` after code changes
followed by `./scripts/openshift-deploy.sh rollout`. `OPENSHIFT_SKIP_VERIFY=1` skips the smoke test at
the end of `all`; `OPENSHIFT_SKIP_SCC=1` skips the SCC binding.

## Configuration

| Object | Name | Notes |
|---|---|---|
| Project | `fastapi-postgres` | hardcoded in the manifests, matching `k8s/` |
| ConfigMap | `app-config` | `POSTGRES_HOST=postgres`, `POSTGRES_PORT=5432`, `POSTGRES_DB=dzservice`, `LLM_BASE_URL`, `DB_ECHO=false` |
| Secret | `app-secrets` | `POSTGRES_USER`, `POSTGRES_PASSWORD`, `SECRET_KEY`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_BASE_MODEL`, `TAVILY_API_KEY` — built from `.env`/env by the script |
| PostgreSQL | Deployment `postgres`, Service `postgres` (ClusterIP:5432), PVC `postgres-data` (1Gi, `Recreate` strategy) | `postgres:16-alpine`, runs under SA `postgres` with `anyuid` SCC |
| API | Deployment `api`, Service `api` (ClusterIP:8001), BuildConfig/ImageStream `api` | image `image-registry.openshift-image-registry.svc:5000/fastapi-postgres/api:latest`, `imagePullPolicy: Always` |
| Route | `api` | edge TLS, HTTP → HTTPS redirect, target Service `api` port `http` (8001) |

The API image is OpenShift-compatible: the Dockerfile runs `chgrp -R 0 /app && chmod -R g=u /app` so an
arbitrary UID in group 0 can write `logs/`. Uvicorn runs with `--proxy-headers --forwarded-allow-ips=*`,
so the Route's `X-Forwarded-Proto` makes Starlette's redirects stay on `https://`.

`openshift/secret.yml` is a **placeholder template only**; the script intentionally does not apply it.
If you create the Secret manually, fill in real values (or run `oc apply` from a private copy).

Environment variables aren't re-read by running pods after a Secret change: re-run
`./scripts/openshift-deploy.sh apply` and `oc rollout restart deployment/api -n fastapi-postgres`.

## Redeploy (code changes)

```bash
./scripts/openshift-deploy.sh build
./scripts/openshift-deploy.sh rollout
./scripts/openshift-deploy.sh verify
```

Or rebuild everything with `./scripts/openshift-deploy.sh all`.

Logs / status:

```bash
OC=~/.crc/bin/oc/oc
$OC get all,route,pvc -n fastapi-postgres
$OC logs -f deployment/api -n fastapi-postgres
$OC logs -f deployment/postgres -n fastapi-postgres
$OC get builds -n fastapi-postgres
$OC start-build api -n fastapi-postgres --follow --from-dir=. \
  --exclude='(^|/)(\.git|node_modules|logs|\.codegraph|\.pytest_cache|__pycache__|test-results|playwright-report|terraform|helm|k8s|openshift|ansible)(/|$)'
```

## Verify

```bash
./scripts/test-openshift.sh
```

Resolves the Route host via `oc` (or honours `OPENSHIFT_BASE_URL`), waits for the app, then checks the
SPA shell, its JS bundle, `config.json`, Swagger UI (`/docs` with a browser `Accept` header), `/redoc`,
`/openapi.json`, `/news`, `/news/`, `/news?force=true`, that the slash-less redirect keeps `https://`,
that unauthenticated `/events` returns `401`, and a real admin login followed by an authenticated
`/users/` read.

Overrides: `OPENSHIFT_BASE_URL`, `OPENSHIFT_ADMIN_ACCOUNT`, `OPENSHIFT_ADMIN_PASSWORD`,
`OPENSHIFT_INSECURE=0` (verify TLS), `OPENSHIFT_SMOKE_RETRIES`, `OPENSHIFT_SMOKE_RETRY_DELAY`,
`OPENSHIFT_SMOKE_TIMEOUT`.

## OpenShift-specific notes / pitfalls

1. **Arbitrary UIDs.** OpenShift's default restricted SCC runs containers as a random UID in group 0.
   Any path the app writes at runtime (`logs/`) must be group-writable in the image, or start-up fails
   with `PermissionError`. Keep the `chgrp -R 0 /app && chmod -R g=u /app` Dockerfile layer.
2. **`anyuid` for PostgreSQL.** `postgres:16-alpine`'s entrypoint runs as root and drops to `postgres`
   via `gosu`; the restricted SCC rejects that. The `postgres` service account is bound to `anyuid`
   (`oc adm policy add-scc-to-user anyuid -z postgres -n fastapi-postgres`). Without cluster-admin
   the script warns and the postgres pod stays in `CreateContainerConfigError` / `CrashLoopBackOff`.
3. **Registry auth between projects.** Runs in the same project can pull
   `image-registry.openshift-image-registry.svc:5000/fastapi-postgres/api:latest` using the default
   service account's image pull secret; `imagePullPolicy: Always` ensures the freshly built `latest` is
   used. Before the first build succeeds the `api` pod sits in `ImagePullBackOff` — that's expected.
4. **In-cluster binary build needs disk headroom.** CRC's VM has a 31 GB root disk and kubelet evicts
   pods under `DiskPressure`. If the build pod is evicted (`Failed (BuildPodEvicted)`), free space in
   the VM (prune old images / restart CRC with a larger disk or `crc cleanup`/`crc delete`+`crc start`)
   and rerun `./scripts/openshift-deploy.sh build`. Builds use `--exclude` to skip `.git`,
   `node_modules`, `logs`, test artifacts and deployment folders so the upload stays small.
5. **Windows line endings.** `.env` must be LF for `sh` to source it cleanly; CRLF breaks values.
6. **Self-signed Route certificate.** CRC's default ingress cert is signed by the local router CA.
   Use `curl -k`, import the CA into the OS/browser trust store, or replace the Route with a
   re-encrypt/passthrough certificate for real TLS verification.
7. **Ephemeral storage.** The deployment uses one replica and CRC's default storage class
   (`crc-csi-hostpath-provisioner`, `WaitForFirstConsumer`). The PVC binds once the postgres pod is
   scheduled; data survives pod restarts but not `oc delete project fastapi-postgres`.

## Teardown

```bash
OC=~/.crc/bin/oc/oc
$OC delete project fastapi-postgres
$OC adm policy remove-scc-from-user anyuid -z postgres -n fastapi-postgres
```

The SCC binding is namespaced by service account and is removed automatically with the project, but
the explicit command keeps things tidy if you recreated the namespace. The CRC VM itself is stopped
with `crc stop` (or deleted with `crc delete`).
