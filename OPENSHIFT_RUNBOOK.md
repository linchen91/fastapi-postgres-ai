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

## CI with OpenShift Pipelines

The Tekton definitions live in [openshift/tekton/](openshift/tekton/):

| File | Purpose |
|---|---|
| `00-rbac.yaml` | ServiceAccount `tekton-ci` + namespace `admin` RoleBinding |
| `10-git-clone-task.yaml` | Shallow clone of the repo into the shared workspace |
| `20-python-test-task.yaml` | Runs `pytest tests -q` from `api:latest`; installs only pytest into `/tmp/pytest-deps` |
| `30-image-build-task.yaml` | Binary Docker build via `BuildConfig/api` (`oc start-build api --from-dir=... --follow`) → ImageStream `api:latest` |
| `40-deploy-task.yaml` | `oc rollout restart` + `rollout status`, then checks `GET /docs` inside the API pod |
| `50-pipeline.yaml` | Pipeline `fastapi-ci`: git checkout → Python tests → image build → deploy |
| `60-pipelinerun.yaml` | Sample PipelineRun (512Mi workspace PVC, SA `tekton-ci`) |

Install the operator once (cluster-admin), then wait for the CSV to succeed:

```bash
OC=~/.crc/bin/oc/oc
$OC --context crc-admin apply -f openshift/operators/openshift-pipelines.yaml
$OC --context crc-admin get csv -n openshift-operators | grep pipelines
```

On CRC keep only core Pipelines to fit the single node's memory/disk:

```bash
$OC --context crc-admin patch tektonconfig config --type merge -p \
  '{"spec":{"profile":"lite","pipeline":{"coschedule":"disabled"},"platforms":{"openshift":{"sharedResource":{"enabled":false},"shipwrightBuild":{"enabled":false},"pipelinesAsCode":{"enable":false}}}}}'
```

Run the pipeline and the live smoke test:

```bash
./scripts/openshift-pipeline.sh all
```

Individual stages: `./scripts/openshift-pipeline.sh apply`, `run`, `wait`, `status`, `verify`.
The Python test step overrides `POSTGRES_PORT=5432` because Kubernetes injects a
`POSTGRES_PORT=tcp://...` Service link variable into pods in this namespace when no explicit
value is set. All pipeline step requests are deliberately tiny; the shared workspace PVC is
only needed for the checkout and build.

## GitOps with Argo CD

The community Argo CD operator and a minimal Argo CD instance are in
[openshift/operators/argocd-operator.yaml](openshift/operators/argocd-operator.yaml) and
[openshift/argocd/](openshift/argocd/):

```bash
OC=~/.crc/bin/oc/oc
$OC --context crc-admin apply -f openshift/operators/argocd-operator.yaml
$OC --context crc-admin apply -f openshift/argocd/namespace.yaml -f openshift/argocd/argocd.yaml
$OC --context crc-admin get csv -n openshift-operators | grep argocd
$OC --context crc-admin get pods,route -n argocd
```

| | |
|---|---|
| **Argo CD UI** | https://argocd-server-argocd.apps-crc.testing |
| **Username** | `admin` |
| **Password** | `$OC --context crc-admin get secret argocd-cluster -n argocd -o jsonpath='{.data.admin\.password}' \| base64 -d` |

Argo CD is deliberately sized for CRC (single replicas, non-HA, no Dex/SSO, no
ApplicationSet/Notifications, small requests, HTTP server behind an edge TLS Route).

[openshift/kustomization.yaml](openshift/kustomization.yaml) is the Argo CD source: it renders
the nine runtime manifests and intentionally excludes `secret.yml`, `operators/`, `tekton/`,
and `argocd/`. `openshift/argocd/application.yaml` syncs that kustomization into
`fastapi-postgres` with auto-sync, pruning and self-heal. It ignores the Deployment's
ImageStream-triggered image digest and the `kubectl.kubernetes.io/restartedAt` annotation so
Argo CD does not fight the CI build/rollout. Apply the Application after the manifests are
pushed to `main`:

```bash
$OC --context crc-admin apply -f openshift/argocd/application.yaml
$OC --context crc-admin get applications -n argocd
```

The Argo CD operator creates a namespaced instance by default. Label the destination
namespace once so the operator grants the controller/server RBAC there and adds it to
the managed-namespace cluster secret (without it the Application reports
`namespace "fastapi-postgres" ... is not managed`):

```bash
$OC --context crc-admin label namespace fastapi-postgres argocd.argoproj.io/managed-by=argocd --overwrite
```

The Application ignores the Deployment's ImageStream-triggered image digest, template
annotations (`kubectl.kubernetes.io/restartedAt`), and server-defaulted BuildConfig
fields so GitOps does not fight CI rollouts or self-heal in a loop.

`app-secrets` is still created by `./scripts/openshift-deploy.sh apply` (never from Git).

After both operators are installed, disabling the OperatorHub catalog sources frees disk/memory
on CRC (`OperatorHub.spec.sources[].disabled: true`); keep the catalog sources enabled only
while installing/upgrading operators.

**CRC disk pressure during builds:** the `openshift-console/downloads` deployment regenerates
a ~3.2 GiB archive directory in its emptyDir and can push kubelet past the default
ephemeral-storage eviction threshold (~4.6 GiB free) while the multi-stage Docker build is
running. The console UI keeps working without the CLI downloads server; disable it once as
cluster-admin before running CI on a tight CRC disk:

```bash
OC=~/.crc/bin/oc/oc
$OC --context crc-admin patch console.operator.openshift.io cluster --type merge \
  -p '{"spec":{"managementState":"Unmanaged"}}'
$OC --context crc-admin scale deployment/downloads -n openshift-console --replicas=0
$OC --context crc-admin delete pod -n openshift-console -l app=downloads --ignore-not-found
```

Restore it with `managementState: Managed` and `--replicas=1` if disk space allows. Also clear
any stale `/var/lib/kubelet/pods/*/volumes/kubernetes.io~empty-dir/tmp/download-*` directories
and wait ~5 minutes for kubelet's DiskPressure taint to clear before rebuilding. The
`image-build` Task verifies the Build object reached `Complete` after `oc start-build --follow`.

When the Console operator is `Unmanaged`, it does not regenerate the `openshift-console/console-config`
ConfigMap, so newly installed Console plugins do not show up in the web UI. After installing
OpenShift Pipelines, make sure `pipelines-console-plugin` is in `Console.spec.plugins` and in that
ConfigMap under `plugins`, `pluginsOrder`, and `i18nNamespaces` (URL
`https://pipelines-console-plugin.openshift-pipelines.svc.cluster.local.:8443/`), then restart
`deployment/console` in `openshift-console`. Alternatively, briefly set Console back to `Managed`
until `console-config` includes the plugin, then return it to `Unmanaged` and scale `downloads`
back to 0.

## Redeploy (code changes)

CI path (preferred with OpenShift Pipelines + Argo CD):

```bash
./scripts/openshift-pipeline.sh all
```

Or rebuild manually with the original deploy script:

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
