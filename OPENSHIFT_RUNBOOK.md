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
| **Jenkins CI** | https://jenkins-jenkins.apps-crc.testing (`admin` / `admin123`) |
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

## CI/CD with Jenkins

A standalone Jenkins controller runs in its own `jenkins` namespace from manifests in
[openshift/jenkins/](openshift/jenkins/) (no OperatorHub install). It mirrors the Tekton
pipeline: checkout -> pytest -> binary Docker image build -> rollout -> live Route smoke
test. These manifests are excluded from [openshift/kustomization.yaml](openshift/kustomization.yaml)
(Argo CD manages only the `fastapi-postgres` app namespace).

| File | Contents |
|---|---|
| `kustomization.yaml` | Applies `namespace.yaml`, `serviceaccount.yaml`, `rbac.yaml`, `secret.yaml`, `pvc.yaml`, `configmap.yaml`, `deployment.yaml`, `service.yaml` and `route.yaml` |
| `namespace.yaml` | Namespace `jenkins` |
| `serviceaccount.yaml` | ServiceAccount `jenkins` in namespace `jenkins` (token is mounted into the controller pod) |
| `rbac.yaml` | RoleBinding `jenkins-ci-admin` in `fastapi-postgres` granting ClusterRole `admin` to `jenkins/jenkins` (no cluster-admin) |
| `secret.yaml` | Placeholder Secret `jenkins-secrets` with `JENKINS_ADMIN_USER=admin` and `JENKINS_ADMIN_PASSWORD=admin123` (local CRC only) |
| `pvc.yaml` | PVC `jenkins-home` (3Gi, `crc-csi-hostpath-provisioner`) mounted at `/var/jenkins_home` |
| `configmap.yaml` | ConfigMap `jenkins-config`: `plugins.txt` (`workflow-aggregator`, `git`) and `init.groovy` (creates the admin account, enables full-control security, sets 2 executors and defines the `fastapi-ci` Pipeline job from this repo's `Jenkinsfile`) |
| `deployment.yaml` | Deployment `jenkins` (`docker.io/jenkins/jenkins:lts-jdk21`, `Recreate`, ServiceAccount `jenkins`, no `anyuid` needed): init container `bootstrap` installs plugins with `jenkins-plugin-cli` only when `plugins.txt` changes and downloads the `oc` CLI into `/var/jenkins_home/tools/oc`; main container skips the setup wizard (`-Djenkins.install.runSetupWizard=false`) and mounts the PVC + ConfigMap |
| `service.yaml` | Service `jenkins:8080` (target port `http`) |
| `route.yaml` | Edge-TLS Route `jenkins` (`jenkins-jenkins.apps-crc.testing`, HTTP -> HTTPS redirect) |

[scripts/openshift-jenkins.sh](scripts/openshift-jenkins.sh) is the cluster-side driver and
[scripts/jenkins-ci.sh](scripts/jenkins-ci.sh) is the in-pod pipeline entrypoint used by
[Jenkinsfile](Jenkinsfile). Apply the stack (the app project must already exist — run
`./scripts/openshift-deploy.sh apply` first):

```bash
./scripts/openshift-jenkins.sh apply
# or manually:
OC=~/.crc/bin/oc/oc
$OC apply -k openshift/jenkins/
$OC rollout status deployment/jenkins -n jenkins --timeout=600s
$OC get pods,svc,route,pvc -n jenkins
```

The first boot downloads the plugins and `oc` binary into the PVC (needs internet access
from the pod) and can take a minute or two; watch it with
`$OC logs -n jenkins deployment/jenkins -c bootstrap` and `-c jenkins`.

| | |
|---|---|
| **Jenkins UI** | https://jenkins-jenkins.apps-crc.testing |
| **Job** | https://jenkins-jenkins.apps-crc.testing/job/fastapi-ci/ |
| **Login** | `admin` / `admin123` (placeholder in Secret `jenkins-secrets`; the bootstrap init script recreates the admin account from the Secret on every controller start, so update `openshift/jenkins/secret.yaml`, re-apply and restart the Deployment to rotate it) |
| **Namespace** | `jenkins` |
| **Pipeline** | `fastapi-ci` (Pipeline from SCM, `Jenkinsfile`, `main` branch; `pollSCM` every 5 minutes) |
| **Storage** | PVC `jenkins-home` (3Gi) — plugins, `oc` CLI, jobs and build history |

Trigger and wait for a build (this also applies the manifests first):

```bash
./scripts/openshift-jenkins.sh all
```

Individual actions: `apply`, `run` (trigger `fastapi-ci` over the Jenkins REST API with
CSRF crumb + admin credentials), `wait [previous-build-number]`, `status`, `verify`. Env
overrides: `OC`, `JENKINS_NAMESPACE`, `JENKINS_JOB` (default `fastapi-ci`),
`OPENSHIFT_NAMESPACE`, `JENKINS_URL`, `JENKINS_ADMIN_USER`, `JENKINS_ADMIN_PASSWORD`,
`JENKINS_WAIT_TIMEOUT` (default 1800s), `OPENSHIFT_SKIP_VERIFY=1`. Local CRC has no inbound
webhook from GitHub, so the job polls the repository every 5 minutes or is triggered
explicitly with `run`.

The `fastapi-ci` job builds the `main` branch from GitHub
(`https://github.com/linchen91/fastapi-postgres-ai.git`), so commit and push the `Jenkinsfile`
plus `scripts/jenkins-ci.sh` (and update the deployment if needed) before triggering it; until
then the job fails at **Checkout** because `Jenkinsfile` is absent on `main`.

Like all binary builds on CRC, the **Build image** stage needs disk headroom (the build pod
uses ~2 GiB temporarily while installing npm/pip dependencies). If the node hits
`DiskPressure`, kubelet evicts the build pod (`Failed (BuildPodEvicted)`) and keeps the
scheduling taint for up to 5 minutes even after space is freed. See item 4 in
[OpenShift-specific notes / pitfalls](#openshift-specific-notes--pitfalls) for freeing
space, wait for `DiskPressure=False`, then re-run `./scripts/openshift-jenkins.sh run`; the
build stage already prunes builder pods before and after every build.

The [Jenkinsfile](Jenkinsfile) runs on the built-in node (no Kubernetes plugin / agent pods,
so it adds no pod memory requests on CRC) and calls [scripts/jenkins-ci.sh](scripts/jenkins-ci.sh):

1. **Login to OpenShift** — `oc login` with the mounted ServiceAccount token; writes a
   temporary kubeconfig at `/tmp/jenkins-ci-kubeconfig`.
2. **Python tests** — streams the checkout into a Running `api` pod's `/tmp` via `oc exec`
   and runs `pytest tests -q` using the image's runtime dependencies (installs only
   `requirements-dev.txt` / pytest into `/tmp/pytest-deps`, with `POSTGRES_HOST=localhost`
   and `POSTGRES_PORT=5432` like the Tekton `python-test` task).
3. **Build image** — `scripts/openshift-deploy.sh build` (binary Docker build to
   ImageStream `api:latest`, waits for `Complete` and prunes builder pods).
4. **Deploy** — `scripts/openshift-deploy.sh rollout`, then `scripts/grpc_smoke.py` inside
   the new `api` pod.
5. **Verify** — `scripts/openshift-deploy.sh verify` (full live Route smoke test).

To change the Jenkins admin password: edit `JENKINS_ADMIN_PASSWORD` in
`openshift/jenkins/secret.yaml`, re-apply the stack (`./scripts/openshift-jenkins.sh apply`) and
restart the Deployment (`oc rollout restart deployment/jenkins -n jenkins`); the init script
recreates the admin user from the Secret on startup (changes made in the UI or a live Secret
patch are overwritten/ignored on the next apply/restart). To change the repo/branch Jenkins builds, edit `JENKINS_GIT_URL` /
`JENKINS_GIT_BRANCH` env vars on the Deployment (or edit the job in the UI). For a cluster
with a different apps domain, update `JENKINS_EXTERNAL_URL` on the Deployment and the
Route host is assigned automatically.

Teardown:

```bash
OC=~/.crc/bin/oc/oc
$OC delete project jenkins
$OC delete rolebinding jenkins-ci-admin -n fastapi-postgres
```

Deleting project `jenkins` removes the namespace, Deployment, Service, Route, Secret and
PVC; the RoleBinding lives in `fastapi-postgres` and must be removed separately (or run
`$OC delete -k openshift/jenkins/`).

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

**CRC disk pressure:** the `openshift-console/downloads` deployment regenerates a ~3.2 GiB
archive directory in its emptyDir as soon as its pod starts, and can push kubelet past the default
ephemeral-storage eviction threshold (~4.6 GiB free), triggering `DiskPressure` evictions of Redis,
Icinga DB/Icinga Web 2 and `csi-hostpathplugin`. The Console UI (`deployment/console`) keeps working
without the CLI downloads server (which returns 503 when disabled). The stable workaround on this
31 GiB CRC disk is to keep `deployment/console` at 1/1, scale `console-operator` and `downloads` to
0, and add an `unmanaged: true` override for the `console-operator` Deployment to
`ClusterVersion.spec.overrides` (preserving existing overrides) so CVO does not restore it:

```bash
OC=~/.crc/bin/oc/oc
$OC --context crc-admin scale deployment/console-operator -n openshift-console-operator --replicas=0
$OC --context crc-admin scale deployment/downloads -n openshift-console --replicas=0
# Also add {"group":"apps","kind":"Deployment","name":"console-operator",
# "namespace":"openshift-console-operator","unmanaged":true} to ClusterVersion.spec.overrides
# (keep the existing overrides), then confirm deployment/console remains 1/1.
```

Do not restore `console-operator` on this 31 GiB disk unless disk headroom has been increased — it
recreates `downloads`, which refills the emptyDir and can trigger `DiskPressure` again.

While the operator is down, delete any stale downloads pod (`$OC delete pod -n openshift-console -l
app=downloads --ignore-not-found`). For extra build headroom, prune unused images with
`crictl rmi --prune` inside the CRC VM and delete rotated `/var/log/kube-apiserver/audit-*.log`
files (this does not affect the active `audit.log`). Typical cleanup after a pressure episode
(run inside the CRC VM via `ssh -i ~/.crc/machines/crc/id_ed25519 -p 2222 core@127.0.0.1`):

```bash
sudo crictl --timeout 120s rmi --prune
sudo journalctl --vacuum-size=40M
sudo find /var/log -name '*.log.*' -o -name '*.gz' | xargs -r sudo rm -f
# Also prune old API images from the internal registry if needed:
OC=~/.crc/bin/oc/oc
$OC adm prune images --keep-younger-than=1h --keep-tag-revisions=1 \
  --registry-url=default-route-openshift-image-registry.apps-crc.testing --force-insecure --confirm
```

If headroom is still tight, temporarily scale non-essential monitoring replicas to 0 and
scale them back to 1 after the build (their images will be re-pulled on restart). Completed builder pods keep several GiB of
npm/pip cache layers each; the deploy script and the `image-build` Task delete builder pods
(`<build>-build`, resolved from `buildconfig=api`) before and after every build to prevent a second
build from triggering `DiskPressure` again. After freeing space, kubelet's
`eviction-pressure-transition-period` is 5 minutes, so `DiskPressure`/the scheduling taint can linger
even though `df` already shows free space — wait for it to clear before rebuilding. The `image-build`
Task also waits for the Build object to reach a final phase after `oc start-build --follow` (the
command can return while the phase is still `Running`).

Evicted pods are not garbage-collected on a small single-node cluster; they stay behind as
`Failed`/`Completed` objects (`argocd-repo-server` accumulates many across `DiskPressure` events).
Delete them after a pressure episode to reclaim etcd/API objects and keep `oc get pods` readable:

```bash
OC=~/.crc/bin/oc/oc
$OC delete pod --all-namespaces --field-selector=status.phase=Failed
$OC delete pod -n argocd --field-selector=status.phase=Succeeded
```

Every Argo CD component in [openshift/argocd/argocd.yaml](openshift/argocd/argocd.yaml) sets
ephemeral-storage requests/limits (repo-server `1Gi`, server/controller `512Mi`, redis `256Mi`) so a
runaway `repo-server` `/tmp` cache cannot fill the node disk and trigger another eviction cascade.

Do not set Console's `managementState` to `Unmanaged` instead: that makes `crc start` fail with
`console` and `image-registry` reported as unavailable and stops `openshift-console/console-config`
regeneration (the current workaround keeps `managementState: Managed` and only overrides/scales the
`console-operator` Deployment). If PVC mounts fail after evictions with `driver name
kubevirt.io.hostpath-provisioner not found in the list of registered CSI drivers`, delete the
evicted `csi-hostpathplugin` pod in namespace `hostpath-provisioner` so the DaemonSet recreates it.
After installing OpenShift Pipelines, make sure `pipelines-console-plugin` is in
`Console.spec.plugins` and in the `console-config` ConfigMap under `plugins`, `pluginsOrder`, and
`i18nNamespaces` (URL `https://pipelines-console-plugin.openshift-pipelines.svc.cluster.local.:8443/`),
then restart `deployment/console` in `openshift-console`.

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

## Icinga (Icinga 2 + Icinga DB + Icinga Web 2)

A self-contained Icinga monitoring stack — Icinga 2 master, Icinga DB, Icinga Web 2 (with the
`icingadb` module), PostgreSQL and Redis — runs in its own `icinga` namespace from manifests in
[openshift/icinga/](openshift/icinga/) (no OperatorHub install). These manifests are excluded from
[openshift/kustomization.yaml](openshift/kustomization.yaml) — Argo CD manages only the
`fastapi-postgres` app namespace.

| File | Contents |
|---|---|
| `kustomization.yaml` | Applies `namespace.yaml`, `secret.yaml`, `postgres.yaml`, `redis.yaml`, `openshift-rbac.yaml`, `openshift-monitoring.yaml`, `icinga2.yaml`, `icingadb.yaml` and `icingaweb2.yaml` |
| `namespace.yaml` | Namespace `icinga` + ServiceAccount `icinga` (shared by all five components; bound to the `anyuid` SCC) |
| `secret.yaml` | Placeholder Secret `icinga-secrets`: Postgres superuser, Icinga DB/Web DB roles, Icinga 2 API user and Icinga Web admin passwords (local CRC only) |
| `openshift-rbac.yaml` | ClusterRole/ClusterRoleBinding `icinga-openshift-monitor`: read-only `get`/`list` on `nodes`, `clusteroperators` and `clusterversions` for the `icinga` ServiceAccount |
| `openshift-monitoring.yaml` | ConfigMap `icinga-openshift-monitoring`: container-safe `hosts.conf`/`services.conf`, host `openshift`, 9 self-monitoring services, check commands and `check_openshift.pl` (Perl `JSON::PP` + `curl`) |
| `postgres.yaml` | ConfigMap `icinga-postgres-init` (creates roles/databases `icingadb` and `icingaweb` and the `citext` extension on first start), PVC `icinga-postgres-data` (1Gi), Deployment `icinga-postgres` (`postgres:16-alpine`, `Recreate`, `pg_isready` probes) and Service `postgres:5432` |
| `redis.yaml` | Deployment `icingadb-redis` (`redis:7.4.12-alpine`, `emptyDir` work queue, `redis-cli ping` probes) and Service `redis:6379` |
| `icinga2.yaml` | PVC `icinga2-data` (1Gi), Deployment `icinga2` (`icinga/icinga2:2.16.7`, `Recreate`, `hostname: icinga2`, API port `5665`) with init container `seed-data`, and Service `icinga2:5665` |
| `icingadb.yaml` | Deployment `icingadb` (`icinga/icingadb:1.6.0`; auto-imports the Icinga DB schema into the empty `icingadb` database and syncs Redis → PostgreSQL) |
| `icingaweb2.yaml` | PVC `icingaweb2-data` (1Gi), Deployment `icingaweb2` (`icinga/icingaweb2:2.14.1`, `Recreate`; env-based config for DB auth, admin user, `icingadb` module, Redis and the Icinga 2 API command transport), Service `icingaweb2:8080` and edge-TLS Route with HTTP → HTTPS redirect (`icingaweb2-icinga.apps-crc.testing`) |

```bash
OC=~/.crc/bin/oc/oc
$OC apply -k openshift/icinga/
$OC adm policy add-scc-to-user anyuid -z icinga -n icinga
# SCCs are applied at pod admission: recreate pods created before the binding.
$OC delete pod --all -n icinga --ignore-not-found
$OC rollout status deployment/icinga-postgres -n icinga --timeout=180s
$OC rollout status deployment/icingadb-redis -n icinga --timeout=120s
$OC rollout status deployment/icinga2 -n icinga --timeout=180s
$OC rollout status deployment/icingadb -n icinga --timeout=180s
$OC rollout status deployment/icingaweb2 -n icinga --timeout=180s
$OC get pods,svc,route,pvc -n icinga
```

| | |
|---|---|
| **Icinga Web 2 UI** | https://icingaweb2-icinga.apps-crc.testing |
| **Icinga login** | `icingaadmin` / `admin123` (placeholder `ICINGAWEB_ADMIN_PASSWORD` in Secret `icinga-secrets` — change it for anything other than local CRC) |
| **PostgreSQL** | `postgres:5432` in-cluster; database `icingadb` (role `icingadb`) for monitoring data and `icingaweb` (role `icingaweb`) for Web config/users/groups |
| **Redis** | `redis:6379` in-cluster (`icingadb-redis`, transient work queue) |
| **Icinga 2 API** | `https://icinga2:5665` in-cluster, ApiUser `icingaweb` (only Icinga Web 2 is exposed externally; the API is not routed) |
| **Local host** | Host `icinga2`: 7 container-safe checks (`disk`, `icinga`, `load`, `ping4`, `ping6`, `procs`, `users`) |
| **OpenShift monitor host** | Host `openshift`: API `healthz`/`readyz`/`livez`, API certificate expiry, Console/OAuth routes, ClusterOperators, Nodes and ClusterVersion (9 services) |
| **Pages** | Dashboard, Overview → Hosts (`/icingadb/hosts`) and Services (`/icingadb/services`), Problems, Tactical Overview (`/icingadb/tactical`), System → Health (`/health`) |

The `postgres`/`redis` images and the fixed-UID images (Icinga 2 `5665`, Icinga DB `1001`,
Icinga Web 2 `33`) run under ServiceAccount `icinga`, which is bound to `anyuid` (cluster-admin
required, same as PostgreSQL/Grafana). **Do not add a `seccompProfile`** — this cluster's `anyuid`
SCC rejects it. Bind the SCC before the Deployments first start (or recreate the pods afterwards),
otherwise they are admitted under `restricted-v2` with an arbitrary UID and fail (e.g. PostgreSQL
`chmod ... Operation not permitted`).

Icinga 2 stores its config, CA/certs, logs and cache under `/data` (symlinked to `/etc/icinga2`,
`/var/lib/icinga2`, etc.), so the PVC is mounted at `/data`. The official image bakes the default
config tree into `/data`, but a Kubernetes PVC mounted there hides it (Docker's named-volume
copy-up does not run for Kubernetes volumes), so init container `seed-data` copies the image's
`/data` onto a fresh PVC when `/data/etc/icinga2/icinga2.conf` is missing. The Deployment uses
`args:` (not `command:`) to keep the image entrypoint: with `ICINGA_MASTER=1` and `ICINGA_CN=icinga2`
it runs `icinga2 node setup --master` once (when no CA exists in `/data`) and creates the node
certificate/CA; the wrapper then writes `features-enabled/icingadb.conf` (Redis at `redis:6379`),
`features-enabled/api.conf` (`ApiListener` with `accept_config`/`accept_commands` and `TicketSalt`,
listening on `5665`), `conf.d/icingaweb-api-user.conf` (`ApiUser "icingaweb"` for Icinga Web 2),
overwrites `conf.d/hosts.conf` and `conf.d/services.conf` from `/opt/icinga-openshift/` (ConfigMap
`icinga-openshift-monitoring`), and copies `conf.d/openshift-monitoring.conf` from the same mount,
then `exec icinga2 daemon`. The API listener is required both for the readiness probe and for
Icinga Web 2 actions (acknowledge, downtime, reschedule). Keeping `icinga2-data` preserves the CA
and certs so node setup is skipped on restarts; deleting the PVC re-runs node setup. Do not add
unrelated `ICINGA_*` environment variables — the image entrypoint interprets them as setup options.

The image's example `hosts.conf`/`services.conf` assume a virtual machine and produce four noisy
failures inside the Icinga 2 container: `http` (nothing listens on port 80), `ssh` (port 22 closed),
`swap` (no swap) and `disk /` (overlay `/` is not reported by `check_disk`). The wrapper therefore
overwrites both files on every start with the container-safe versions in ConfigMap
`icinga-openshift-monitoring`: host `icinga2` keeps running checks for `disk` (mounted filesystems),
`icinga`, `load`, `ping4`, `ping6`, `procs` and `users`; the HTTP, SSH, Swap and `disk /` rules are
removed.

Icinga DB connects to PostgreSQL and Redis, imports its schema into the empty `icingadb` database
(`--database-auto-import` default) and syncs configuration/state/history from Redis. Icinga Web 2
generates its `.ini` files from the `icingaweb.*` environment variables, imports its own schema
into the `icingaweb` database, ensures the admin user from `ICINGAWEB_ADMIN_PASSWORD` and serves
Apache on port `8080`. Its probes use `tcpSocket` on `http` because unauthenticated requests to `/`
redirect to `/authentication/login` (or return 403 to some probes). The Route uses edge TLS with
HTTP → HTTPS redirect, same as the API/Grafana Routes.

Redis uses `emptyDir` (transient work queue), so a restarted Redis pod starts empty. After a Redis
restart, Icinga DB logs `Waiting for Icinga 2 to write into Redis...`; restart the Icinga 2 pod
(`$OC delete pod -n icinga -l app=icinga2`) so it re-dumps its configuration and state into the
fresh Redis, after which `icingadb` logs `Taking over` and `Finished config sync` again. If CRC hits
`DiskPressure` (see the disk-pressure notes above), kubelet can evict Redis, Icinga DB and Icinga Web
2 at once; free disk, wait for `DiskPressure=False`, clean up evicted/completed pods, and confirm the
`hostpath-provisioner` `csi-hostpathplugin` pod is `4/4 Running` so PVC-backed pods can mount again.

All five components request only `8Mi` memory (CPU requests `20m` for PostgreSQL/Icinga 2/Icinga Web 2,
`10m` for Redis/Icinga DB and the `seed-data` init container) with small limits (`256Mi` for
PostgreSQL/Icinga 2/Icinga Web 2, `128Mi` for Icinga DB, `64Mi` for Redis). This is deliberate:
the CRC node is ~99% allocated on memory requests and larger requests stay `Pending`. Images are
pinned small (`icinga/icinga2:2.16.7`, `icinga/icingadb:1.6.0`, `icinga/icingaweb2:2.14.1`,
`postgres:16-alpine`, `redis:7.4.12-alpine`); free CRC disk first if `DiskPressure` is active (see
the disk-pressure notes above) before the first image pull.

### OpenShift self-monitoring

`openshift-monitoring.yaml` adds host `openshift` to Icinga 2. Its 9 services check the cluster
itself from inside the `icinga2` pod:

| Service | Check | Result |
|---|---|---|
| `OpenShift API healthz` / `readyz` / `livez` | `check_curl` against `https://kubernetes.default.svc:443/<endpoint>` with the mounted service-account CA (`-D` verifies the certificate) | OK on HTTP 200 |
| `OpenShift API certificate` | `check_curl -C 30,7` against `kubernetes.default.svc:443` | WARNING below 30 days, CRITICAL below 7 days |
| `OpenShift Console` | `check_curl -H console-openshift-console.apps-crc.testing -I 192.168.127.2` against `/healthz` | OK on HTTP 200 |
| `OpenShift OAuth` | `check_curl -H oauth-openshift.apps-crc.testing -I 192.168.127.2` against `/healthz` | OK on HTTP 200 |
| `OpenShift Cluster Operators` | `check_openshift.pl --check cluster-operators` via the Kubernetes API (`clusteroperators`) | CRITICAL if any operator is not `Available=True` or is `Degraded=True`; WARNING while `Progressing=True` |
| `OpenShift Nodes` | `check_openshift.pl --check nodes` via the Kubernetes API (`nodes`) | CRITICAL if a node is not `Ready` or reports `DiskPressure`/`MemoryPressure`/`PIDPressure` |
| `OpenShift Cluster Version` | `check_openshift.pl --check cluster-version` via the Kubernetes API (`clusterversions/version`) | CRITICAL if `Available!=True` or `Failing=True`; WARNING while `Progressing=True` |

The host itself (`openshift` in `/icingadb/hosts`) is checked with the API `healthz` endpoint.
`openshift-rbac.yaml` creates the cluster-scoped `icinga-openshift-monitor` ClusterRole and
ClusterRoleBinding granting only `get`/`list` on `nodes`, `clusteroperators` and `clusterversions`
to ServiceAccount `icinga` in namespace `icinga`; the script reads the token and CA from
`/var/run/secrets/kubernetes.io/serviceaccount/`. `check_openshift.pl` needs only `/usr/bin/perl`
(with core `JSON::PP`) and `curl`, both present in `icinga/icinga2:2.16.7`. The ConfigMap is mounted
at `/opt/icinga-openshift`; the Icinga 2 wrapper copies `hosts.conf`, `services.conf` and
`openshift.conf` from it into `/data/etc/icinga2/conf.d/` on every container start, so restart
`deployment/icinga2` after editing the ConfigMap. The Console and OAuth check commands use the CRC
route hostnames `console-openshift-console.apps-crc.testing` and
`oauth-openshift.apps-crc.testing`, but connect directly to CRC's apps ingress VIP `192.168.127.2`
with `check_curl -I` (`-H` still supplies the Host header and SNI). This avoids occasional
`getaddrinfo returned -5` / `Unable to lookup IP address` failures caused by CoreDNS upstream
timeouts to `192.168.127.1:53` for `*.apps-crc.testing`. Update both the route hostnames and
`vars.openshift_route_ip` for another cluster's apps domain/ingress VIP.

Verify the OpenShift checks:

```bash
OC=~/.crc/bin/oc/oc
for check in cluster-operators nodes cluster-version; do
  $OC exec -n icinga deploy/icinga2 -c icinga2 -- \
    /usr/bin/perl /opt/icinga-openshift/check_openshift.pl --check "$check"
done
# In Icinga Web 2: Overview -> Hosts shows `openshift` (up), Overview -> Services shows its 9 services.
```

Verify the stack:

```bash
OC=~/.crc/bin/oc/oc
$OC get pods,svc,route,pvc -n icinga
$OC logs deployment/icinga2 -n icinga --tail=20
$OC logs deployment/icingadb -n icinga --tail=20
# Route responds: guest / redirects (302) to /authentication/login
curl -sk -o /dev/null -w '%{http_code} -> %{redirect_url}\n' https://icingaweb2-icinga.apps-crc.testing/
# Icinga Web sets a cookie on first visit; use a cookie jar to get the 200 login page
curl -sk -c /tmp/icinga.cookies -b /tmp/icinga.cookies -L -o /dev/null -w '%{http_code}\n' \
  https://icingaweb2-icinga.apps-crc.testing/authentication/login
```

`icinga2` logs should show `ApiListener: Started new listener on '[::]:5665'` and
`IcingaDB: Connected to Redis server`; `icingadb` logs should show `Finished config sync` and
`Taking over`. Log in at https://icingaweb2-icinga.apps-crc.testing with `icingaadmin` / `admin123`:
**System → Health** (`/health`) reports Icinga DB and Redis **OK**, and **Overview → Hosts** /
**Services** (`/icingadb/hosts`, `/icingadb/services`) show host `icinga2` with its 7 container-safe
local checks and host `openshift` with its 9 self-monitoring services — all 16 services should be
OK. To verify the API user directly, port-forward the Icinga 2 Service:

```bash
OC=~/.crc/bin/oc/oc
$OC port-forward -n icinga svc/icinga2 5665:5665 &
curl -sk -u icingaweb:icingaweb-api123 https://127.0.0.1:5665/v1/status/IcingaApplication
```

To change credentials, edit Secret `icinga-secrets` and restart the affected Deployments (`env`
`secretKeyRef`s are read only at pod creation; `ICINGAWEB_API_PASSWORD` must match in both
`icinga2` and `icingaweb2`, so restart both). The PostgreSQL init script runs only on an empty
PVC: changing the DB passwords after `icinga-postgres-data` exists also needs `ALTER ROLE` in
PostgreSQL or recreating the PVC. The Icinga Web admin password is seeded into the `icingaweb`
database as well; change it in **My Account** or recreate `icingaweb2-data` if it was already
initialised.

Teardown: `$OC delete project icinga` removes the namespace, Route, workloads and all three PVCs
(the SCC binding is namespaced by ServiceAccount and goes away with the project). The OpenShift
monitoring RBAC objects are cluster-scoped and must be removed separately:

```bash
$OC delete clusterrole/icinga-openshift-monitor clusterrolebinding/icinga-openshift-monitor
```

## Nagios Core (OpenShift monitoring)

A standalone Nagios Core 4.5.15 instance (with Apache/PHP CGIs and monitoring
plugins 2.5) runs in its own `nagios` namespace from manifests in
[openshift/nagios/](openshift/nagios/) (no OperatorHub install). These manifests
are excluded from [openshift/kustomization.yaml](openshift/kustomization.yaml) -
Argo CD manages only the `fastapi-postgres` app namespace.

| File | Contents |
|---|---|
| `kustomization.yaml` | Applies `namespace.yaml`, `secret.yaml`, `openshift-rbac.yaml`, `openshift-monitoring.yaml` and `nagios.yaml` |
| `namespace.yaml` | Namespace `nagios` + ServiceAccount `nagios` (bound to the `anyuid` SCC) |
| `secret.yaml` | Placeholder Secret `nagios-secrets` with `NAGIOSADMIN_PASSWORD` (local CRC only) |
| `openshift-rbac.yaml` | ClusterRole/ClusterRoleBinding `nagios-openshift-monitor`: read-only `get`/`list` on `nodes`, `clusteroperators` and `clusterversions` for the `nagios` ServiceAccount |
| `openshift-monitoring.yaml` | ConfigMap `nagios-openshift-monitoring`: `openshift.cfg` (hosts `openshift` with 9 self-monitoring services and `fastapi-postgres` with 7 app services, 5 service groups, commands, contact/contactgroup/timeperiod) and `check_openshift.pl` (Perl `JSON::PP` + `curl`) |
| `nagios.yaml` | Deployment `nagios` (`docker.io/manios/nagios:4.5.15`, wrapper that configures Apache/`nagios.cfg` then runs the image entrypoint), Service `nagios:80` (target 8080) and edge-TLS Route with HTTP -> HTTPS redirect (`nagios-nagios.apps-crc.testing`) |

```bash
OC=~/.crc/bin/oc/oc
$OC apply -k openshift/nagios/
$OC adm policy add-scc-to-user anyuid -z nagios -n nagios
# SCCs are applied at pod admission: recreate pods created before the binding.
$OC delete pod --all -n nagios --ignore-not-found
$OC rollout status deployment/nagios -n nagios --timeout=180s
$OC get pods,svc,route -n nagios
```

| | |
|---|---|
| **Nagios UI** | https://nagios-nagios.apps-crc.testing/nagios/ |
| **Nagios login** | `nagiosadmin` / `admin123` (HTTP Basic auth; placeholder `NAGIOSADMIN_PASSWORD` in Secret `nagios-secrets` - change it for anything other than local CRC) |
| **Monitored hosts** | `openshift`: API `healthz`/`readyz`/`livez`, API certificate expiry, Console/OAuth routes, ClusterOperators, Nodes and ClusterVersion (9 services). `fastapi-postgres`: FastAPI `/docs`/`/openapi.json`/`/metrics`/`/news`, Route `/docs`, PostgreSQL TCP and postgres_exporter `pg_up` (7 services) |
| **Storage** | None - `/opt/nagios/etc` and `/opt/nagios/var` are container-local and recreated on pod start (no PVC) |

The `manios/nagios:4.5.15` image runs `runsvdir` as root, managing Apache
(`httpd`), Nagios and rsyslog; Apache serves the CGIs and the entrypoint
creates `/opt/nagios/etc/htpasswd.users` from `NAGIOSADMIN_USER` /
`NAGIOSADMIN_PASS`. ServiceAccount `nagios` must therefore be bound to
`anyuid` (cluster-admin required) before the pod starts, otherwise admission
under `restricted-v2` fails. Do not add a `seccompProfile` (this cluster's
`anyuid` SCC rejects it).

The Deployment overrides the container `command` with a small wrapper that:
rewrites Apache's `Listen 80` to `Listen 8080` (no privileged port needed);
deletes the image's default `cfg_file=` lines from `/opt/nagios/etc/nagios.cfg`
and appends `cfg_file=/opt/nagios-openshift/openshift.cfg`; then `exec`s
`/usr/local/bin/start_nagios` (the image entrypoint). This prevents the image's
VM-oriented example checks (`localhost`/printers/switches/Windows) from being
loaded at all. No PVC is mounted, so status/state/logs are ephemeral and
`htpasswd.users` is recreated on every pod start. Probes are `tcpSocket` on
`8080` because Apache Basic auth returns `401` for unauthenticated `/nagios/`.
After editing ConfigMap `nagios-openshift-monitoring`, restart
`deployment/nagios` so the new ConfigMap is mounted/read and Nagios reloads it
(`oc rollout restart deployment/nagios -n nagios`).

`openshift.cfg` mirrors Icinga's OpenShift self-monitoring:

| Service | Check | Result |
|---|---|---|
| `OpenShift API healthz` / `readyz` / `livez` | `check_http -H kubernetes.default.svc -S --sni --verify-host -p 443 -u /<endpoint> -e 200` | OK on HTTP 200 |
| `OpenShift API certificate` | `check_http -H kubernetes.default.svc -S --sni -p 443 -C 30,7` | WARNING below 30 days, CRITICAL below 7 days |
| `OpenShift Console` | `check_http -I 192.168.127.2 -H console-openshift-console.apps-crc.testing -S --sni --verify-host -u /healthz -e 200` | OK on HTTP 200 |
| `OpenShift OAuth` | `check_http -I 192.168.127.2 -H oauth-openshift.apps-crc.testing -S --sni --verify-host -u /healthz -e 200` | OK on HTTP 200 |
| `OpenShift Cluster Operators` | `check_openshift.pl --check cluster-operators` via Kubernetes API (`clusteroperators`) | CRITICAL if any operator is not `Available=True` or is `Degraded=True`; WARNING while `Progressing=True` |
| `OpenShift Nodes` | `check_openshift.pl --check nodes` via Kubernetes API (`nodes`) | CRITICAL if a node is not `Ready` or reports `DiskPressure`/`MemoryPressure`/`PIDPressure` |
| `OpenShift Cluster Version` | `check_openshift.pl --check cluster-version` via Kubernetes API (`clusterversions/version`) | CRITICAL if `Available!=True` or `Failing=True`; WARNING while `Progressing=True` |

The `fastapi-postgres` host monitors the app in namespace `fastapi-postgres`
without extra RBAC or stored DB credentials:

| Service | Check | Result |
|---|---|---|
| `FastAPI docs` / `FastAPI OpenAPI` / `FastAPI metrics` / `FastAPI news` | `check_http -H api.fastapi-postgres.svc.cluster.local -p 8001 -u /<path> -e 200` | OK on HTTP 200 |
| `FastAPI Route docs` | `check_http -I 192.168.127.2 -H api-fastapi-postgres.apps-crc.testing -S --sni --verify-host -p 443 -u /docs -e 200` | OK on HTTP 200 (exercises router/TLS/Host) |
| `PostgreSQL TCP` | `check_tcp -H postgres.fastapi-postgres.svc.cluster.local -p 5432` | OK when the port accepts connections |
| `PostgreSQL exporter` | `check_http -H postgres-exporter.fastapi-postgres.svc.cluster.local -p 9187 -u /metrics -s "pg_up 1" -e 200` | OK when `pg_up 1` is reported (exporter can query the DB) |

The `fastapi-postgres` host check is `FastAPI docs` (`/docs`). If the exporter
is down or cannot reach PostgreSQL, `PostgreSQL exporter` alerts even if plain
TCP on 5432 still connects (that check only covers listener availability).

`openshift.cfg` also defines 5 service groups (shown under **Service Groups**
in the UI and `status.cgi?servicegroup=all&style=summary`):

| Service group | Members |
|---|---|
| `openshift-api` | OpenShift API healthz/readyz/livez and API certificate (4) |
| `openshift-web` | OpenShift Console and OAuth (2) |
| `openshift-cluster` | OpenShift Cluster Operators, Nodes and Cluster Version (3) |
| `fastapi` | FastAPI docs, OpenAPI, metrics, news and Route docs (5) |
| `postgresql` | PostgreSQL TCP and PostgreSQL exporter (2) |

Nagios requires at least one contact/contactgroup and notification command even
when notifications are disabled, so `openshift.cfg` defines a no-op
`nagiosadmin` contact/`admins` contactgroup (`/bin/true` notification commands)
and disables notifications on the hosts and all services; alerts are viewed in
the web UI. The `openshift` host check uses `/healthz`.

`openshift-rbac.yaml` creates the cluster-scoped `nagios-openshift-monitor`
ClusterRole and ClusterRoleBinding granting only `get`/`list` on `nodes`,
`clusteroperators` and `clusterversions` to ServiceAccount `nagios` in namespace
`nagios`; `check_openshift.pl` reads the token and CA from
`/var/run/secrets/kubernetes.io/serviceaccount/`. The script needs only
`/usr/bin/perl` (core `JSON::PP`) and `curl`, both present in the Nagios image.
Monitoring-plugins 2.5 `check_http` does not support `--ca-cert`, so API checks
use `-S --sni --verify-host` instead. Console and OAuth checks use the CRC route
hostnames but connect directly to CRC's apps ingress VIP `192.168.127.2` via
`-I` (`-H` supplies Host header/SNI), avoiding intermittent CoreDNS upstream
timeouts to `192.168.127.1:53` for `*.apps-crc.testing`; update the hostnames
and VIP for another cluster.

Verify the stack and checks:

```bash
OC=~/.crc/bin/oc/oc
$OC get pods,svc,route -n nagios
$OC logs deployment/nagios -n nagios --tail=30
$OC exec -n nagios deploy/nagios -- /opt/nagios/bin/nagios -v /opt/nagios/etc/nagios.cfg
for check in cluster-operators nodes cluster-version; do
  $OC exec -n nagios deploy/nagios -- \
    /usr/bin/perl /opt/nagios-openshift/check_openshift.pl --check "$check"
done
# Guest request returns 401; authenticated request returns 200
curl -sk -o /dev/null -w '%{http_code}\n' https://nagios-nagios.apps-crc.testing/nagios/
curl -sk -u nagiosadmin:admin123 -o /dev/null -w '%{http_code}\n' \
  https://nagios-nagios.apps-crc.testing/nagios/
# Status CGI shows hosts `openshift` and `fastapi-postgres` UP with 16 services OK
curl -sk -u nagiosadmin:admin123 \
  'https://nagios-nagios.apps-crc.testing/nagios/cgi-bin/status.cgi?host=all' \
  | grep -c "statusOK"
```

`nagios -v` should report `Checked 2 hosts`, `Checked 16 services`,
`Checked 5 service groups`, `Total Warnings: 0`, `Total Errors: 0`; the status
CGI should contain 16 `statusOK` cells, and
`status.cgi?servicegroup=all&style=summary` should list the 5 service groups
with all members OK. The image's rsyslog may log
`file '/dev/stdout': open error: Symbolic link loop` at startup (from the
image's `/etc/rsyslog.conf`); it does not affect Nagios, Apache/CGIs or the
Route.

To change the web login password, update Secret `nagios-secrets`
(`NAGIOSADMIN_PASSWORD`), restart `deployment/nagios`, and let the entrypoint
recreate `htpasswd.users` from the new value:

```bash
$OC patch secret nagios-secrets -n nagios --type merge \
  -p '{"stringData":{"NAGIOSADMIN_PASSWORD":"NEW_PASSWORD"}}'
$OC rollout restart deployment/nagios -n nagios
```

Teardown: `$OC delete project nagios` removes the namespace, Route, Deployment,
Service and Secret (the SCC binding is namespaced by ServiceAccount and goes
away with the project). The OpenShift monitoring RBAC objects are
cluster-scoped and must be removed separately:

```bash
$OC delete clusterrole/nagios-openshift-monitor clusterrolebinding/nagios-openshift-monitor
```

## Teardown

```bash
OC=~/.crc/bin/oc/oc
$OC delete project fastapi-postgres
$OC adm policy remove-scc-from-user anyuid -z postgres -n fastapi-postgres
```

The SCC binding is namespaced by service account and is removed automatically with the project, but
the explicit command keeps things tidy if you recreated the namespace. The CRC VM itself is stopped
with `crc stop` (or deleted with `crc delete`).
