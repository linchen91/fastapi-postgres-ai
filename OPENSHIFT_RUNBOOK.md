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
| API | Deployment `api`, Service `api` (ClusterIP: HTTP `8001`, gRPC `50051`), BuildConfig/ImageStream `api` | image `image-registry.openshift-image-registry.svc:5000/fastapi-postgres/api:latest`, `imagePullPolicy: Always`; gRPC runs in the same container/process |
| Route | `api` | edge TLS, HTTP → HTTPS redirect, target Service `api` port `http` (8001); not used for gRPC (internal `api:50051` only) |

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
| `30-image-build-task.yaml` | Binary Docker build via `BuildConfig/api` (`oc start-build api --from-dir=... --follow`) → ImageStream `api:latest`; verifies final Build phase and prunes completed/failed builder pods to reclaim CRC disk |
| `40-deploy-task.yaml` | `oc rollout restart` + `rollout status`, then checks `GET /docs` and `scripts/grpc_smoke.py` inside the API pod |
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
the ten runtime manifests (including `postgres-exporter.yml`) and intentionally excludes `secret.yml`,
`operators/`, `tekton/`, `argocd/`, `portainer/`, and `grafana/`. `openshift/argocd/application.yaml` syncs that kustomization into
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

After both operators are installed, disable all three OperatorHub catalog sources to free disk/memory
on CRC (`OperatorHub.spec.sources` must list every source explicitly with `disabled: true`; omitting a
source leaves it enabled by default). OLM resolves Subscriptions per namespace, so disabling the
sources breaks resolution of new Subscriptions (and reports `ResolutionFailed` for the existing
Pipelines Subscription because its `redhat-operators` source is gone). Before installing or upgrading
an operator, re-enable `community-operators` (and `redhat-operators` for Pipelines), wait for both
CatalogSources to report `READY`, then disable all three again, delete the catalog pods, and let image
GC reclaim their index layers.

**CRC disk pressure during builds:** the `openshift-console/downloads` deployment regenerates
a ~3.2 GiB archive directory in its emptyDir as soon as its pod starts, and can push kubelet past
the default ephemeral-storage eviction threshold (~4.6 GiB free) while the multi-stage Docker build
is running. The console UI keeps working without the CLI downloads server. Keep the Console
operator in **`Managed`** state — switching Console to `managementState: Unmanaged` does not keep
the downloads server down reliably and makes `crc start` fail with `console` and `image-registry`
reported as unavailable. Instead, temporarily scale the console operator out and let it restore
the downloads deployment afterwards:

```bash
OC=~/.crc/bin/oc/oc
$OC --context crc-admin scale deployment/console-operator -n openshift-console-operator --replicas=0
$OC --context crc-admin scale deployment/downloads -n openshift-console --replicas=0
# ... build / rollout ...
$OC --context crc-admin scale deployment/console-operator -n openshift-console-operator --replicas=1
```

While the operator is down, delete any stale downloads pod (`$OC delete pod -n openshift-console -l
app=downloads --ignore-not-found`). For extra build headroom, prune unused images with
`crictl rmi --prune` inside the CRC VM and delete rotated `/var/log/kube-apiserver/audit-*.log`
files (this does not affect the active `audit.log`). Completed builder pods keep several GiB of
npm/pip cache layers each; the deploy script and the `image-build` Task delete builder pods
(`<build>-build`, resolved from `buildconfig=api`) before and after every build to prevent a second
build from triggering `DiskPressure` again. After freeing space, kubelet's
`eviction-pressure-transition-period` is 5 minutes, so `DiskPressure`/the scheduling taint can linger
even though `df` already shows free space — wait for it to clear before rebuilding. The `image-build`
Task also waits for the Build object to reach a final phase after `oc start-build --follow` (the
command can return while the phase is still `Running`).

If Console is ever left `Unmanaged`, it does not regenerate the `openshift-console/console-config`
ConfigMap, so newly installed Console plugins do not show up in the web UI and `crc start` may
fail. Return Console to `Managed` before stopping/starting CRC. After installing OpenShift
Pipelines, make sure `pipelines-console-plugin` is in `Console.spec.plugins` and in that ConfigMap
under `plugins`, `pluginsOrder`, and `i18nNamespaces` (URL
`https://pipelines-console-plugin.openshift-pipelines.svc.cluster.local.:8443/`), then restart
`deployment/console` in `openshift-console`.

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

gRPC is cluster-internal on port `50051` (the edge Route is HTTP-only). Run the gRPC smoke test
inside the API pod or via port-forward:

```bash
OC=~/.crc/bin/oc/oc
$OC exec deployment/api -n fastapi-postgres -- python scripts/grpc_smoke.py --target 127.0.0.1:50051
$OC port-forward -n fastapi-postgres svc/api 50051:50051
python scripts/grpc_smoke.py --target 127.0.0.1:50051
```

The smoke test verifies unauthenticated rejection, JWT login, authenticated `DeviceService.ListDevices`
and an `EventService.WatchEvents` snapshot. Keep a single API worker/replica while event state is
in-memory per process; external gRPC would require a separate passthrough/re-encrypt Route with TLS on
the gRPC listener.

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
   Delete builder pods `<build>-build` (e.g. `oc delete pod api-4-build -n fastapi-postgres`) — they
   retain multi-GiB writable layers until removed (they are labeled only with
   `openshift.io/build.name=<build>`, not `buildconfig`). Both the deploy script and pipeline task do
   this automatically before/after builds; after deleting them allow up to 5 minutes for kubelet to
   clear `DiskPressure`.
5. **Windows line endings.** `.env` must be LF for `sh` to source it cleanly; CRLF breaks values.
6. **Self-signed Route certificate.** CRC's default ingress cert is signed by the local router CA.
   Use `curl -k`, import the CA into the OS/browser trust store, or replace the Route with a
   re-encrypt/passthrough certificate for real TLS verification.
7. **Ephemeral storage.** The deployment uses one replica and CRC's default storage class
   (`crc-csi-hostpath-provisioner`, `WaitForFirstConsumer`). The PVC binds once the postgres pod is
   scheduled; data survives pod restarts but not `oc delete project fastapi-postgres`.

## Portainer (cluster agent)

Portainer CE on Docker Desktop (https://localhost:9443) manages this cluster through the
Portainer Agent in [openshift/portainer/](openshift/portainer/) — CE cannot import a kubeconfig,
so remote Kubernetes clusters connect via Agent. The manifests are not part of
[openshift/kustomization.yaml](openshift/kustomization.yaml) (Argo CD does not manage them):

```bash
OC=~/.crc/bin/oc/oc
$OC apply -f openshift/portainer/agent.yaml -f openshift/portainer/route.yaml
$OC get pods,svc,route -n portainer
```

`route.yaml` is a **passthrough** Route: the agent serves HTTPS on port 9001 with its own
certificate, so an edge Route (plain HTTP backend) would not work. The Portainer container
resolves the Route host to the host gateway and connects to it with TLS verification off:

```bash
docker run -d --name portainer --restart=always \
  -p 8000:8000 -p 9443:9443 \
  --add-host portainer-agent-portainer.apps-crc.testing:host-gateway \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v "D:\Docker\Portainer:/data" \
  portainer/portainer-ce:lts
```

Environment in Portainer: **Agent**, URL `portainer-agent-portainer.apps-crc.testing:443`
(TLS with skip verification on both sides). The agent uses the
`portainer-sa-clusteradmin` ServiceAccount bound to `cluster-admin` (full cluster access).
The agent Deployment intentionally has no readiness probe: it resolves the headless Service
during startup, so a NotReady pod would leave that Service's DNS record empty.

Teardown: `$OC delete -f openshift/portainer/agent.yaml -f openshift/portainer/route.yaml`, then
remove the environment in Portainer.

## Grafana + Prometheus

Grafana OSS, a standalone Prometheus, `node_exporter` and `kube-state-metrics` run in their own
`grafana` namespace from manifests in [openshift/grafana/](openshift/grafana/) (no OperatorHub install,
so the catalog sources can stay disabled on CRC). CRC disables the built-in OpenShift monitoring stack
(`openshift-monitoring` has no Prometheus pods), so this Prometheus is the data source for Grafana.
These manifests are excluded from [openshift/kustomization.yaml](openshift/kustomization.yaml) —
Argo CD manages only the `fastapi-postgres` app namespace.

| File | Contents |
|---|---|
| `kustomization.yaml` | Applies `grafana.yaml`, `prometheus.yaml`, `prometheus-rbac.yaml`, `node-exporter.yaml`, `kube-state-metrics.yaml` and generates ConfigMap `grafana-dashboards` from `dashboards/` (providers + JSON dashboards; stable name, Grafana reloads it every 30s) |
| `grafana.yaml` | Namespace `grafana`, Grafana ServiceAccount/Secret/PVC/Deployment/Service/Route, and ConfigMap `grafana-datasources` provisioning the Prometheus datasource; mounts `grafana-dashboards` providers and JSON files |
| `prometheus.yaml` | Prometheus ServiceAccount/ConfigMap (`prometheus.yml` scrape config for jobs `prometheus`, `fastapi`, `postgres`, `node-exporter`, `kube-state-metrics`, `kubelet-cadvisor`)/PVC/Deployment/Service/Route |
| `prometheus-rbac.yaml` | ClusterRole/ClusterRoleBinding granting Prometheus `get/list/watch` on nodes and `get` on `/metrics` and `/metrics/cadvisor` so the `kubelet-cadvisor` job can scrape kubelet over HTTPS with its ServiceAccount token |
| `node-exporter.yaml` | `node_exporter` DaemonSet + Service (`:9100`): host CPU, memory, load, disk, filesystem (`/var`, `/boot` only) and network metrics via read-only hostPath volumes; `privileged` SCC (`spc_t`) so the filesystem collector can read host `/proc/1/mounts` |
| `kube-state-metrics.yaml` | `kube-state-metrics` Deployment + Service (`:8080`) and a read-only ClusterRole/ClusterRoleBinding for nodes, pods, namespaces, services, deployments, replicasets, daemonsets, statefulsets, jobs, cronjobs and PVCs |
| `dashboards/provider.yaml` | Grafana file provisioner loading `/var/lib/grafana/dashboards/prometheus` JSON dashboards into folder `Prometheus` |
| `dashboards/provider-apps.yaml` | Grafana file provisioner loading `/var/lib/grafana/dashboards/apps` JSON dashboards into folder `Applications` |
| `dashboards/provider-openshift.yaml` | Grafana file provisioner loading `/var/lib/grafana/dashboards/openshift` JSON dashboards into folder `OpenShift` |
| `dashboards/openshift-cluster.json` | Provisioned dashboard **OpenShift Cluster** (`uid: openshift-cluster`): node readiness, CPU/memory/disk/allocation stats, CPU by mode, load, memory, filesystem usage, disk/network I/O, pods by phase/namespace, container CPU/memory by namespace and top pods, restarts, pods/deployments/daemonsets/PVC health and node conditions |
| `dashboards/prometheus-overview.json` | Provisioned dashboard **Prometheus Overview** (`uid: prometheus-overview`): target health, scrape duration/samples, TSDB head series/storage/churn/compactions, HTTP request rate + p95, query-engine duration, process memory/CPU/goroutines/FDs, with a `job` template variable |
| `dashboards/fastapi-postgres.json` | Provisioned dashboard **FastAPI + PostgreSQL** (`uid: fastapi-postgres`): API target health, requests by route/status, p50/p95/p99 latency, error responses, in-flight requests, scrape health, process memory/CPU/FDs, DB connections/usage/locks, transactions/rows, cache hit ratio, disk reads, temp bytes, deadlocks/conflicts, exporter scrape health; `datname` variable (default `dzservice`) |

App-side instrumentation is managed by Argo CD in `fastapi-postgres`: `GET /metrics`
([core/metrics.py](../core/metrics.py)) exports `fastapi_http_requests_total{method,route,status}`,
`fastapi_http_request_duration_seconds{method,route}` and `fastapi_http_requests_in_progress`
using route templates (low cardinality; `/metrics` scrapes are excluded), while
[openshift/postgres-exporter.yml](../openshift/postgres-exporter.yml) deploys
`prometheuscommunity/postgres_exporter:v0.21.1` + Service `postgres-exporter:9187` connected to
`postgres:5432/dzservice` with credentials from `app-secrets`. It is part of
`openshift/kustomization.yaml` (Argo CD) and `scripts/openshift-deploy.sh`.

```bash
OC=~/.crc/bin/oc/oc
$OC apply -k openshift/grafana/
$OC adm policy add-scc-to-user anyuid -z grafana -n grafana
$OC adm policy add-scc-to-user anyuid -z prometheus -n grafana
$OC adm policy add-scc-to-user privileged -z node-exporter -n grafana
$OC rollout status deployment/grafana -n grafana --timeout=180s
$OC rollout status deployment/prometheus -n grafana --timeout=180s
$OC rollout status deployment/kube-state-metrics -n grafana --timeout=120s
$OC rollout status daemonset/node-exporter -n grafana --timeout=120s
$OC get pods,svc,route,pvc -n grafana
```

The official images run as fixed UIDs (Grafana `472`, Prometheus `65534`), so both ServiceAccounts
need the `anyuid` SCC (cluster-admin required, same as PostgreSQL). `node-exporter` needs the
`privileged` SCC: the filesystem collector reads host `/proc/1/mounts`, which SELinux only allows
from the `spc_t` domain (with `hostmount-anyuid` the collector fails and no `node_filesystem_*`
series are exported). Its `--collector.filesystem.mount-points-exclude` keeps only `/var` and `/boot`;
kubelet pod volume mounts and other bind mounts are excluded to avoid thousands of unused series.
The Grafana and Prometheus Deployments set `runAsUser`/`fsGroup` and each mounts a 1Gi PVC (`Recreate`
strategy): `grafana-data` stores dashboards/datasources/users, `prometheus-data` stores the TSDB
(7 day / 512MB retention). **Do not add a `seccompProfile` to these pods** — this cluster's
`anyuid` SCC rejects pods with seccomp settings (`seccomp may not be set`) and the ReplicaSet stops
creating pods. Images are pinned small (`grafana/grafana-oss:12.4.3` ~275MB,
`prom/prometheus:v3.17.0` ~115MB, `prom/node-exporter:v1.8.2`,
`kube-state-metrics/kube-state-metrics:v2.14.0`); Grafana 13 is ~1.1GB and can push CRC into
ephemeral-storage eviction. On CRC free space first per the disk-pressure notes above before the
initial image pull. Grafana/Prometheus request only `50m` CPU / `64Mi` memory (limits `500m` /
`512Mi`), and node-exporter/kube-state-metrics request `10m` CPU / `8Mi` memory (limits `100m` /
`128Mi` and `100m` / `256Mi`) because the CRC node is ~99% allocated on memory requests (Prometheus
otherwise stays `Pending: Insufficient memory`).

| | |
|---|---|
| **Grafana UI** | https://grafana-grafana.apps-crc.testing |
| **Prometheus UI** | https://prometheus-grafana.apps-crc.testing |
| **Grafana login** | `admin` / `admin123` (placeholder in Secret `grafana-admin` — change it for anything other than local CRC) |
| **Datasource** | Provisioned `Prometheus` (`uid: prometheus`, default) → `http://prometheus:9090` |
| **Dashboards** | Folder `OpenShift` → **OpenShift Cluster** (https://grafana-grafana.apps-crc.testing/d/openshift-cluster) · folder `Applications` → **FastAPI + PostgreSQL** (https://grafana-grafana.apps-crc.testing/d/fastapi-postgres) · folder `Prometheus` → **Prometheus Overview** (https://grafana-grafana.apps-crc.testing/d/prometheus-overview) |

All three dashboards and all three file providers are provisioned from ConfigMap `grafana-dashboards`
(generated by `kustomization.yaml`), so edit `dashboards/*.json` / `dashboards/provider*.yaml` in
Git and re-run `$OC apply -k openshift/grafana/` rather than editing them in the UI. **Prometheus
Overview** queries filter on its `job` template variable; **FastAPI + PostgreSQL** uses a `datname`
variable (default `dzservice`, from `pg_database_size_bytes`) and shows the `fastapi` and
`postgres` jobs with a refresh of 30s; **OpenShift Cluster** has no template variables and shows
node, workload and Kubernetes object metrics with a refresh of 30s.

`GF_SERVER_ROOT_URL` and both Routes use edge TLS with HTTP → HTTPS redirect, same as the API Route.
ConfigMap `prometheus-config` scrapes six jobs (30s interval):
- `prometheus` (`localhost:9090`)
- `fastapi` (`api.fastapi-postgres.svc.cluster.local:8001/metrics`, served by `core/metrics.py`)
- `postgres` (`postgres-exporter.fastapi-postgres.svc.cluster.local:9187/metrics`, from `openshift/postgres-exporter.yml`)
- `node-exporter` (`node-exporter.grafana.svc.cluster.local:9100/metrics`, from `node-exporter.yaml`)
- `kube-state-metrics` (`kube-state-metrics.grafana.svc.cluster.local:8080/metrics`, from `kube-state-metrics.yaml`)
- `kubelet-cadvisor` (`https://<node>:10250/metrics/cadvisor` via node service discovery with the Prometheus ServiceAccount token and `prometheus-rbac.yaml`; `metric_relabel_configs` keep only `container_cpu_usage_seconds_total` and `container_memory_working_set_bytes` and drop empty/`POD` containers to keep the TSDB small)

Add `static_configs` targets in ConfigMap `prometheus-config` and roll out the Deployment to apply
them:

```bash
OC=~/.crc/bin/oc/oc
$OC edit configmap prometheus-config -n grafana
$OC rollout restart deployment/prometheus -n grafana
```

Verify the scrape targets and app dashboard queries:

```bash
curl -sk https://prometheus-grafana.apps-crc.testing/api/v1/targets \
  | python -c "import json,sys; [print(t['labels']['job'], t['health']) for t in json.load(sys.stdin)['data']['activeTargets']]"
curl -sk -u admin:admin123 \
  'https://grafana-grafana.apps-crc.testing/api/search?type=dash-db'
```

New metrics appear in the dashboards' selectors (`fastapi_*`, `pg_*`, `node_*`, `kube_*`,
`container_*`); the API route label uses route templates (`/logs/tail`, `/users/{user_id}`) so
cardinality stays bounded. To add another exporter, deploy it in `fastapi-postgres` (or `grafana`),
add a scrape job to `prometheus-config`, and add panels to the relevant dashboard JSON
(`dashboards/openshift-cluster.json`, `dashboards/fastapi-postgres.json` or
`dashboards/prometheus-overview.json`).

Grafana's provisioned datasource is read-only from the UI (`editable: true` allows UI edits, but the
ConfigMap re-applies `datasources.yaml` whenever the pod restarts); add other datasources in the UI,
they persist in `grafana-data`.

To change the admin password, edit the Secret and restart the Deployment:

```bash
OC=~/.crc/bin/oc/oc
$OC patch secret grafana-admin -n grafana --type merge \
  -p '{"stringData":{"admin-password":"NEW_PASSWORD"}}'
$OC rollout restart deployment/grafana -n grafana
```

The password env var is only read when Grafana initialises the admin user; if the user already
exists in the SQLite DB, change the password in the Grafana UI instead.

Teardown: `$OC delete project grafana` (removes both PVCs too; the SCC bindings are namespaced by
ServiceAccount and go away with the project).

## Teardown

```bash
OC=~/.crc/bin/oc/oc
$OC delete project fastapi-postgres
$OC adm policy remove-scc-from-user anyuid -z postgres -n fastapi-postgres
```

The SCC binding is namespaced by service account and is removed automatically with the project, but
the explicit command keeps things tidy if you recreated the namespace. The CRC VM itself is stopped
with `crc stop` (or deleted with `crc delete`).
