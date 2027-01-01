# FastAPI + PostgreSQL + AI

FastAPI REST API with PostgreSQL database using async SQLAlchemy (asyncpg), featuring JWT authentication, AI-powered features, and a React frontend.

**Live deployment (OpenShift Local / CRC):** https://api-fastapi-postgres.apps-crc.testing
([Swagger UI](https://api-fastapi-postgres.apps-crc.testing/docs) · [OpenShift console](https://console-openshift-console.apps-crc.testing))
— log in with `admin` / `admin123`. GitOps: [Argo CD](https://argocd-server-argocd.apps-crc.testing) · Monitoring: [Grafana](https://grafana-grafana.apps-crc.testing) (`admin` / `admin123`; dashboards [OpenShift Cluster](https://grafana-grafana.apps-crc.testing/d/openshift-cluster), [FastAPI + PostgreSQL](https://grafana-grafana.apps-crc.testing/d/fastapi-postgres) and [Prometheus Overview](https://grafana-grafana.apps-crc.testing/d/prometheus-overview)) + [Prometheus](https://prometheus-grafana.apps-crc.testing) · Icinga: [Icinga Web 2](https://icingaweb2-icinga.apps-crc.testing) (`icingaadmin` / `admin123`) · Nagios: [Nagios Core](https://nagios-nagios.apps-crc.testing) (`nagiosadmin` / `admin123`) · Cluster management: [Portainer CE](https://localhost:9443) (via Agent). See [OpenShift Deployment](#openshift-deployment) and [OPENSHIFT_RUNBOOK.md](OPENSHIFT_RUNBOOK.md).

### Deployments

| Target | URL / access | Entrypoint | Runbook |
|--------|--------------|------------|---------|
| **OpenShift Local (CRC)** | https://api-fastapi-postgres.apps-crc.testing · Argo CD: https://argocd-server-argocd.apps-crc.testing · Grafana: https://grafana-grafana.apps-crc.testing (dashboards `/d/openshift-cluster`, `/d/fastapi-postgres`, `/d/prometheus-overview`) · Prometheus: https://prometheus-grafana.apps-crc.testing · Icinga Web 2: https://icingaweb2-icinga.apps-crc.testing · Nagios Core: https://nagios-nagios.apps-crc.testing · Portainer CE: https://localhost:9443 | `./scripts/openshift-pipeline.sh all` (Tekton CI) / `./scripts/openshift-jenkins.sh all` (Jenkins CI) | [OPENSHIFT_RUNBOOK.md](OPENSHIFT_RUNBOOK.md) |
| Azure Container Apps | https://ca-fastapi-ai.jollywave-3dee1d3c.germanywestcentral.azurecontainerapps.io | `./scripts/deploy-azure.sh` | [AZURE_RUNBOOK.md](AZURE_RUNBOOK.md) |
| AWS (ECS Fargate + RDS) | https://d35rlqsnxkzzzn.cloudfront.net | `./scripts/aws-deploy.sh` | [AWS_RUNBOOK.md](AWS_RUNBOOK.md) |
| Kubernetes / minikube | NodePort or `kubectl port-forward` | `kubectl apply -f k8s/` (or Terraform/Helm) | [Kubernetes](#kubernetes), [Terraform Deployment](#terraform-deployment) |

### Tested Web Sites

Last checked: 2026-12-29 from the local machine (`curl`, browser `Accept: text/html`).

| Site | URL | Result |
|------|-----|--------|
| OpenShift app (React SPA + API) | https://api-fastapi-postgres.apps-crc.testing | ✅ 200 at `/` (browser); `/docs`, `/redoc`, `/openapi.json`, `/news`, `/metrics` 200; `/users`, `/roles`, `/devices`, `/events` return 401/307/405 as expected |
| OpenShift console | https://console-openshift-console.apps-crc.testing | ✅ 200 |
| OpenShift downloads | https://downloads-openshift-console.apps-crc.testing | ⚠️ 503 while `deployment/downloads` is scaled to 0 under the CRC disk-pressure workaround; Console UI stays 200 |
| Argo CD | https://argocd-server-argocd.apps-crc.testing | ✅ 200 (`fastapi-postgres` app `Synced` / `Healthy`) |
| Grafana | https://grafana-grafana.apps-crc.testing | ✅ 200 (`/api/health` version 12.4.3; login `admin`/`admin123`; Prometheus datasource healthy) |
| Grafana dashboard (OpenShift) | https://grafana-grafana.apps-crc.testing/d/openshift-cluster | ✅ **OpenShift Cluster** provisioned in folder `OpenShift` (38 panels, all PromQL queries succeed) |
| Grafana dashboard (app) | https://grafana-grafana.apps-crc.testing/d/fastapi-postgres | ✅ **FastAPI + PostgreSQL** provisioned in folder `Applications` (30 panels, all PromQL queries return data) |
| Grafana dashboard (Prometheus) | https://grafana-grafana.apps-crc.testing/d/prometheus-overview | ✅ **Prometheus Overview** provisioned in folder `Prometheus` (28 panels, all PromQL queries return data) |
| Prometheus | https://prometheus-grafana.apps-crc.testing | ✅ ready; all 6 scrape targets up (`prometheus`, `fastapi`, `postgres`, `node-exporter`, `kube-state-metrics`, `kubelet-cadvisor`); queries return data through Grafana |
| Icinga Web 2 | https://icingaweb2-icinga.apps-crc.testing | ✅ 200 login page; login `icingaadmin`/`admin123`; `/health` shows Icinga DB + Redis OK; `/icingadb/hosts` shows host `icinga2` (7 container-safe local checks) and host `openshift` (OpenShift self-monitoring, 9 checks) — all 16 services OK |
| Nagios Core | https://nagios-nagios.apps-crc.testing | ✅ 200 after Basic auth (`nagiosadmin` / `admin123`; `401` unauthenticated); 2 hosts UP / 16 services OK: `openshift` (9 checks: API healthz/readyz/livez, API certificate, Console/OAuth `/healthz`, Cluster Operators, Nodes, ClusterVersion) and `fastapi-postgres` (7 checks: API docs/OpenAPI/metrics/news, Route docs, PostgreSQL TCP, postgres_exporter `pg_up`) |
| Jenkins CI/CD | https://jenkins-jenkins.apps-crc.testing | ✅ 200 login page (`admin` / `admin123`); `fastapi-ci` pipeline job builds the `main` branch from GitHub (`Jenkinsfile`) after it is pushed |
| Portainer CE (Docker Desktop) | https://localhost:9443 | ✅ 200 |
| AWS CloudFront (HTTPS) | https://d35rlqsnxkzzzn.cloudfront.net | ✅ 200 at `/` (browser), `/index.html`, `/docs`, `/openapi.json`, `/news`; HTTP redirects to HTTPS |
| AWS ALB direct (HTTP) | http://fastapi-postgres-ai-prod-alb-1553405536.eu-north-1.elb.amazonaws.com | ✅ 200 |
| Azure Container Apps | https://ca-fastapi-ai.jollywave-3dee1d3c.germanywestcentral.azurecontainerapps.io | ❌ Connection timeout on port 443 at last check — redeploy with `./scripts/deploy-azure.sh` |

> A bare `curl` without `Accept: text/html` receives `404 {"detail":"Not Found"}` at `/` on CRC and CloudFront because [SPAMiddleware](main.py) only serves `index.html` for browser navigations; browsers and `/index.html` get 200.

### Pages

| Page | Description |
|------|-------------|
| Login | Authentication form, stores JWT token |
| Home | Dashboard with summary cards (users/roles/devices counts), AI summary button, device status pie chart, devices-per-role bar chart, and recent devices table |
| Users | User management (list, create, edit, delete) with role assignment |
| Devices | Device management (list, create, edit, delete) with live stream modal, Google Maps embed modal, and traffic analysis modal (YOLOv8 vehicle detection) |
| DevicesMap | Full-screen Leaflet map showing all devices as camera markers with tooltips, popups, and live stream modal |
| Roles | Role management with inline create/edit form and multi-select device associations |
| Events | Real-time event log showing device status changes, alarms, and info events |
| Logs | Live viewer for the combined API request/response + Python backend log (`logs/YYYY-MM-DD.log`) with pause, filter, auto-scroll, and expandable request/response bodies |
| News | Traffic news map with category filtering, location markers, and per-location map modal |
| Search Assistant | AI-powered search chat using LangGraph, Tavily API, and OpenRouter LLM |
| Data Analysis | Upload a supported data file and generate an interactive chart and analysis report; choose standard or deep analysis |

### Device Filtering

The Devices page automatically filters devices by the logged-in user's role via `?user_account=` query parameter. Users only see devices associated with their assigned role.

### Devices Map

The [DevicesMap](frontend/src/pages/DevicesMap.jsx) page displays all devices on a Leaflet map with:

- **Camera markers** — Custom SVG camera icons via `L.DivIcon` (no wrapper class for pixel-accurate positioning)
- **Tooltips** — Hover to see device name, type, and status
- **Popups** — Click for details (name, type, position, status) with a "Live Stream" button
- **Live Stream modal** — Displays the device's video stream from `Params.VideoStream`
- **Auto-fit bounds** — Map zooms to fit all device markers
- **Role-based filtering** — Shows only devices associated with the logged-in user's role
- **Deferred map init** — `invalidateSize()` called after modal transition to fix sizing in modal context
- **Code-split** — DevicesMap page is lazy-loaded via `React.lazy()`, excluded from the initial bundle

### Traffic Analysis

![Traffic Analysis](./Traffic.png)

The Devices page includes a **Traffic Analysis** feature that detects vehicles in video streams using YOLOv8:

- **Vehicle detection** — Analyzes video stream frames for cars, trucks, buses, motorcycles, and bicycles
- **Annotated image** — Returns the original image with detection bounding boxes drawn
- **Vehicle count** — Displays total detected vehicles and breakdown by class
- **Modal display** — Results shown in a modal with the annotated image

Backend endpoint: `POST /ai/traffic/cars` with `{ url: "<video_stream_url>" }`.

### AI Summary

The Home page includes an **AI Summary** button that generates a natural language summary of device statistics using OpenRouter:

- **Device statistics** — Summarizes total devices, active/error/offline counts, and recently updated devices
- **OpenRouter integration** — Calls the configured OpenRouter model via `POST /ai/summary`
- **Modal display** — Summary text shown in a modal dialog

Requires `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_BASE_MODEL` environment variables.

Transient OpenRouter failures (`429`, `500`, `502`, `503`, `504`) are retried up to 3 times with exponential backoff (2s, 4s). If all attempts fail, the error response includes OpenRouter's actual error message — e.g. upstream rate-limit details for free models such as `poolside/laguna-s-2.1:free`.

### Search Assistant (LangGraph)

![Search Assistant](./Search_Assistant.png)

The [Search Assistant](frontend/src/pages/AISearch.jsx) page provides an AI-powered chat interface for real-time web searches:

- **Chat interface** — Type questions in a chat-style UI with message history
- **LangGraph workflow** — 3-step pipeline: query understanding → web search → answer generation
- **Bilingual support** — Search keywords and answers match the query's language (German or English)
- **Bayern traffic detection** — Automatically uses BR.de data for Bayern/traffic queries (keywords: bayern, münchen, verkehr, stau, autobahn, etc.)
- **Tavily API** — Fetches real-time information from the internet
- **OpenRouter LLM** — Generates comprehensive answers using search results
- **In-memory cache** — 5-minute TTL cache for faster repeat queries
- **Fallback handling** — Falls back to LLM knowledge if search API is unavailable
- **Keyboard shortcut** — Press Enter to submit, Shift+Enter for new line
- **Code-split** — Page is lazy-loaded via `React.lazy()`, excluded from the initial bundle

Backend endpoint: `POST /ai/search` with `{ "query": "<user question>" }`.
Requires `TAVILY_API_KEY`, `LLM_BASE_URL`, and `LLM_BASE_MODEL` environment variables.

### Data Analysis

![Data Analysis](./Data_Analysis.png)

The [Data Analysis](frontend/src/pages/DataAnalysis.jsx) page uploads a data file and displays the resulting report in the browser. Use **Analyze** for the standard LangGraph workflow or **Deep Analyze** for a planner, per-task analyst, and report-writing workflow. Reports include findings and interactive charts, and the analysis language follows the dataset where possible.

The backend accepts CSV, TSV, Excel (`.xls`, `.xlsx`), JSON, JSONL/NDJSON, Parquet, Feather, XML, HTML/HTM, and Power BI (`.pbix`) files up to 50 MB. Re-uploading the same file to **Analyze** can return a cached result. Uploaded files and generated HTTP reports are handled in memory and temporary upload files are removed after processing; reports are not saved to `./output` by these endpoints.

Both endpoints are `POST /ai/data` and `POST /ai/data/deep` with multipart field `file`. They use the existing `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_BASE_MODEL` settings. The feature is available after signing in at `/ai/data`.

### Configuration

The frontend uses a `configContext` for app-wide settings. See [frontend/src/configContext.jsx](frontend/src/configContext.jsx).

### Events (Real-Time)

The [eventsContext](frontend/src/eventsContext.jsx) provides real-time event updates via WebSocket:

- **Initial load** — Fetches current events via `GET /events` on mount
- **WebSocket** — Connects to `ws://<host>/events/ws?token=<jwt>` for live updates
- **Snapshot** — Full event list pushed on connect (one event per device)
- **Incremental** — Individual event updates pushed as they arrive
- **Unread indicator** — Sidebar shows a red dot when new events arrive; cleared when the Events page is visited
- **Ping/keepalive** — Sends `ping` every 30 seconds to prevent connection timeout

### gRPC API (internal)

A `grpc.aio` server runs in the same API process/container as FastAPI on port `50051` (`GRPC_HOST`, `GRPC_PORT`). It starts and stops in the `main.py` lifespan, shares SQLAlchemy models/CRUD, JWT auth and the in-memory event state with REST/WebSocket, and adds no extra pod, proxy or image.

**Initial rollout (Auth + Device + Events):**

| Service | RPCs | Auth |
|---------|------|------|
| `fastapi_postgres.v1.AuthService` | `Login` | No |
| `fastapi_postgres.v1.DeviceService` | `ListDevices`, `GetDevice`, `CreateDevice`, `UpdateDevice`, `DeleteDevice` | Yes |
| `fastapi_postgres.v1.EventService` | `PublishEvent`, `WatchEvents` (server stream: snapshot then live events) | Yes |

- Protos live in [proto/fastapi_postgres/v1/](proto/fastapi_postgres/v1/); committed Python stubs live in [grpc_api/gen/](grpc_api/gen/). Regenerate them with `pip install grpcio-tools==1.71.0 && python scripts/generate_grpc.py`; `grpcio-tools` is not needed at runtime.
- Authenticated RPCs use request metadata `authorization: Bearer <jwt>`. `AuthInterceptor` validates the same JWT/user lookup as REST and rejects invalid tokens with `UNAUTHENTICATED`.
- `EventService` shares `EVENTS`/`ConnectionManager` with [routers/event.py](routers/event.py): events published through either REST or gRPC reach both WebSocket and gRPC watchers.
- Internal clients connect with plaintext HTTP/2 (h2c): `api.fastapi-postgres.svc.cluster.local:50051` in OpenShift or `127.0.0.1:50051` via Docker Compose / `kubectl port-forward`. Smoke-test a running instance with `python scripts/grpc_smoke.py --target 127.0.0.1:50051`.
- The React frontend stays on REST + WebSocket/SSE. Browser gRPC would need gRPC-Web/Connect and a proxy, which is intentionally not added.
- The existing OpenShift edge Route is HTTP-only, so gRPC is cluster-internal for now. External gRPC would need a separate TLS-passthrough/re-encrypt Route and TLS on the listener (optional follow-up).
- Later phases (AI summary/search, logs and data-analysis streaming) can reuse the same server; data-analysis uploads exceed gRPC's 4 MB default message limit and should use client-streaming chunks if added.
- Run a single API worker/replica for now: event state is in-memory per process. Scaling out requires shared pub/sub (regardless of transport).

### News (Traffic Messages)

![Traffic News](./Traffic_News.png)

The [News](frontend/src/pages/News.jsx) page displays real-time traffic messages from BR.de with an interactive map:

- **Data source** — Fetches traffic messages from `https://www.br.de/verkehrskarte/verkehrsdaten/verkehrsmeldungen.json`
- **Server-side cache** — 2-minute TTL cache, pre-warmed at startup for instant first load
- **Force refresh** — `GET /news?force=true` bypasses the cache and fetches live data
- **No-cache headers** — `Cache-Control: no-cache, no-store, must-revalidate` prevents browser caching
- **Category filtering** — Filter messages by category (Gefahren, Autobahnen, etc.)
- **Location markers** — Click a headline to open a Leaflet map modal showing the incident location
- **Marker positioning** — Uses `L.DivIcon` with inline SVG wrapped in a sized div (`line-height:0`) for pixel-accurate anchor alignment; no `.leaflet-div-icon` class to avoid border/background offset
- **Lazy map mount** — `MapContainer` only renders when the modal opens, avoiding unnecessary tile downloads on page load
- **Code-split** — News page and Leaflet (154 KB) are lazy-loaded via `React.lazy()`, excluded from the initial bundle

Backend endpoint: `GET /news` (no auth required).

### Logs (Live)

The [Logs](frontend/src/pages/Logs.jsx) page tails the current log file written by [api_io_log.py](api_io_log.py) and [app_logging.py](app_logging.py) (`logs/<YYYY-MM-DD>.log`) in real time. Each file mixes three line shapes:

| Line | Example | Source |
|------|---------|--------|
| API I/O | `<time> \| GET /users/ - 200 (12 ms) \| reqCT=... \| ...` | `ApiIOMiddleware` in `api_io_log.py` |
| Python logging | `<time> \| INFO routers.news: Traffic cache pre-warmed: 5 messages` | root logger + `uvicorn`/`uvicorn.error` |
| Console output | `<time> \| STDOUT: ...` / `<time> \| STDERR: ...` | `print()` and raw stderr (tracebacks) |

- **Initial snapshot** - `GET /logs/tail?file=current&lines=200` (also embedded in the stream's `init` event)
- **Live stream** - `GET /logs/stream?file=current&lines=200` returns Server-Sent Events (`init`, `lines`, `rotate`, `reset`, `ping`); the browser consumes it with `fetch()` + `ReadableStream` so the JWT stays in the `Authorization` header
- **File list** - `GET /logs/files` lists dated log files on disk (only names matching `YYYY-MM-DD.log` are readable)
- **Midnight rollover** - Following `current` automatically switches to the new day's file
- **Viewer controls** - Pause/Resume, Clear, auto-scroll toggle, text filter, and click a row to expand details (API rows show request/response bodies; log/output rows show the full line)
- **No self-logging** - `/logs/stream` is skipped by `ApiIOMiddleware` so the long-lived stream is not buffered or logged
- **Lazy-loaded** - Logs page is code-split via `React.lazy()`

All `/logs` endpoints require a valid JWT (`Authorization: Bearer <token>`).

### CI

[![GitLab CI status](./GitLab_Pipelines.png)](https://gitlab.com/linchen911/fastapi-postgres-ai/-/pipelines)
[![Bitbucket Pipelines](./Bitbucket_Pipelines.png)](https://bitbucket.org/linchen91/fastapi-postgres-ai/pipelines)

- **OpenShift Pipelines (Tekton)** — in-cluster CI on CRC: `./scripts/openshift-pipeline.sh all` runs checkout → pytest → Docker image build → rollout. See [CI with OpenShift Pipelines](#ci-with-openshift-pipelines).
- **Jenkins CI/CD** - standalone Jenkins controller in namespace `jenkins`: `./scripts/openshift-jenkins.sh all` applies the stack, triggers the `fastapi-ci` pipeline and verifies the Route. See [CI/CD with Jenkins](#cicd-with-jenkins).
- **Argo CD GitOps** — syncs the runtime manifests in `openshift/` to the `fastapi-postgres` namespace from `main`. See [GitOps with Argo CD](#gitops-with-argocd).
- **Portainer CE** — manages the CRC cluster through the Portainer Agent in namespace `portainer` (TLS-passthrough Route). See [Portainer (cluster agent)](#portainer-cluster-agent).
- **Grafana + Prometheus** — monitoring stack in namespace `grafana` (standalone manifests, Prometheus datasource pre-provisioned) scraping the API's `/metrics`, the `postgres_exporter`, `node_exporter`, `kube-state-metrics`, kubelet cAdvisor metrics, and Prometheus itself; three provisioned dashboards (OpenShift cluster, app, Prometheus). See [Grafana + Prometheus](#grafana--prometheus).

### Microsoft Azure Deployment

![Azure](./Azure.jpg)

## Project Structure

```
├── main.py                # App entry point, CORS, router registration, SPA static middleware
├── database.py            # Async DB engine & session factory (asyncpg)
├── llmbase.py             # Shared LLM (OpenRouter) and Tavily client singletons
├── api_io_log.py          # Request/response logging middleware
├── app_logging.py         # Backend output (logging, print, stderr, uvicorn) -> logs/YYYY-MM-DD.log
├── core/
│   ├── security.py        # JWT auth, password hashing, OAuth2 scheme, async current-user dependency
│   └── metrics.py         # Prometheus metrics middleware + GET /metrics (HTTP count/duration/in-flight, low-cardinality route labels)
├── models/
│   ├── user.py            # SQLAlchemy User model
│   ├── device.py          # SQLAlchemy Device model
│   ├── role.py            # SQLAlchemy Role model
│   └── roledevice.py      # Many-to-many relationship table (roles ↔ devices)
├── schemas/
│   ├── user.py            # Pydantic User schemas (Create, Update, Out, Login)
│   ├── device.py          # Pydantic Device schemas (Create, Update, Out)
│   └── role.py            # Pydantic Role schemas (CreateDto, UpdateDto, RoleDto, DeviceDto)
├── crud/
│   ├── user.py            # User CRUD operations (async)
│   ├── device.py          # Device CRUD operations (async)
│   └── role.py            # Role CRUD operations with device associations (async)
├── routers/
│   ├── auth.py            # Auth endpoints (login, hash password)
│   ├── user.py            # User API endpoints
│   ├── device.py          # Device API endpoints
│   ├── role.py            # Role API endpoints
│   ├── event.py           # Event API endpoints (REST + WebSocket)
│   ├── ai_summary.py      # AI summary endpoint (OpenRouter integration)
│   ├── ai_search.py       # LangGraph search assistant (Tavily + OpenRouter)
│   ├── traffic.py         # Traffic analysis endpoint (YOLOv8 vehicle detection)
│   ├── news.py            # Traffic news endpoint (BR.de traffic data + cache)
│   └── logs.py            # Log viewer endpoints (file list, tail, SSE live stream)
├── proto/
│   └── fastapi_postgres/v1/  # gRPC protos: AuthService, DeviceService, EventService
├── grpc_api/
│   ├── auth.py            # gRPC JWT interceptor (Bearer metadata) + user ContextVar
│   ├── services.py        # Auth/Device/Event servicers sharing CRUD and event hub
│   ├── server.py          # grpc.aio server lifecycle (port 50051, same process/container)
│   └── gen/               # Committed protoc/grpc_tools stubs
├── frontend/              # React + Vite frontend application
│   ├── src/
│   │   ├── pages/         # Login, Home, Users, Devices, DevicesMap, Roles, Events, Logs, News, AISearch pages
│   │   ├── components/    # Sidebar, AISummary components
│   │   ├── axios.js       # Centralized Axios instance with 401 interceptor
│   │   ├── logParser.js   # Parses API I/O, Python logging, and STDOUT/STDERR log lines
│   │   ├── configContext.jsx  # App configuration context
│   │   └── eventsContext.jsx  # Real-time events context (WebSocket + REST)
│   ├── tests/             # Playwright e2e tests (offline, API mocked) + azure-live.spec.js (live Azure)
│   ├── playwright.config.js  # Playwright config (auto-starts Vite via webServer; ignores azure-live)
│   ├── playwright.azure.config.js  # Playwright config for the live Azure suite (no webServer)
│   └── package.json
├── k8s/                   # Kubernetes deployment manifests
│   ├── namespace.yml      # Namespace: fastapi-postgres
│   ├── configmap.yml      # Non-sensitive config (POSTGRES_HOST/PORT/DB, LLM_BASE_URL)
│   ├── secret.yml         # Sensitive config (POSTGRES credentials, SECRET_KEY, API keys)
│   ├── postgres-deployment.yml  # PostgreSQL 16-alpine deployment (PVC storage, probes)
│   ├── postgres-service.yml     # ClusterIP service for PostgreSQL
│   ├── api-deployment.yml       # API deployment with env from ConfigMap/Secret, health probes
│   └── api-service.yml          # NodePort service for API (HTTP 8001 + gRPC 50051)
├── openshift/             # OpenShift manifests, Tekton/Jenkins CI, Argo CD GitOps
│   ├── kustomization.yaml # Runtime manifests only (Argo CD source; excludes secret/operators/tekton/jenkins/argocd/portainer/grafana/icinga/nagios)
│   ├── configmap.yml      # Non-sensitive config (POSTGRES_HOST=postgres, DB_ECHO=false, ...)
│   ├── secret.yml         # Placeholder Secret template (script creates app-secrets from .env)
│   ├── postgres-serviceaccount.yml  # ServiceAccount postgres (bound to anyuid SCC)
│   ├── postgres-deployment.yml  # PostgreSQL 16-alpine deployment + 1Gi PVC
│   ├── postgres-service.yml     # ClusterIP service for PostgreSQL
│   ├── postgres-exporter.yml    # postgres_exporter Deployment + Service (:9187) scraped by Prometheus job `postgres`
│   ├── api-imagestream.yml      # ImageStream api (internal registry, local lookup)
│   ├── api-buildconfig.yml      # Binary Docker build of the repo inside OpenShift
│   ├── api-deployment.yml       # API deployment (internal registry image, probes, ImageStream trigger)
│   ├── api-service.yml          # ClusterIP service for API (HTTP 8001 + gRPC 50051)
│   ├── api-route.yml            # Edge-TLS Route with HTTP -> HTTPS redirect
│   ├── operators/         # OperatorHub Subscriptions (OpenShift Pipelines, Argo CD)
│   ├── tekton/            # Tekton CI: RBAC, git-clone, python-test, image-build, deploy tasks, Pipeline, PipelineRun
│   ├── argocd/            # Argo CD namespace, minimal ArgoCD CR, GitOps Application
│   ├── portainer/         # Portainer Agent RBAC/Service/Deployment + TLS-passthrough Route
│   ├── grafana/           # Monitoring namespace: Grafana, Prometheus, node-exporter, kube-state-metrics + RBAC, provisioned datasource + dashboards/ (providers + JSON dashboards)
│   ├── icinga/            # Icinga monitoring namespace: Icinga 2, Icinga DB, Icinga Web 2, PostgreSQL, Redis and OpenShift self-monitoring checks/RBAC (standalone; excluded from Argo CD)
│   ├── nagios/            # Nagios Core namespace: Nagios 4.5.15 + Apache web UI and OpenShift self-monitoring checks/RBAC (standalone; excluded from Argo CD)
│   └── jenkins/           # Jenkins CI/CD namespace: Jenkins controller, Route, PVC, ConfigMap bootstrap, ServiceAccount + app-namespace RBAC (standalone; excluded from Argo CD)
├── helm/                  # Helm chart deployed by Terraform (mirrors k8s/)
│   ├── Chart.yaml         # Chart metadata (fastapi-postgres-ai)
│   ├── values.yaml        # Chart defaults (secrets empty; Terraform overrides)
│   └── templates/         # ConfigMap, Secret, PostgreSQL + PVC, API Deployments/Services
├── terraform/             # Terraform config (Kubernetes + Helm providers)
│   ├── versions.tf        # Terraform + provider version constraints
│   ├── providers.tf       # Kubernetes + Helm providers (kubeconfig via config_path)
│   ├── variables.tf       # All tunables (namespace, DB, secrets, images, ports)
│   ├── namespace.tf       # Namespace resource
│   ├── helm.tf            # helm_release deploying ../helm (values from variables)
│   ├── migration.tf       # ONE-TIME removed blocks (helm adoption) — delete after first apply
│   ├── outputs.tf         # namespace / release name / service names / node port
│   ├── terraform.tfvars.example  # Placeholder values (copy to terraform.tfvars)
│   └── tests/plan.tftest.hcl     # Offline plan assertions (terraform test)
├── ansible/               # Ansible deployment (Kubernetes via Terraform)
│   ├── ansible.cfg        # Inventory/roles defaults (run playbooks from ansible/)
│   ├── .ansible-lint      # Lint profile for CI
│   ├── inventory/
│   │   ├── hosts.yml      # Deploy targets (group: app) + local test group
│   │   └── group_vars/all.yml  # Non-secret tunables (app_root, app_repo, api_port)
│   ├── vars/vault.yml.example  # Secret placeholders (copy to vault.yml, gitignored)
│   ├── playbooks/deploy.yml    # Verify kubectl/terraform/cluster, terraform apply, rollout wait
│   ├── playbooks/test_config.yml  # Offline contract assertions (ansible test)
│   └── roles/
│       ├── k8s/           # kubectl + terraform + kubeconfig + image prereq checks
│       └── app/           # terraform init/apply (TF_VAR_* from vault), rollout status
├── scripts/
│   ├── test-terraform.sh  # fmt + validate + test entrypoint (local & CI)
│   ├── test-helm.sh       # helm lint + template entrypoint (local & CI)
│   ├── test-ansible.sh    # lint + syntax-check + offline assertions (local & CI)
│   ├── test-azure.sh      # live Azure deployment smoke test (local/manual & post-deploy CI step)
│   ├── deploy-azure.sh    # build + push + deploy + verify entrypoint (local & CI)
│   ├── test-openshift.sh  # live OpenShift Route smoke test
│   ├── openshift-deploy.sh  # OpenShift apply/build/rollout/verify entrypoint (manual path; waits for final Build phase + prunes builder pods)
│   ├── openshift-pipeline.sh  # Tekton CI driver: apply -> run -> wait -> verify
│   ├── openshift-jenkins.sh   # Jenkins CI driver: apply -> run -> wait -> verify
│   ├── jenkins-ci.sh          # In-pod Jenkins pipeline steps (login/test/build/deploy/verify)
│   ├── generate_grpc.py   # Regenerate committed gRPC stubs (needs grpcio-tools)
│   └── grpc_smoke.py      # gRPC smoke test (login, auth, ListDevices, WatchEvents snapshot)
├── tests/                 # pytest unit tests (offline)
│   ├── conftest.py        # sys.path bootstrap for test imports
│   ├── test_ai_summary.py # OpenRouter retry/backoff + error detail tests
│   ├── test_database_pool.py  # connection pool config tests
│   ├── test_grpc.py       # gRPC auth, Auth/Device/Event servicers and server lifecycle tests
│   └── test_metrics.py    # Prometheus middleware + /metrics endpoint tests
├── .gitlab-ci.yml         # GitLab CI/CD (tests on every push; Azure deploy on main)
├── bitbucket-pipelines.yml # Bitbucket Pipelines CI (tests on every push; Azure deploy on main)
├── logs/                  # Auto-created log directory (YYYY-MM-DD.log files)
├── static/                # Built frontend (auto-created by Docker or manual build)
├── yolov8n.pt             # YOLOv8 nano model (vehicle detection)
├── Dockerfile             # Multi-stage build (frontend + backend)
├── docker-compose.yml     # Docker Compose config (PostgreSQL + API)
├── requirements.txt       # Python dependencies
├── requirements-dev.txt   # Test dependencies (pytest)
├── .dockerignore          # Build exclusions: .env, tfvars/vault/manifests (no secrets in images)
├── .gitignore             # Git ignore rules
├── AZURE_RUNBOOK.md       # Azure runbook: URLs, resource inventory, CI/CD, costs, redeploy, teardown
├── OPENSHIFT_RUNBOOK.md   # OpenShift runbook: live URLs, Pipelines CI, Argo CD GitOps, Portainer, Grafana + Prometheus, Icinga, Nagios, deploy/redeploy, SCC/disk notes, verify, teardown
├── service.py             # Test service
└── test.py                # PostgreSQL + vector search test (LangChain + LlamaIndex with OpenRouter)
```

The data analysis backend lives in [routers/data_analysis.py](routers/data_analysis.py); its upload page is [frontend/src/pages/DataAnalysis.jsx](frontend/src/pages/DataAnalysis.jsx).

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `POSTGRES_USER` | postgres | PostgreSQL username |
| `POSTGRES_PASSWORD` | 123456 | PostgreSQL password |
| `POSTGRES_HOST` | localhost | PostgreSQL host |
| `POSTGRES_PORT` | 5432 | PostgreSQL port |
| `POSTGRES_DB` | dzservice | Database name |
| `DB_POOL_SIZE` | 10 | SQLAlchemy connection pool size per worker |
| `DB_MAX_OVERFLOW` | 20 | Extra connections allowed beyond `DB_POOL_SIZE` |
| `DB_POOL_TIMEOUT` | 30 | Seconds to wait for a pooled connection |
| `DB_POOL_RECYCLE` | 1800 | Seconds before a pooled connection is recycled |
| `DB_ECHO` | true | Log SQL statements (set `false` in production) |
| `SECRET_KEY` | - | JWT signing key (required) |
| `LLM_API_KEY` | - | OpenRouter API key for AI summaries |
| `LLM_BASE_MODEL` | - | OpenRouter model identifier, identifier for LangGraph |
| `TAVILY_API_KEY` | - | Tavily API key for web search (required for LangGraph) |
| `LLM_BASE_URL` | https://openrouter.ai/api/v1 | LLM API base URL for LangGraph |
| `GRPC_HOST` | 0.0.0.0 | gRPC listen address (same process as FastAPI) |
| `GRPC_PORT` | 50051 | gRPC listen port |

Data Analysis uses the same `LLM_API_KEY`, `LLM_BASE_URL`, and `LLM_BASE_MODEL` configuration as the other AI features. PostgreSQL connection variables are also used when loading a `.sql` file from the command line; SQL file uploads over HTTP are disabled.

## Run

### Backend

```bash
python main.py
```

Starts the FastAPI server on `http://0.0.0.0:8001` with auto-reload, plus the in-process gRPC server on `0.0.0.0:50051`.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Starts the Vite dev server on `http://127.0.0.1:5173` (bound to IPv4 explicitly — see [frontend/vite.config.js](frontend/vite.config.js)).

### Docker

Local development only — **Ansible no longer deploys this stack** (it wraps Terraform → Kubernetes; see [Ansible Deployment](#ansible-deployment)). Compose remains useful for running the API + Postgres on the host without a cluster:

Build and run with Docker Compose (includes PostgreSQL + API):

```bash
docker compose up --build
```

This starts:
- **db** — PostgreSQL 16 on port `5432`
- **api** — FastAPI app on port `8001` (serves built frontend from `static/`) and gRPC on port `50051`

To run in background:

```bash
docker compose up -d --build
```

To stop and remove volumes:

```bash
docker compose down -v
```

**Environment variables** can be set in a `.env` file or exported before running:

```bash
export LLM_API_KEY=your-key
export TAVILY_API_KEY=your-key
docker compose up --build
```

### Kubernetes

Deploy to a Kubernetes cluster using the manifests in `k8s/`. **If you already manage this cluster with Terraform, do not also `kubectl apply` these files** — pick one manager (Terraform is the supported path and deploys the same resources from the [helm/](helm/) chart — see [Terraform Deployment](#terraform-deployment); the raw YAML is an alternative for clusters without Terraform):

```bash
# Create namespace and apply all resources
kubectl apply -f k8s/namespace.yml
kubectl apply -f k8s/configmap.yml
kubectl apply -f k8s/secret.yml
kubectl apply -f k8s/postgres-deployment.yml
kubectl apply -f k8s/postgres-service.yml
kubectl apply -f k8s/api-deployment.yml
kubectl apply -f k8s/api-service.yml
```

Or apply everything at once:

```bash
kubectl apply -f k8s/
```

Or scale by replicas=number:

```bash
kubectl scale deployment --all --replicas=0 -n fastapi-postgres
```

**Resources created:**
- **Namespace** — `fastapi-postgres`
- **ConfigMap** (`app-config`) — non-sensitive settings (DB host/port/name, LLM base URL)
- **Secret** (`app-secrets`) — sensitive values (DB credentials, `SECRET_KEY`, API keys)
- **PostgreSQL** — `postgres:16-alpine` with a `PersistentVolumeClaim` (`postgres-data`, 1Gi) so data survives pod recreation, liveness/readiness probes via `pg_isready`
- **API** — `fastapi-postgres-ai:latest` (`imagePullPolicy: Never`, expects locally built image), liveness/readiness probes on `/docs`; container/Service additionally expose gRPC on port `50051`.

**API service** type is `NodePort` — access via `<node-ip>:<node-port>` (on minikube: `http://$(minikube ip):<node-port>/docs`, e.g. port `31168`). For `http://localhost:8001` without Compose, run `kubectl port-forward -n fastapi-postgres svc/api 8001:8001` — **only one process may own host port 8001** (Compose container vs port-forward). PostgreSQL uses `ClusterIP` (internal only).

> **Note:** The API image must be built and available to the cluster before deploying. Since `imagePullPolicy: Never`, load the image into your cluster's container runtime first (e.g. `minikube image load fastapi-postgres-ai:latest`).

Edit `k8s/secret.yml` before deploying — replace placeholder values with real credentials.

#### Database auto-init & login guarantee

On every startup the API, in the [main.py](main.py) lifespan:

1. Creates any missing tables via `Base.metadata.create_all()` (idempotent — never alters existing tables; matches [models/](models/))
2. Seeds an `admin` user if no such account exists (**password: `admin123`** — change `ADMIN_PWD_HASH` in `main.py` before real deployments)

Postgres stores its data on a PVC (`postgres-data`), so the database survives pod recreation. As a second layer, if the database is ever wiped or recreated empty, login is **self-healing**: restart the API and schema + admin user are re-created automatically — no manual `psql` steps.

> **Important:** env vars sourced from `secretKeyRef` are only read at pod creation. After changing `k8s/secret.yml`, restart the API so it picks up the new values:
> ```bash
> kubectl apply -f k8s/secret.yml
> kubectl rollout restart deploy/api -n fastapi-postgres
> ```
> Otherwise the API keeps the old `POSTGRES_PASSWORD` and login fails with `password authentication failed`.

### OpenShift Deployment

OpenShift has its own manifests plus in-cluster CI (OpenShift Pipelines/Tekton and Jenkins), GitOps (Argo CD), Grafana + Prometheus monitoring, and cluster management via Portainer Agent — see [OpenShift Deployment](#openshift-deployment) and [OPENSHIFT_RUNBOOK.md](OPENSHIFT_RUNBOOK.md).

### Terraform Deployment

[terraform/](terraform/) deploys the application as a single Helm release (`helm_release.app`, release name `fastapi-postgres-ai`) rendered from the in-repo chart [helm/](helm/) via the Helm provider. Only the namespace stays a plain Kubernetes resource ([terraform/namespace.tf](terraform/namespace.tf)). The chart produces the same objects as the raw YAML in `k8s/` (ConfigMap, Secret, API + Postgres Deployments/Services, Postgres PVC); the raw manifests remain an alternative for clusters you do not manage with Terraform.

```bash
cp terraform/terraform.tfvars.example terraform/terraform.tfvars
# edit terraform/terraform.tfvars — set real secrets (gitignored)

terraform -chdir=terraform init
terraform -chdir=terraform plan
terraform -chdir=terraform apply
```

**Prerequisites:** a reachable Kubernetes cluster and a valid kubeconfig (`config_path`, default `~/.kube/config`). Build/load the API image first (`minikube image load fastapi-postgres-ai:latest`) — `api_image_pull_policy` defaults to `Never`, matching `k8s/`. The `helm` CLI is **not** required to deploy (the provider embeds Helm); it is only needed for `./scripts/test-helm.sh`.

Key variables (see [terraform/variables.tf](terraform/variables.tf)): `namespace`, `postgres_*`, `secret_key`, `llm_api_key`, `llm_model`, `tavily_api_key`, `api_image`, `api_replicas`, `api_node_port`. They are passed to the chart as Helm values by [terraform/helm.tf](terraform/helm.tf). State is local (`terraform/terraform.tfstate`, gitignored).

**Migrating an existing (pre-Helm) cluster — one-time:** the first `apply` after this change does *not* destroy anything:

1. **Sync `terraform/terraform.tfvars` to the live Secret first** — Helm overwrites the Secret's data with the chart values, so a stale `postgres_password` would break API login after the pods restart (see the Secret warning below).
2. `terraform plan` must show **`1 to add, 0 to change, 0 to destroy`**, plus the warning *"Some objects will no longer be managed by Terraform ... will not delete them"* for the 7 old objects. If it shows any `destroy`, stop — do not apply.
3. `terraform apply` — `terraform/migration.tf` makes Terraform *forget* the old `kubernetes_*` objects (`removed` blocks with `destroy = false`) while `helm_release.app` adopts them in-cluster (`take_ownership = true`). Pod templates and selectors are identical to what is deployed, so **no pods restart** and the NodePort/PVC (data) are preserved.
4. Delete [terraform/migration.tf](terraform/migration.tf) — it is a one-time file.
5. Optionally set `take_ownership = false` in [terraform/helm.tf](terraform/helm.tf) once adoption succeeded.

**Secrets must match the live cluster.** Postgres only applies `POSTGRES_PASSWORD` when it first initializes a data directory — changing the Secret later does not update the existing DB, and a restarted API pod will then authenticate with the wrong password. If `terraform plan` shows a change to `helm_release.app.values` you did not intend, either sync `terraform.tfvars` to the live values or plan a deliberate password rotation (re-init the PVC / alter the role).

A Secret change alone does not restart pods (env vars from `secretKeyRef` are read at pod creation), so after applying new secret values restart the API explicitly:

```bash
kubectl rollout restart deploy/api -n fastapi-postgres
```

**State recovery:** if apply fails with `... already exists` while `terraform state list` is empty, objects are in the cluster but missing from state — re-import them rather than destroying:

```bash
terraform -chdir=terraform import kubernetes_namespace.app fastapi-postgres
terraform -chdir=terraform import helm_release.app fastapi-postgres/fastapi-postgres-ai
```

### Terraform Tests

```bash
./scripts/test-terraform.sh
```

Runs `terraform fmt -check`, `init -backend=false`, `validate`, and native `terraform test` plan assertions ([terraform/tests/plan.tftest.hcl](terraform/tests/plan.tftest.hcl)). Tests are fully offline — a dummy kubeconfig is generated automatically; **no cluster, credentials, or real secrets are required**.

**CI:** [.gitlab-ci.yml](.gitlab-ci.yml) and [bitbucket-pipelines.yml](bitbucket-pipelines.yml) run the same script in `hashicorp/terraform:1.9.5` on every push to this repository (GitLab project `linchen911/fastapi-postgres-ai`, Bitbucket workspace `linchen91`). Locally and in CI the entrypoint is identical: `./scripts/test-terraform.sh`.

### Helm Tests

```bash
./scripts/test-helm.sh
```

Runs `helm lint` and `helm template` (with dummy secrets) against [helm/](helm/) — **no cluster or real secrets required**. Needs the `helm` CLI installed (the Terraform deploy path does not).

**CI:** runs in `alpine/helm:3.16.4` on every push; locally the entrypoint is identical: `./scripts/test-helm.sh`.

Repository remotes:

| Remote | URL |
|--------|-----|
| `origin` | `https://github.com/linchen91/fastapi-postgres-ai.git` |
| `bitbucket` | `https://bitbucket.org/linchen91/fastapi-postgres-ai.git` (triggers Pipelines on push) |
| `gitlab` | `git@gitlab.com:linchen911/fastapi-postgres-ai.git` (triggers GitLab CI on push) |

### Ansible Deployment

[ansible/](ansible/) deploys the application to a Kubernetes cluster by wrapping `terraform apply` — the same [terraform/](terraform/) configuration used directly. It does **not** use Docker Compose.

**Prerequisites:** `kubectl` + a valid kubeconfig, `terraform`, a reachable cluster, and the API image loaded when `api_image_pull_policy` is `Never` (`minikube image load fastapi-postgres-ai:latest`). On the control machine: `pip install ansible-core`.

```bash
cp ansible/vars/vault.yml.example ansible/vars/vault.yml
# edit ansible/vars/vault.yml — set real secrets (gitignored)

cd ansible
ansible-playbook playbooks/deploy.yml
```

Run from inside `ansible/` so [ansible/ansible.cfg](ansible/ansible.cfg) resolves the inventory and roles path automatically.

**What it does:**

1. Loads `vars/vault.yml.example`, overridden by `vars/vault.yml` when present (same workflow as `terraform.tfvars`)
2. **k8s role** — verifies `kubectl`, `terraform`, kubeconfig, cluster connectivity, and (on minikube with pull policy `Never`) that `app_api_image` is loaded
3. **app role** — clones the repo to `app_root` if missing, runs `terraform init` + `terraform apply -auto-approve` with vault secrets passed as `TF_VAR_*`, then waits for `kubectl rollout status deployment/api`

**Terraform remains the sole owner of Kubernetes state** — Ansible only invokes it. Don't mix with ad-hoc `kubectl apply -f k8s/` against the same cluster; pick one manager (see [Terraform Deployment](#terraform-deployment)).

> **Vault vs `terraform.tfvars`:** the playbook exports vault values as `TF_VAR_*`, which **override** `terraform.tfvars` for that run. Keep `vars/vault.yml`, `terraform/terraform.tfvars`, and the live Secret aligned — especially `postgres_password` (Postgres ignores password changes on an existing data directory) — or apply will update the Secret and the API will fail login until the pods are restarted *and* the DB password still matches.

**Key variables** (defaults in [ansible/inventory/group_vars/all.yml](ansible/inventory/group_vars/all.yml) and role defaults, secrets in [ansible/vars/vault.yml.example](ansible/vars/vault.yml.example)):

| Variable | Default | Description |
|----------|---------|-------------|
| `app_name` | fastapi-postgres-ai | Application name |
| `app_root` | /opt/fastapi-postgres-ai | Deployment directory (local inventory overrides to `~/TS/fastapi-postgres-ai`) |
| `app_repo` | bitbucket URL | Git repository to clone |
| `app_version` | main | Git ref to deploy |
| `app_user` | deploy | System user (legacy group-var; unused by the K8s path) |
| `api_port` | 8001 | API port (optional HTTP health check, off by default; rollout status is the primary gate) |
| `app_k8s_namespace` | fastapi-postgres | Namespace passed to Terraform |
| `app_api_replicas` | 1 | API replicas passed to Terraform |
| `secret_key` | (placeholder) | JWT signing key — override in `vault.yml` → `TF_VAR_secret_key` |
| `postgres_user` / `postgres_password` / `postgres_db` | (placeholder) | PostgreSQL credentials → `TF_VAR_postgres_*` |
| `llm_api_key` / `llm_model` / `llm_url` | (placeholder) | OpenRouter LLM settings → `TF_VAR_llm_*` |
| `tavily_api_key` | (placeholder) | Tavily search API key → `TF_VAR_tavily_api_key` |

**Inventory:** the `app` group holds deploy targets (default host `app-server`, local connection); the `local` group is used only by the offline tests. All modules are `ansible.builtin` — **no Galaxy collections to install**.

### Ansible Tests

```bash
./scripts/test-ansible.sh
```

Runs `ansible-lint`, a syntax-check of [ansible/playbooks/deploy.yml](ansible/playbooks/deploy.yml), `ansible-inventory --list` validation, and the offline assertion playbook [ansible/playbooks/test_config.yml](ansible/playbooks/test_config.yml) (asserts the k8s/app role contract: `terraform apply` + `TF_VAR_*` + `kubectl rollout`, no docker compose — the analogue of the Terraform plan assertions). Tests are fully offline — **no hosts, SSH, cluster, credentials, or real secrets are required**.

**CI:** [.gitlab-ci.yml](.gitlab-ci.yml) and [bitbucket-pipelines.yml](bitbucket-pipelines.yml) run `./scripts/test-terraform.sh` (in `hashicorp/terraform:1.9.5`), `./scripts/test-helm.sh` (in `alpine/helm:3.16.4`), `./scripts/test-ansible.sh` (in `python:3.12-slim` after `pip install ansible-core ansible-lint`), and the Playwright e2e suite (in `mcr.microsoft.com/playwright:v1.63.0-noble`) on every push. Locally and in CI the entrypoints are identical. Pushes to `main` continue with the Azure deploy steps described under [Azure Deployment](#azure-deployment).

## OpenShift Deployment

The app is deployed to **OpenShift Local (CRC)** (OpenShift 5.0.3, single node `crc`) using the manifests in [openshift/](openshift/). It is a separate path from the Kubernetes/Terraform/Ansible tooling above — no local Docker, Helm or Terraform is needed: **OpenShift Pipelines (Tekton)** or **Jenkins** builds and rolls out the API image on-cluster, **Argo CD** syncs the runtime manifests from Git, and the app is published through an edge-TLS Route.

| | |
|---|---|
| App | https://api-fastapi-postgres.apps-crc.testing |
| Swagger | https://api-fastapi-postgres.apps-crc.testing/docs |
| Argo CD | https://argocd-server-argocd.apps-crc.testing |
| Grafana | https://grafana-grafana.apps-crc.testing |
| Prometheus | https://prometheus-grafana.apps-crc.testing |
| Icinga Web 2 | https://icingaweb2-icinga.apps-crc.testing |
| Nagios Core | https://nagios-nagios.apps-crc.testing |
| Jenkins CI | https://jenkins-jenkins.apps-crc.testing |
| Portainer CE | https://localhost:9443 — environment **Agent** `portainer-agent-portainer.apps-crc.testing:443` (TLS skip verify) |
| OpenShift console | https://console-openshift-console.apps-crc.testing |
| Login | `admin` / `admin123` (seeded on startup — change `ADMIN_PWD_HASH` in [main.py](main.py)) |
| Grafana login | `admin` / `admin123` (placeholder in Secret `grafana-admin` in namespace `grafana`) |
| Icinga login | `icingaadmin` / `admin123` (placeholder in Secret `icinga-secrets` in namespace `icinga`) |
| Nagios login | `nagiosadmin` / `admin123` (placeholder in Secret `nagios-secrets` in namespace `nagios`) |
| Jenkins login | `admin` / `admin123` (placeholder in Secret `jenkins-secrets` in namespace `jenkins`) |
| Argo CD login | `admin` / password from Secret `argocd-cluster` in namespace `argocd` |
| Project | `fastapi-postgres` |
| Image | `image-registry.openshift-image-registry.svc:5000/fastapi-postgres/api:latest` (ImageStream `api`, built by BuildConfig `api`) |
| Runbook | [OPENSHIFT_RUNBOOK.md](OPENSHIFT_RUNBOOK.md) |

### Architecture

- **Project** `fastapi-postgres` — created by the deploy script; grant the `developer` user access with `oc adm policy add-role-to-user admin developer -n fastapi-postgres`.
- **ConfigMap** `app-config` — `POSTGRES_HOST=postgres`, `POSTGRES_PORT=5432`, `POSTGRES_DB=dzservice`, `DB_ECHO=false`, `LLM_BASE_URL`.
- **Secret** `app-secrets` — `POSTGRES_USER`, `POSTGRES_PASSWORD`, `SECRET_KEY`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_BASE_MODEL`, `TAVILY_API_KEY`. Built from `.env`/environment by the deploy script; `openshift/secret.yml` is only a placeholder template and is not applied or committed as a real Secret.
- **PostgreSQL** — `postgres:16-alpine` Deployment (`Recreate`) under ServiceAccount `postgres` (bound to the `anyuid` SCC), PVC `postgres-data` (1Gi), ClusterIP Service `postgres:5432`, `pg_isready` probes.
- **API** — Deployment `api` (`Recreate`, 1 replica) using the internal-registry image, ClusterIP Service `api` exposing HTTP `8001` and gRPC `50051`, env from the ConfigMap/Secret, probes on `/docs`, and an ImageStream trigger annotation so new builds roll out. `GET /metrics` ([core/metrics.py](core/metrics.py)) exposes Prometheus metrics for the app: `fastapi_http_requests_total{method,route,status}`, `fastapi_http_request_duration_seconds{method,route}` histogram, and `fastapi_http_requests_in_progress`, using route templates (not raw paths) to bound label cardinality; its pure-ASGI middleware skips `/metrics` itself.
- **Metrics exporter** — `postgres-exporter` Deployment + ClusterIP Service (`:9187`) from [openshift/postgres-exporter.yml](openshift/postgres-exporter.yml) (`prometheuscommunity/postgres_exporter:v0.21.1`, connected to `postgres:5432/dzservice` with credentials from `app-secrets`), included in [openshift/kustomization.yaml](openshift/kustomization.yaml) (Argo CD) and [scripts/openshift-deploy.sh](scripts/openshift-deploy.sh).
- **Build** — Binary Docker-strategy BuildConfig `api` (`oc start-build api --from-dir=. --follow`) builds the multi-stage [Dockerfile](Dockerfile) inside OpenShift and pushes `api:latest` to the internal registry. `--follow` can return while the Build phase is still `Running`, so the deploy script and pipeline task wait for a final phase and fail with the Build description if it is not `Complete`; both also prune completed/failed builder pods before and after every build to keep CRC disk usage in check.
- **Route** `api` — edge TLS with HTTP → HTTPS redirect for REST/SPA only; gRPC is served on the internal Service port `50051` (the edge Route cannot carry end-to-end HTTP/2 gRPC). The [Dockerfile](Dockerfile) makes `/app` group-writable (`chgrp -R 0 /app && chmod -R g=u /app`) for OpenShift's arbitrary UID (so `logs/` is writable), and uvicorn runs with `--proxy-headers --forwarded-allow-ips=*` so redirects keep `https://`.
- **CI (OpenShift Pipelines)** — operator Subscription `openshift-pipelines-operator-rh` (channel `pipelines-1.25`, namespace `openshift-operators`), TektonConfig profile `lite`; the Tekton Pipeline `fastapi-ci` runs git checkout → pytest → binary Docker build → Deployment rollout and `/docs` + gRPC smoke checks.
- **CI/CD (Jenkins)** — standalone Jenkins controller in namespace `jenkins` from [openshift/jenkins/](openshift/jenkins/) (excluded from `openshift/kustomization.yaml`), built-in node only, `oc` CLI + plugins on a 3Gi PVC, Route `jenkins-jenkins.apps-crc.testing` (`admin` / `admin123` from Secret `jenkins-secrets`); pipeline job `fastapi-ci` polls `main` every 5 minutes and runs the [Jenkinsfile](Jenkinsfile) / [scripts/jenkins-ci.sh](scripts/jenkins-ci.sh): login with the ServiceAccount token → pytest in the running API pod → binary Docker build → rollout + gRPC smoke → live Route verification.
- **GitOps (Argo CD)** — community `argocd-operator` Subscription (channel `alpha`), a minimal `ArgoCD` instance in namespace `argocd`, and Application `fastapi-postgres` syncing `openshift/kustomization.yaml` into `fastapi-postgres` with auto-sync, prune and self-heal.
- **Portainer CE** — Docker Desktop Portainer CE connects to CRC via the Portainer Agent in namespace `portainer` (`portainer/agent.yaml`: `cluster-admin` ServiceAccount, Deployment, headless + NodePort Services) exposed through the **TLS-passthrough** Route `portainer-agent-portainer.apps-crc.testing` (`portainer/route.yaml`). The agent Deployment intentionally has no readiness/liveness probes because it resolves its headless Service during startup (a NotReady pod would leave that Service's DNS record empty). The Portainer manifests are not in `openshift/kustomization.yaml`, so Argo CD does not manage them.
- **Grafana + Prometheus** — standalone monitoring in namespace `grafana` from [openshift/grafana/](openshift/grafana/): Grafana OSS `12.4.3` (UID `472`, `anyuid` SCC, PVC `grafana-data`, edge-TLS Route `grafana-grafana.apps-crc.testing`) and Prometheus `v3.17.0` (UID `65534`, `anyuid` SCC, PVC `prometheus-data`, Route `prometheus-grafana.apps-crc.testing`, ConfigMap `prometheus-config`). OpenShift cluster metrics come from [node-exporter.yaml](openshift/grafana/node-exporter.yaml) (DaemonSet, hostPath `/proc`, `/sys`, `/`, `privileged` SCC for the host filesystem collector, `/var` and `/boot` only), [kube-state-metrics.yaml](openshift/grafana/kube-state-metrics.yaml) (Deployment + read-only ClusterRole for nodes/pods/namespaces/deployments/daemonsets/statefulsets/jobs/cronjobs/PVCs/services), and kubelet cAdvisor discovery with the RBAC in [prometheus-rbac.yaml](openshift/grafana/prometheus-rbac.yaml) (only per-container CPU and working-set memory are kept to limit series). Prometheus scrapes `prometheus`, `fastapi` (`api.fastapi-postgres.svc.cluster.local:8001/metrics`), `postgres` (`postgres-exporter.fastapi-postgres.svc.cluster.local:9187/metrics`), `node-exporter` (`node-exporter.grafana.svc.cluster.local:9100/metrics`), `kube-state-metrics` (`kube-state-metrics.grafana.svc.cluster.local:8080/metrics`) and `kubelet-cadvisor` (`https://<node>:10250/metrics/cadvisor` via node service discovery). Grafana's `Prometheus` datasource is provisioned from ConfigMap `grafana-datasources` (`http://prometheus:9090`); dashboards **OpenShift Cluster** (`uid: openshift-cluster`, folder `OpenShift`), **FastAPI + PostgreSQL** (`uid: fastapi-postgres`, folder `Applications`) and **Prometheus Overview** (`uid: prometheus-overview`, folder `Prometheus`) are provisioned from ConfigMap `grafana-dashboards` generated by `openshift/grafana/kustomization.yaml` (providers `provider-openshift.yaml`, `provider-apps.yaml`, `provider.yaml`). Deploy/update with `oc apply -k openshift/grafana/`. These manifests are excluded from `openshift/kustomization.yaml` (Argo CD manages only `fastapi-postgres`).
- **Icinga** — standalone Icinga stack in namespace `icinga` from [openshift/icinga/](openshift/icinga/): Icinga 2 `2.16.7` (Service `icinga2:5665`; init container `seed-data` populates a fresh `icinga2-data` PVC from the image's `/data`, the image entrypoint runs `icinga2 node setup --master`, and the wrapper enables the API listener and IcingaDB feature, creates the `icingaweb` ApiUser, and installs container-safe `hosts.conf`/`services.conf` plus OpenShift monitoring config from ConfigMap `icinga-openshift-monitoring`), Icinga DB `1.6.0` (Redis → PostgreSQL sync, auto-imports its schema into database `icingadb`), Icinga Web 2 `2.14.1` (edge-TLS Route `icingaweb2-icinga.apps-crc.testing`, PVC `icingaweb2-data`, `icingadb` module, env-based DB/admin/Redis/API config, tcpSocket probes), PostgreSQL `16-alpine` (init script creates databases `icingadb` and `icingaweb`, their roles and the `citext` extension; PVC `icinga-postgres-data`) and Redis `7.4.12-alpine` (`emptyDir`). It monitors two hosts and 16 services, all OK: local host `icinga2` with 7 container-safe checks (`disk`, `icinga`, `load`, `ping4`, `ping6`, `procs`, `users`) and host `openshift` with 9 self-monitoring checks (API `healthz`/`readyz`/`livez`, API certificate expiry, Console/OAuth routes via the CRC ingress VIP `192.168.127.2`, ClusterOperators, Nodes, ClusterVersion) backed by read-only ClusterRole/ClusterRoleBinding `icinga-openshift-monitor` (`nodes`, `clusteroperators`, `clusterversions` get/list) and `check_openshift.pl` (Perl `JSON::PP` + `curl`). All pods share ServiceAccount `icinga` bound to `anyuid`, request only `8Mi` memory each (`10m`/`20m` CPU) and are not managed by Argo CD (excluded from `openshift/kustomization.yaml`).
- **Nagios Core** — standalone Nagios Core 4.5.15 stack in namespace `nagios` from [openshift/nagios/](openshift/nagios/): Deployment `nagios` (`docker.io/manios/nagios:4.5.15`, Apache/PHP CGIs + Nagios + monitoring plugins), Service `nagios:80` (target port `http` 8080) and edge-TLS Route `nagios-nagios.apps-crc.testing` (`nagiosadmin` / `admin123` from Secret `nagios-secrets`). The wrapper rewrites Apache to listen on 8080, replaces the image's VM-oriented object configs with ConfigMap `nagios-openshift-monitoring` (`openshift.cfg` + `check_openshift.pl`), starts via the image entrypoint, and uses ServiceAccount `nagios` bound to `anyuid` (root entrypoint/Apache); state is ephemeral (no PVC) to keep CRC disk usage low. It monitors 2 hosts with 16 services, all OK: `openshift` (9 services: API `healthz`/`readyz`/`livez` and certificate expiry via `check_http`, Console/OAuth `/healthz` via CRC ingress VIP `192.168.127.2`, ClusterOperators/Nodes/ClusterVersion via read-only ClusterRole/ClusterRoleBinding `nagios-openshift-monitor` + `check_openshift.pl`) and `fastapi-postgres` (7 services: FastAPI `/docs`/`/openapi.json`/`/metrics`/`/news` over Service `api:8001`, Route `/docs` via ingress VIP, PostgreSQL `check_tcp` on `postgres:5432`, and `postgres-exporter` `pg_up 1` for DB connectivity). Excluded from Argo CD (`openshift/kustomization.yaml`).

### CI with OpenShift Pipelines

The Tekton definitions live in [openshift/tekton/](openshift/tekton/):

| File | Purpose |
|---|---|
| `00-rbac.yaml` | ServiceAccount `tekton-ci` + namespace `admin` RoleBinding |
| `10-git-clone-task.yaml` | Shallow clone of the repo into the shared workspace |
| `20-python-test-task.yaml` | Runs `pytest tests -q` from `api:latest`; installs test dependencies into `/tmp/pytest-deps` |
| `30-image-build-task.yaml` | Binary Docker build via `BuildConfig/api` (`oc start-build api --from-dir=... --follow`) → ImageStream `api:latest`; waits for the Build to reach a final phase and prunes completed/failed builder pods (`<build>-build`) before and after each build to reclaim CRC disk |
| `40-deploy-task.yaml` | `oc rollout restart` + `rollout status`, then checks `GET /docs` and runs `scripts/grpc_smoke.py` inside the API pod |
| `50-pipeline.yaml` | Pipeline `fastapi-ci`: git checkout → Python tests → image build → deploy |
| `60-pipelinerun.yaml` | Sample PipelineRun (512Mi workspace PVC, SA `tekton-ci`) |

Install the operator once as cluster-admin (`crc-admin` context) and wait for its CSV to succeed:

```bash
OC=~/.crc/bin/oc/oc
$OC --context crc-admin apply -f openshift/operators/openshift-pipelines.yaml
$OC --context crc-admin get csv -n openshift-operators | grep pipelines
```

On CRC keep only the core Pipelines components to fit the single node's memory/disk (`TektonConfig` patch used in the runbook: `profile: lite`, coscheduling disabled, Shipwright/SharedResource/Pipelines as Code disabled).

Run the pipeline and live smoke test:

```bash
./scripts/openshift-pipeline.sh all
```

Individual stages: `./scripts/openshift-pipeline.sh apply|run|wait|status|verify`. The Python test Task overrides `POSTGRES_PORT=5432` because Kubernetes injects a `POSTGRES_PORT=tcp://...` Service link variable into pods in this namespace. All pipeline step requests are deliberately tiny so the single CRC node can schedule them.

### CI/CD with Jenkins

A standalone Jenkins controller runs in namespace `jenkins` from [openshift/jenkins/](openshift/jenkins/) (excluded from `openshift/kustomization.yaml`, no OperatorHub install). It mirrors the Tekton flow with a `Jenkinsfile` pipeline job `fastapi-ci` (SCM poll every 5 minutes): checkout -> pytest in the running API pod -> binary Docker image build -> rollout + in-pod gRPC smoke test -> live Route smoke test. Plugins (`workflow-aggregator`, `git`) and the `oc` CLI are installed into the `jenkins-home` PVC by an init container on first boot; the controller runs on the built-in node with no extra agent pods and no `anyuid` SCC. The ServiceAccount `jenkins` gets namespace `admin` in `fastapi-postgres` via `openshift/jenkins/rbac.yaml`.

```bash
./scripts/openshift-jenkins.sh apply   # apply manifests + wait for rollout
./scripts/openshift-jenkins.sh run     # trigger job fastapi-ci over REST API
./scripts/openshift-jenkins.sh wait    # wait for the newest build
./scripts/openshift-jenkins.sh all     # apply -> run -> wait -> verify
```

| | |
|---|---|
| **Jenkins UI** | https://jenkins-jenkins.apps-crc.testing (`admin` / `admin123`, Secret `jenkins-secrets` in namespace `jenkins`) |
| **Job** | https://jenkins-jenkins.apps-crc.testing/job/fastapi-ci/ |
| **Pipeline** | [Jenkinsfile](Jenkinsfile) -> [scripts/jenkins-ci.sh](scripts/jenkins-ci.sh) |

Full details (files, credential changes, teardown) are in [OPENSHIFT_RUNBOOK.md](OPENSHIFT_RUNBOOK.md#cicd-with-jenkins).

### GitOps with Argo CD

Operator/instance/GitOps manifests live in [openshift/operators/argocd-operator.yaml](openshift/operators/argocd-operator.yaml) and [openshift/argocd/](openshift/argocd/). Install once as cluster-admin:

```bash
OC=~/.crc/bin/oc/oc
$OC --context crc-admin apply -f openshift/operators/argocd-operator.yaml
$OC --context crc-admin apply -f openshift/argocd/namespace.yaml -f openshift/argocd/argocd.yaml
$OC --context crc-admin get csv -n openshift-operators | grep argocd
$OC --context crc-admin get pods,route -n argocd
```

Argo CD is deliberately sized for CRC: single replicas, non-HA, no Dex/SSO, no ApplicationSet/Notifications, small requests, and an insecure HTTP server behind an edge TLS Route. Get the admin password with:

```bash
$OC --context crc-admin get secret argocd-cluster -n argocd -o jsonpath='{.data.admin\.password}' | base64 -d
```

[kustomization.yaml](openshift/kustomization.yaml) is the Argo CD source: it renders the ten runtime manifests (including `postgres-exporter.yml`) and intentionally excludes `secret.yml`, `operators/`, `tekton/`, `argocd/`, `portainer/`, `grafana/`, `icinga/`, `nagios/`, and `jenkins/`. [application.yaml](openshift/argocd/application.yaml) syncs that kustomization from `main` into `fastapi-postgres` with auto-sync, pruning and self-heal, ignoring the Deployment's ImageStream-triggered image digest and the `kubectl.kubernetes.io/restartedAt` annotation so Argo CD does not fight the CI build/rollout. Apply the Application after the manifests are pushed to `main`:

```bash
$OC --context crc-admin apply -f openshift/argocd/application.yaml
$OC --context crc-admin get applications -n argocd
```

The Argo CD operator creates a namespaced instance by default. Label the destination
namespace once so the operator grants the Argo CD controller and server RBAC there and
includes it in the managed-namespace cluster secret:

```bash
$OC --context crc-admin label namespace fastapi-postgres argocd.argoproj.io/managed-by=argocd --overwrite
```

`application.yaml` ignores the Deployment's ImageStream-triggered image digest,
template annotations (rollout `restartedAt`) and server-defaulted BuildConfig fields;
otherwise those runtime changes would make the Application loop on self-heal.

`app-secrets` is still created by `./scripts/openshift-deploy.sh apply` (never from Git).

After both operators are installed, disable all three OperatorHub catalog sources to free disk/memory on CRC. `OperatorHub.spec.sources` must explicitly list `community-operators`, `certified-operators` and `redhat-operators` with `disabled: true` — omitting a source leaves it enabled by default. OLM resolves Subscriptions per namespace, so disabling the sources breaks resolution of new Subscriptions and reports `ResolutionFailed` for the existing Pipelines Subscription (its `redhat-operators` source is gone). Before installing or upgrading an operator, re-enable `community-operators` (and `redhat-operators` for Pipelines), wait for both CatalogSources to report `READY`, then disable all three again, delete the catalog pods, and let image GC reclaim their index layers.

### Portainer (cluster agent)

Portainer CE running in Docker Desktop (https://localhost:9443) cannot import a kubeconfig, so it manages this cluster through the Portainer Agent in [openshift/portainer/](openshift/portainer/):

```bash
OC=~/.crc/bin/oc/oc
$OC apply -f openshift/portainer/agent.yaml -f openshift/portainer/route.yaml
$OC get pods,svc,route -n portainer
```

`agent.yaml` creates namespace `portainer`, ServiceAccount `portainer-sa-clusteradmin` bound to `cluster-admin`, the agent Deployment (`portainer/agent:2.45.6`, no readiness/liveness probes), a headless Service (`AGENT_CLUSTER_ADDR`) and a NodePort Service. `route.yaml` exposes the agent on `portainer-agent-portainer.apps-crc.testing` as a **passthrough** Route: the agent serves HTTPS on port 9001 with its own certificate, so an edge Route (plain HTTP backend) would not work. The Portainer container resolves the Route host to the host gateway and connects with TLS verification off:

```bash
docker run -d --name portainer --restart=always \
  -p 8000:8000 -p 9443:9443 \
  --add-host portainer-agent-portainer.apps-crc.testing:host-gateway \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v "D:\Docker\Portainer:/data" \
  portainer/portainer-ce:lts
```

In Portainer add an environment of type **Agent** with URL `portainer-agent-portainer.apps-crc.testing:443` and TLS verification disabled on both sides. The agent uses `portainer-sa-clusteradmin` with `cluster-admin` rights (full cluster access; change Portainer's admin password from the initial setup one). These manifests are not part of [openshift/kustomization.yaml](openshift/kustomization.yaml), so Argo CD does not manage them. Teardown: `$OC delete -f openshift/portainer/agent.yaml -f openshift/portainer/route.yaml`, then remove the environment in Portainer.

### Grafana + Prometheus

CRC disables the built-in OpenShift monitoring stack (`openshift-monitoring` has no Prometheus pods), so [openshift/grafana/](openshift/grafana/) deploys Grafana OSS and a small standalone Prometheus into namespace `grafana` (no OperatorHub install):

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

| | |
|---|---|
| Grafana UI | https://grafana-grafana.apps-crc.testing — `admin` / `admin123` (placeholder Secret `grafana-admin`) |
| Prometheus UI | https://prometheus-grafana.apps-crc.testing |
| Datasource | `Prometheus` (`uid: prometheus`, default) → `http://prometheus:9090` |
| Dashboard (OpenShift) | **OpenShift Cluster** (`uid: openshift-cluster`, folder `OpenShift`) — [dashboards/openshift-cluster.json](openshift/grafana/dashboards/openshift-cluster.json) provisioned via [dashboards/provider-openshift.yaml](openshift/grafana/dashboards/provider-openshift.yaml) |
| Dashboard (app) | **FastAPI + PostgreSQL** (`uid: fastapi-postgres`, folder `Applications`) — [dashboards/fastapi-postgres.json](openshift/grafana/dashboards/fastapi-postgres.json) provisioned via [dashboards/provider-apps.yaml](openshift/grafana/dashboards/provider-apps.yaml) |
| Dashboard (Prometheus) | **Prometheus Overview** (`uid: prometheus-overview`, folder `Prometheus`) — [dashboards/prometheus-overview.json](openshift/grafana/dashboards/prometheus-overview.json) provisioned via [dashboards/provider.yaml](openshift/grafana/dashboards/provider.yaml) |
| Cluster exporters | DaemonSet `node-exporter` (host CPU/memory/disk/network/filesystem metrics; runs `privileged` to read host `/proc/1/mounts` and limits filesystem mounts to `/var` and `/boot`), Deployment `kube-state-metrics` (Kubernetes object state), kubelet cAdvisor scraping via node service discovery |
| Storage | PVCs `grafana-data` and `prometheus-data` (1Gi each, `Recreate`; Prometheus retention 7d / 512MB) |

ConfigMap `grafana-dashboards` (generated by `openshift/grafana/kustomization.yaml` from `dashboards/`) supplies all three provisioners and all three JSON dashboards. **OpenShift Cluster** covers node readiness, CPU/memory/disk usage and allocation, load average, filesystem/disk/network I/O, pods by phase/namespace, container CPU/memory by namespace and top pods, restarts, pod/deployment/daemonset/PVC health, node conditions and scrape targets. **Prometheus Overview** covers target health, scrape duration/samples, TSDB head series/storage/churn/compactions, HTTP request rate + p95, query-engine duration, and process memory/CPU/goroutines/FDs, with a `job` template variable. **FastAPI + PostgreSQL** covers API target/exporter health, request rate by route and status, p50/p95/p99 latency, error responses, in-flight requests, scrape health, process memory/CPU/FDs, PostgreSQL connections/usage/locks, transactions and row operations, cache hit ratio, disk reads, temp bytes, deadlocks/conflicts, and exporter scrape health, with a `datname` variable (default `dzservice`).

The API serves `/metrics` ([core/metrics.py](core/metrics.py)); Prometheus scrapes `prometheus` (localhost:9090), `fastapi` (`api.fastapi-postgres.svc.cluster.local:8001/metrics`), `postgres` (`postgres-exporter.fastapi-postgres.svc.cluster.local:9187/metrics`), `node-exporter` (`node-exporter.grafana.svc.cluster.local:9100/metrics`), `kube-state-metrics` (`kube-state-metrics.grafana.svc.cluster.local:8080/metrics`) and `kubelet-cadvisor` (`https://<node>:10250/metrics/cadvisor`) from `prometheus-config`; after editing the ConfigMap, restart `deployment/prometheus`. `grafana.yaml` also carries the `grafana-datasources` ConfigMap. Grafana/Prometheus run as fixed UIDs (`472` / `65534`) and need `anyuid`; `node-exporter` needs `privileged` for its host filesystem collector; do not add a `seccompProfile` (this cluster's SCCs reject it). Keep the small `50m`/`64Mi` (Grafana/Prometheus) and `10m`/`8Mi` (node-exporter/kube-state-metrics) requests so they fit CRC's ~99% allocated memory requests. Images are pinned small (`grafana/grafana-oss:12.4.3` ~275MB, `prom/prometheus:v3.17.0` ~115MB, `prom/node-exporter:v1.8.2`, `kube-state-metrics:v2.14.0`) to avoid CRC disk-pressure eviction. The `openshift/grafana/` manifests are not part of [openshift/kustomization.yaml](openshift/kustomization.yaml), so Argo CD does not manage them; `openshift/postgres-exporter.yml` *is* managed by Argo CD. Teardown: `$OC delete project grafana`. Full details (scrape targets, password change, troubleshooting) are in [OPENSHIFT_RUNBOOK.md](OPENSHIFT_RUNBOOK.md).

### Icinga (Icinga 2 + Icinga DB + Icinga Web 2)

[openshift/icinga/](openshift/icinga/) deploys a complete Icinga monitoring stack into namespace `icinga` (no OperatorHub install). These manifests are not part of [openshift/kustomization.yaml](openshift/kustomization.yaml), so Argo CD does not manage them:

```bash
OC=~/.crc/bin/oc/oc
$OC apply -k openshift/icinga/
$OC adm policy add-scc-to-user anyuid -z icinga -n icinga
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
| Icinga Web 2 UI | https://icingaweb2-icinga.apps-crc.testing — `icingaadmin` / `admin123` (placeholder Secret `icinga-secrets`) |
| Components | Icinga 2 master (`icinga/icinga2:2.16.7`, API `icinga2:5665`), Icinga DB (`icinga/icingadb:1.6.0`), Icinga Web 2 (`icinga/icingaweb2:2.14.1`, `icingadb` module), PostgreSQL `16-alpine`, Redis `7.4.12-alpine` |
| Monitored hosts | `icinga2` (7 local checks: `disk`, `icinga`, `load`, `ping4`, `ping6`, `procs`, `users`) and `openshift` (9 checks: API health/certificate, Console/OAuth routes, ClusterOperators, Nodes, ClusterVersion) |
| Storage | PVCs `icinga2-data`, `icinga-postgres-data`, `icingaweb2-data` (1Gi each, `Recreate`); Redis uses `emptyDir` |
| Pages | Dashboard, Overview → Hosts (`/icingadb/hosts`) / Services (`/icingadb/services`), Problems, Tactical Overview, System → Health (`/health`) |
| Credentials | Placeholder Secret `icinga-secrets` in namespace `icinga` (`POSTGRES_PASSWORD`, `ICINGADB_DB_PASSWORD`, `ICINGAWEB_DB_PASSWORD`, `ICINGAWEB_API_PASSWORD`, `ICINGAWEB_ADMIN_PASSWORD`) |

The PostgreSQL init ConfigMap creates roles/databases `icingadb` and `icingaweb` plus `citext`; Icinga DB auto-imports its schema into `icingadb` and syncs from Redis, while Icinga Web 2 generates its `.ini` config from env vars, imports its schema into `icingaweb` and creates `icingaadmin`. Icinga 2's init container copies the image's baked `/data` config tree onto an empty PVC; the Deployment keeps the image entrypoint (`args:`, not `command:`) so `icinga2 node setup --master` runs once, then the wrapper writes `features-enabled/icingadb.conf`, `features-enabled/api.conf` (API listener on 5665), `conf.d/icingaweb-api-user.conf`, overwrites `conf.d/hosts.conf`/`conf.d/services.conf` with the container-safe versions from ConfigMap `icinga-openshift-monitoring`, and installs `conf.d/openshift-monitoring.conf` before starting the daemon. All pods use ServiceAccount `icinga` (bound to `anyuid` because images use fixed UIDs `5665`/`1001`/`33` or start as root as `postgres`/`redis`) and do not set a `seccompProfile`; bind the SCC right after applying and recreate any pods created before the binding, otherwise they run under `restricted-v2` with arbitrary UIDs and fail. Each component requests only `8Mi` memory (`20m` CPU for PostgreSQL/Icinga 2/Icinga Web 2, `10m` for Redis/Icinga DB and the init container) so the stack schedules on CRC's nearly full node; images are pinned small. Icinga Web 2 probes are `tcpSocket` on port `8080` because guest `/` redirects to the login page. Redis uses `emptyDir`, so if its pod is recreated (for example evicted under CRC `DiskPressure`), restart the Icinga 2 pod after Redis is up so it re-dumps config/state to the fresh Redis and Icinga DB resumes syncing. The image's default VM checks (HTTP port 80, SSH port 22, Swap, disk partition `/`) fail in the container, so the wrapper replaces `hosts.conf`/`services.conf` with container-safe versions: host `icinga2` keeps 7 local checks (`disk`, `icinga`, `load`, `ping4`, `ping6`, `procs`, `users`) — all OK.

OpenShift self-monitoring comes from `openshift-monitoring.yaml` plus `openshift-rbac.yaml`: ClusterRole/ClusterRoleBinding `icinga-openshift-monitor` grant the `icinga` ServiceAccount read-only `get`/`list` on `nodes`, `clusteroperators` and `clusterversions`; the ConfigMap provides the container-safe default configs (`hosts.conf`, `services.conf`), host `openshift`, 9 services (API `healthz`/`readyz`/`livez`, API certificate expiry, Console/OAuth `/healthz`, Cluster Operators, Nodes and ClusterVersion) and `check_openshift.pl` (Perl `JSON::PP` + `curl`, using the pod's service-account token and CA). The API and cluster checks call `kubernetes.default.svc:443` in-cluster with the mounted CA; Console and OAuth checks use the CRC route hostnames `console-openshift-console.apps-crc.testing` / `oauth-openshift.apps-crc.testing` but connect directly to CRC's apps ingress VIP `192.168.127.2` via `check_curl -I` (with `-H` for the Host header/SNI), avoiding occasional upstream CoreDNS timeouts for `*.apps-crc.testing`; update both the hostnames and `vars.openshift_route_ip` for another cluster. The wrapper copies `hosts.conf`, `services.conf` and `openshift.conf` from `/opt/icinga-openshift/` into `/data/etc/icinga2/conf.d/` on every pod start; restart `deployment/icinga2` after editing the ConfigMap.

Verify: `$OC get pods -n icinga` (all `1/1`), `$OC logs deployment/icinga2 -n icinga` (API listener on 5665 + Redis connected), `$OC logs deployment/icingadb -n icinga` (`Finished config sync`), `$OC exec -n icinga deploy/icinga2 -c icinga2 -- /usr/bin/perl /opt/icinga-openshift/check_openshift.pl --check nodes` (and `cluster-operators`, `cluster-version`), and log in to Icinga Web 2 (`/health` shows Icinga DB + Redis OK; `/icingadb/hosts` shows `icinga2` with 7 local checks OK and `openshift` with 9 services OK). Teardown: `$OC delete project icinga` and `$OC delete clusterrole/icinga-openshift-monitor clusterrolebinding/icinga-openshift-monitor` (the RBAC objects are cluster-scoped and survive namespace deletion). Full details (SCC ordering, image entrypoint/init container behavior, OpenShift checks/RBAC, credential changes, API check) are in [OPENSHIFT_RUNBOOK.md](OPENSHIFT_RUNBOOK.md).

### Nagios Core

[openshift/nagios/](openshift/nagios/) deploys a lightweight Nagios Core 4.5.15 instance into namespace `nagios` (no OperatorHub install). These manifests are not part of [openshift/kustomization.yaml](openshift/kustomization.yaml), so Argo CD does not manage them:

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
| Nagios UI | https://nagios-nagios.apps-crc.testing/nagios/ — `nagiosadmin` / `admin123` (HTTP Basic auth; guest requests get `401`) |
| Components | `docker.io/manios/nagios:4.5.15` (Nagios Core 4.5.15 + plugins 2.5, Apache/PHP CGIs, runit) |
| Monitored hosts | `openshift` (9 services: API healthz/readyz/livez, API certificate, Console, OAuth, Cluster Operators, Nodes, Cluster Version) and `fastapi-postgres` (7 services: FastAPI docs/OpenAPI/metrics/news, Route docs, PostgreSQL TCP, postgres_exporter `pg_up`); 5 service groups (`openshift-api`, `openshift-web`, `openshift-cluster`, `fastapi`, `postgresql`) |
| Storage | None — state/config under `/opt/nagios` are container-local and recreated at pod start (no PVC) |
| Credentials | Placeholder Secret `nagios-secrets` in namespace `nagios` (`NAGIOSADMIN_PASSWORD`) |

The manios image starts `runsvdir` as root (Apache, Nagios and rsyslog), so the ServiceAccount `nagios` is bound to `anyuid`; do not add a `seccompProfile`. The wrapper (`command:`) rewrites Apache `Listen 80` to `8080`, strips the image's default `cfg_file` lines from `/opt/nagios/etc/nagios.cfg`, adds `cfg_file=/opt/nagios-openshift/openshift.cfg`, and executes the image's `/usr/local/bin/start_nagios`. Because no PVC is mounted, `htpasswd.users` is recreated from `NAGIOSADMIN_PASS` on every pod start; state is ephemeral and no persistence is needed. Probes are `tcpSocket` on port `8080` because Apache Basic auth returns `401` for unauthenticated `/nagios/`.

`openshift-monitoring.yaml` provides ConfigMap `nagios-openshift-monitoring`: `openshift.cfg` (24x7 timeperiod, no-op notification commands, `nagiosadmin` contact/`admins` group required by Nagios pre-flight, hosts `openshift` (9 services) and `fastapi-postgres` (7 services), 5 service groups — `openshift-api` (API healthz/readyz/livez + certificate), `openshift-web` (Console + OAuth), `openshift-cluster` (Cluster Operators, Nodes, Cluster Version), `fastapi` (all 5 FastAPI services), `postgresql` (TCP + exporter) — and `check_openshift.pl`). Notifications are disabled on the hosts/services; alerts are viewed in the UI. `check_http` (monitoring-plugins 2.5) has no `--ca-cert` option: API checks use `-S --sni --verify-host` against `kubernetes.default.svc:443`; the certificate check uses `-C 30,7`; Console/OAuth use `-I 192.168.127.2 -H <route-host> -S --sni --verify-host` to bypass intermittent CoreDNS timeouts for `*.apps-crc.testing`. `check_openshift_cluster` runs `check_openshift.pl` (Perl `JSON::PP` + `curl`) with the pod's service-account token/CA. The `fastapi-postgres` host reuses the existing app namespace without extra RBAC: it checks the FastAPI `/docs`, `/openapi.json`, `/metrics` and `/news` endpoints over Service `api.fastapi-postgres.svc.cluster.local:8001`, the edge Route `/docs` through CRC's ingress VIP `192.168.127.2` (router/TLS + Host/SNI), PostgreSQL port `5432` via `check_tcp`, and DB connectivity via `postgres-exporter` `/metrics` matching `pg_up 1` (so no DB credentials are stored in Nagios). The app host uses `/docs` as its host check. `openshift-rbac.yaml` grants read-only `get`/`list` on `nodes`, `clusteroperators` and `clusterversions` via ClusterRole/ClusterRoleBinding `nagios-openshift-monitor`. Restart `deployment/nagios` after editing the ConfigMap (the wrapper reads it at pod start). Update the Console/OAuth/API hostnames and `192.168.127.2` for another cluster's apps domain/ingress VIP.

Verify: `$OC get pods -n nagios` (`1/1`), `$OC exec -n nagios deploy/nagios -- /opt/nagios/bin/nagios -v /opt/nagios/etc/nagios.cfg` (`0` warnings/errors), `$OC exec -n nagios deploy/nagios -- /usr/bin/perl /opt/nagios-openshift/check_openshift.pl --check nodes` (also `cluster-operators`, `cluster-version`), and the authenticated status CGI (`curl -k -u nagiosadmin:admin123 'https://nagios-nagios.apps-crc.testing/nagios/cgi-bin/status.cgi?host=all'`) shows both hosts UP and all 16 services OK; `status.cgi?servicegroup=all&style=summary` lists the 5 service groups with all members OK. Teardown: `$OC delete project nagios` and `$OC delete clusterrole/nagios-openshift-monitor clusterrolebinding/nagios-openshift-monitor`. Full details are in [OPENSHIFT_RUNBOOK.md](OPENSHIFT_RUNBOOK.md).

### Deploy

Prerequisites:

- A logged-in `oc` session (`oc login`; CRC ships `oc` at `~/.crc/bin/oc/oc`, not on `PATH`). Console logins: `kubeadmin` (cluster admin — read the password with `crc console --credentials`, never commit it) or `developer` / `developer` (needs project access).
- Real values in repo `.env` or exported environment variables (`POSTGRES_USER`, `POSTGRES_PASSWORD`, `SECRET_KEY`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_BASE_MODEL`, `TAVILY_API_KEY`); `.env` is gitignored and `.dockerignored`.
- Cluster-admin rights once for the `anyuid` SCC binding required by `postgres:16-alpine`:
  ```bash
  oc adm policy add-scc-to-user anyuid -z postgres -n fastapi-postgres
  ```
  The script attempts this itself and warns if unauthorized; without it the postgres pod cannot start.

Preferred CI path (after installing Pipelines and applying the Tekton resources):

```bash
./scripts/openshift-pipeline.sh all      # apply Tekton -> run -> wait -> verify
```

Or bootstrap the project, Secret and runtime manifests manually with the original script:

```bash
./scripts/openshift-deploy.sh all      # apply -> build -> rollout -> verify
```

Or step by step:

```bash
./scripts/openshift-deploy.sh apply    # project, anyuid SCC, Secret, manifests
./scripts/openshift-deploy.sh build    # oc start-build api --from-dir=. --follow
./scripts/openshift-deploy.sh rollout  # wait for postgres, restart/wait for api, print Route URL
./scripts/openshift-deploy.sh verify   # scripts/test-openshift.sh
./scripts/openshift-deploy.sh status   # pods/services/routes/builds/pvc
```

`OPENSHIFT_SKIP_VERIFY=1` skips the smoke test at the end of `all`; `OPENSHIFT_SKIP_SCC=1` skips the SCC binding.

### Redeploy / verify

The preferred code-change path is in-cluster CI — Tekton (`./scripts/openshift-pipeline.sh all`) or Jenkins (`./scripts/openshift-jenkins.sh all`) — which rebuilds `api:latest`, restarts the Deployment and waits for `/docs` and the in-pod gRPC smoke test. Argo CD keeps the runtime manifests in sync with `main` (manual sync is usually unnecessary).

Manual path:

```bash
./scripts/openshift-deploy.sh build
./scripts/openshift-deploy.sh rollout
./scripts/openshift-deploy.sh verify
```

Or run `./scripts/test-openshift.sh` directly — it resolves the Route host via `oc` or honours `OPENSHIFT_BASE_URL` and runs 22 HTTP assertions (SPA, runtime config, Swagger/ReDoc/OpenAPI, `/news` variants, https redirect, `/events` 401, admin login, authenticated `/users/`). CRC's Route certificate is self-signed, so the script uses `curl -k` by default (`OPENSHIFT_INSECURE=0` verifies TLS). After changing the Secret, re-run `./scripts/openshift-deploy.sh apply` and restart the API (`oc rollout restart deployment/api -n fastapi-postgres`) — `secretKeyRef` env vars are only read at pod creation.

gRPC is internal to the cluster; verify it inside the API pod or through a port-forward:

```bash
OC=~/.crc/bin/oc/oc
$OC exec deployment/api -n fastapi-postgres -- python scripts/grpc_smoke.py --target 127.0.0.1:50051
$OC port-forward -n fastapi-postgres svc/api 50051:50051   # then run locally:
python scripts/grpc_smoke.py --target 127.0.0.1:50051
```

### OpenShift notes / pitfalls

- **Arbitrary UIDs** — restricted-v2 runs containers as a random UID in group 0; `/app` and `/app/logs` must stay group-writable in the image.
- **`anyuid` for Postgres** — `postgres:16-alpine` starts as root and drops to `postgres` via `gosu`; the default SCC rejects it.
- **CRC disk pressure** — the binary build pulls base images and installs dependencies inside the VM. If a build is evicted with `Failed (BuildPodEvicted)`, free space in the CRC VM and rebuild: prune unused images (`crictl rmi --prune`), delete rotated `/var/log/kube-apiserver/audit-*.log` files, and temporarily stop the console CLI download archive. On a 31 GiB CRC disk the `openshift-console/downloads` deployment fills a ~3.2 GiB emptyDir as soon as it starts and can trigger `DiskPressure` evictions of Redis, Icinga DB/Web 2 and `csi-hostpathplugin`. The stable workaround on this disk keeps the Console UI (`deployment/console`, `1/1`) working while disabling the CLI downloads server: scale `deployment/console-operator` in `openshift-console-operator` and `deployment/downloads` in `openshift-console` to 0 and mark the `console-operator` Deployment unmanaged in `ClusterVersion.spec.overrides` (preserving existing overrides) so CVO does not restore it. `https://downloads-openshift-console.apps-crc.testing` returns 503 while downloads is disabled. Do not restore `console-operator` unless CRC disk headroom has been increased — it recreates `downloads`, which refills the emptyDir. Do not switch Console's `managementState` to `Unmanaged` instead (that makes `crc start` fail with `console`/`image-registry` unavailable). The build's `--exclude` skips `.git`, `node_modules`, `logs`, test artifacts and deployment folders to keep the upload small. Completed builder pods keep multi-GB writable layers (npm/pip caches, build context) until deleted and can trigger `DiskPressure` on the next build: the deploy script and `image-build` Task prune builder pods before and after every build. Builder pods are labeled only `openshift.io/build.name=<build>` (not `buildconfig`), so pruning resolves builds from `buildconfig=api` and deletes `<build>-build` pods. `oc start-build --follow` can return while the Build phase is still `Running`, so both wait for the final Build phase and fail with the build description if it is not `Complete`. Wait ~5 minutes (`eviction-pressure-transition-period`) for kubelet to clear the `DiskPressure` taint after freeing space, and if PVC mounts fail with `driver name kubevirt.io.hostpath-provisioner not found`, delete the evicted `csi-hostpathplugin` pod in `hostpath-provisioner` so the DaemonSet recreates it. Keep Console's `managementState` `Managed` (only the CVO `console-operator` Deployment override is used); if the **Pipelines** menu is missing, add `pipelines-console-plugin` to `Console.spec.plugins` and the `console-config` ConfigMap `plugins`, `pluginsOrder`, `i18nNamespaces`, then restart `deployment/console`.
- **CRC memory pressure** — the single-node cluster has ~10 GB RAM; keep all three OperatorHub catalog sources disabled after installation (re-enable `community-operators` and `redhat-operators` only while OLM resolves an operator install/upgrade, wait for `READY`, then disable all three again and let image GC reclaim their index layers), keep Tekton in `lite` profile, and keep pipeline/Argo CD requests small so TaskRun and Argo CD pods can be scheduled. Grafana/Prometheus request only `50m` CPU / `64Mi` memory (limits `500m` / `512Mi`); node-exporter/kube-state-metrics request `10m` / `8Mi` (limits `100m` / `128Mi` and `100m` / `256Mi`) for the same reason — with larger requests Prometheus stays `Pending: Insufficient memory` on CRC. The Icinga components request only `8Mi` memory each (`20m` CPU for Icinga 2/PostgreSQL/Icinga Web 2, `10m` for Icinga DB/Redis and the `seed-data` init container). The Nagios pod requests `20m` CPU / `16Mi` memory (limit `256Mi`) and uses no PVC.
- **Grafana/Prometheus SCC and image size** — Grafana and Prometheus run as fixed UIDs (`472` / `65534`) and need `anyuid`; adding a pod `seccompProfile` makes the ReplicaSet fail with `seccomp may not be set` under this cluster's `anyuid` SCC. `node-exporter` needs `privileged` (SELinux `spc_t`) to read host `/proc/1/mounts` for the filesystem collector; its filesystem collector is limited to `/var` and `/boot` to keep Prometheus series bounded (kubelet cAdvisor is also filtered to per-container CPU/memory). Avoid Grafana 13 (~1.1GB image) on CRC's 31 GiB disk; `grafana/grafana-oss:12.4.3` is ~275MB and `prom/prometheus:v3.17.0` ~115MB.
- **Icinga stack SCC, init container and entrypoint** — all five Icinga pods use ServiceAccount `icinga`, bound to `anyuid` because images use fixed UIDs (`5665` Icinga 2, `1001` Icinga DB, `33` Icinga Web 2) or start as root (`postgres:16-alpine`, Redis). Bind the SCC right after applying the namespace; pods admitted before the binding run under `restricted-v2` with arbitrary UIDs and fail (`chmod ... Operation not permitted`), so delete/recreate them. Do not add a `seccompProfile`. The Icinga 2 image bakes its default `/data` config; init container `seed-data` copies `/data` onto an empty PVC (a Kubernetes PVC hides the image's `/data`; Docker's named-volume copy-up does not apply), and `args:` must be used (not `command:`) so the image entrypoint runs `icinga2 node setup --master` first before the wrapper enables the API listener on `5665`, the IcingaDB feature, the `icingaweb` ApiUser and the container-safe `hosts.conf`/`services.conf`/`openshift-monitoring.conf` configs. The wrapper overwrites the image's example `hosts.conf`/`services.conf` on every start because the default HTTP (port 80), SSH (port 22), Swap and disk-partition (`/`) checks cannot work in the container; restart `deployment/icinga2` after editing ConfigMap `icinga-openshift-monitoring`. Icinga Web 2 probes use `tcpSocket` because unauthenticated `/` redirects to the login page. Console/OAuth checks connect directly to CRC's apps ingress VIP `192.168.127.2` via `check_curl -I` (with `-H` for Host/SNI) to avoid intermittent `getaddrinfo returned -5` failures from CoreDNS upstream timeouts to `192.168.127.1:53` for `*.apps-crc.testing`. Images are pinned small (`icinga2:2.16.7`, `icingadb:1.6.0`, `icingaweb2:2.14.1`, `postgres:16-alpine`, `redis:7.4.12-alpine`); free CRC disk first per the disk-pressure notes if `DiskPressure` is active before the first image pull.
- **Nagios Core SCC, wrapper and config** — the `manios/nagios:4.5.15` image runs Apache/Nagios/rsyslog as root via `runsvdir`, so ServiceAccount `nagios` must be bound to `anyuid` right after applying (delete/recreate pods admitted earlier). The wrapper rewrites Apache to listen on `8080`, replaces the image's VM-oriented `cfg_file` entries with the single ConfigMap-provided `openshift.cfg`, and executes the image entrypoint; the image's example checks (ping, swap, SSH, HTTP, root partition) are never loaded. Nagios pre-flight fails with `There are no contacts defined!` if the config omits a contact, so `openshift.cfg` includes a no-op `nagiosadmin` contact/`admins` group (host/service notifications stay disabled). The image's monitoring-plugins 2.5 `check_http` does not accept `--ca-cert`; API health checks use `-S --sni --verify-host`, and Console/OAuth checks use `-I 192.168.127.2` with `-H <route-host>` for the same CoreDNS-timeout workaround as Icinga. No PVC is used (state under `/opt/nagios` is ephemeral); restart `deployment/nagios` after editing ConfigMap `nagios-openshift-monitoring`. The `fastapi-postgres` host needs no new RBAC: it reaches the app Services over the cluster network and verifies PostgreSQL through `postgres_exporter` (`pg_up 1`), keeping DB credentials out of Nagios; if the exporter is unavailable the `PostgreSQL exporter` service alerts even if plain TCP still connects. The image's rsyslog may log `/dev/stdout` `Symbolic link loop`; Nagios, the CGIs and the Route are unaffected.
- **Self-signed Route certificate** — use `curl -k`, trust CRC's router CA, or replace the Route certificate for real TLS verification.
- **gRPC is internal-only** — the edge TLS Route serves HTTP and does not route HTTP/2 gRPC; use Service `api:50051` in-cluster (`api.fastapi-postgres.svc.cluster.local:50051`), `oc exec`, or `oc port-forward`. External gRPC would need a separate passthrough/re-encrypt Route plus TLS in the app. Keep one API worker/replica while events are in-memory per process.
- **First build before first rollout** — the `api` pod stays in `ImagePullBackOff` until `api:latest` exists in the internal registry; this is expected.
- **Teardown** — `oc delete project fastapi-postgres` removes the namespace, Route, PVC and resources; stop the VM with `crc stop`. The explicit SCC cleanup command is in the runbook.

Full operational details — logs, configuration, Pipelines/Argo CD/Portainer/Grafana/Prometheus/Icinga/Nagios setup, SCC/disk/memory troubleshooting, secret rotation and teardown — are in [OPENSHIFT_RUNBOOK.md](OPENSHIFT_RUNBOOK.md).

## Azure Deployment

The production deployment runs on **Azure Container Apps** + **Azure Database for PostgreSQL** and is
provisioned with the `az` CLI — it is a *separate path* from the Kubernetes tooling above
(`terraform/`, `helm/`, `k8s/`, `ansible/` target minikube; [openshift/](openshift/) targets OpenShift).
Operational details live in [AZURE_RUNBOOK.md](AZURE_RUNBOOK.md).

Deploys happen in two ways: manually with `./scripts/deploy-azure.sh`, or from CI — **GitLab CI**
([.gitlab-ci.yml](.gitlab-ci.yml)) or **Bitbucket Pipelines**
([bitbucket-pipelines.yml](bitbucket-pipelines.yml)), both testing on every push and deploying on `main` —
see [Deploy via GitLab CI](#deploy-via-gitlab-ci) and
[Deploy via Bitbucket Pipelines](#deploy-via-bitbucket-pipelines).

| | |
|---|---|
| App | https://ca-fastapi-ai.jollywave-3dee1d3c.germanywestcentral.azurecontainerapps.io |
| Swagger | `/docs` |
| Login | `admin` / `admin123` (seeded on startup — change `ADMIN_PWD_HASH` in [main.py](main.py)) |

| Resource | Name | Region |
|---|---|---|
| Resource group | `rg-fastapi-postgres-ai` | germanywestcentral |
| Container Registry | `acrfastapiai001` | germanywestcentral |
| Container Apps env | `cae-fastapi-ai` | germanywestcentral |
| Container App | `ca-fastapi-ai` (0.5 vCPU / 1 Gi, 0–3 replicas) | germanywestcentral |
| PostgreSQL flexible | `pg-fastapi-ai` (B1ms, 32 GB, PG 16, db `dzservice`) | **switzerlandnorth** |

**Why the database is in Switzerland North:** this subscription is a Free Trial, which is blocked
(`restricted: Enabled`) from provisioning Azure Database for PostgreSQL in Germany West Central,
West Europe and most other nearby regions. Switzerland North is the closest unrestricted one.
Probe a region with the `.../Microsoft.DBforPostgreSQL/locations/<region>/capabilities` endpoint —
see [AZURE_RUNBOOK.md](AZURE_RUNBOOK.md#why-postgresql-is-in-switzerland-north).

### First deploy

```bash
az login --use-device-code                      # approve the code in your browser
AZ_SUBSCRIPTION_ID=$(az account show --query id -o tsv)
az account set --subscription "$AZ_SUBSCRIPTION_ID"
PG_PASSWORD='<generate-a-strong-password>'      # Azure rejects short/simple passwords

az group create -n rg-fastapi-postgres-ai --location germanywestcentral
for p in Microsoft.App Microsoft.ContainerRegistry Microsoft.DBforPostgreSQL; do
  az provider register -n "$p" --wait
done

az acr create -g rg-fastapi-postgres-ai -n acrfastapiai001 --sku Basic --admin-enabled true

az acr login --name acrfastapiai001
docker build -t acrfastapiai001.azurecr.io/fastapi-postgres-ai:latest .
docker push acrfastapiai001.azurecr.io/fastapi-postgres-ai:latest

az postgres flexible-server create -g rg-fastapi-postgres-ai -n pg-fastapi-ai \
  --location switzerlandnorth --admin-user postgres --admin-password "$PG_PASSWORD" \
  --sku-name Standard_B1ms --tier Burstable --storage-size 32 --version 16 --public-access 0.0.0.0
az postgres flexible-server db create -g rg-fastapi-postgres-ai \
  --server-name pg-fastapi-ai --name dzservice

az containerapp env create -g rg-fastapi-postgres-ai -n cae-fastapi-ai --location germanywestcentral

# Container Apps cannot pull from ACR without credentials (or a managed identity
# holding AcrPull) — the create call fails at image pull without one of these.
ACR_USER=$(az acr credential show --name acrfastapiai001 --query username -o tsv)
ACR_PASS=$(az acr credential show --name acrfastapiai001 --query 'passwords[0].value' -o tsv)

az containerapp create -g rg-fastapi-postgres-ai -n ca-fastapi-ai --environment cae-fastapi-ai \
  --image acrfastapiai001.azurecr.io/fastapi-postgres-ai:latest \
  --target-port 8001 --ingress external --cpu 0.5 --memory 1.0Gi \
  --min-replicas 0 --max-replicas 3 \
  --registry-server acrfastapiai001.azurecr.io \
  --registry-username "$ACR_USER" --registry-password "$ACR_PASS" \
  --env-vars POSTGRES_USER=postgres POSTGRES_PASSWORD="$PG_PASSWORD" \
    POSTGRES_HOST=pg-fastapi-ai.postgres.database.azure.com POSTGRES_PORT=5432 POSTGRES_DB=dzservice \
    SECRET_KEY=REPLACE_WITH_YOUR_JWT_SECRET_KEY LLM_API_KEY=REPLACE_WITH_YOUR_LLM_API_KEY LLM_BASE_URL=https://openrouter.ai/api/v1 \
    LLM_BASE_MODEL=openrouter/free TAVILY_API_KEY=REPLACE_WITH_YOUR_TAVILY_API_KEY DB_ECHO=false
```

### Configuration

The container gets **nothing from `.env`** — it is in `.dockerignore`, so every setting is injected
through `--env-vars` at deploy time. `POSTGRES_HOST` points at the flexible server's FQDN
(`pg-fastapi-ai.postgres.database.azure.com`), not the in-cluster `postgres` service name used by
Kubernetes and Compose.

`.dockerignore` also excludes `terraform/`, `helm/`, `k8s/` and `ansible/`: none of it is needed at
runtime, and `COPY . .` would otherwise bake their credentials into every image pushed to ACR. Real values
live in `terraform/terraform.tfvars`, `ansible/vars/vault.yml` and `k8s/secret.yml` — `secret_key`,
`postgres_password`, the OpenRouter and Tavily keys. Images built before that exclusion (`adb5ce6*`,
`swaggerfix`) do contain them; `69f2e12` and later do not (verified: none of those paths exists in the
image). Delete the old tags and rotate the values — see
[AZURE_RUNBOOK.md](AZURE_RUNBOOK.md#secrets-never-reach-the-image).

### Redeploy

```bash
az acr login --name acrfastapiai001
docker build -t acrfastapiai001.azurecr.io/fastapi-postgres-ai:$(git rev-parse --short HEAD) .
docker push acrfastapiai001.azurecr.io/fastapi-postgres-ai:$(git rev-parse --short HEAD)
az containerapp update -g rg-fastapi-postgres-ai -n ca-fastapi-ai \
  --image acrfastapiai001.azurecr.io/fastapi-postgres-ai:$(git rev-parse --short HEAD)
```

The same three commands (plus the live smoke test) are wrapped by
[scripts/deploy-azure.sh](scripts/deploy-azure.sh) — the entrypoint used both locally and in CI:

```bash
./scripts/deploy-azure.sh          # build -> push -> update -> verify
./scripts/deploy-azure.sh build    # just docker build + push
DRY_RUN=1 ./scripts/deploy-azure.sh all   # print the commands without running them
```

The app scales to **zero** replicas when idle, so the first request after a pause cold-starts
(tens of seconds).

### Deploy via Bitbucket Pipelines

[bitbucket-pipelines.yml](bitbucket-pipelines.yml) runs the four test steps on **every push**, and on
**`main`** continues with three deploy steps — each one calling
[scripts/deploy-azure.sh](scripts/deploy-azure.sh), so CI and local runs execute identical commands:

| Step | Image | Script action |
|---|---|---|
| Build & push image to ACR | `docker:27.5-cli` (Docker service, 3072 MB) | `./scripts/deploy-azure.sh build` |
| Deploy image to Container Apps | `mcr.microsoft.com/azure-cli:2.79.0` | `./scripts/deploy-azure.sh update` |
| Verify live deployment | `alpine:3.22` | `./scripts/deploy-azure.sh verify` |

A redeploy without a code change can be started manually: **Pipelines → Run pipeline → `deploy-azure`**
(custom pipeline: the same three steps, no tests).

Setup is one-time — add these as **repository variables** (Bitbucket → Repository settings → Variables),
marking the two secret ones as *secured*:

| Variable | Secured | Value |
|---|---|---|
| `ACR_LOGIN_SERVER` | no | `acrfastapiai001.azurecr.io` |
| `ACR_USERNAME` | no | ACR admin user (`az acr credential show`) |
| `ACR_PASSWORD` | **yes** | ACR admin password (`az acr credential show`) |
| `AZ_RESOURCE_GROUP` | no | `rg-fastapi-postgres-ai` |
| `CA_NAME` | no | `ca-fastapi-ai` |
| `AZURE_TENANT_ID` | no | `174cc61a-d946-4fe4-a087-64d9809e04ba` |
| `AZURE_CLIENT_ID` | no | service principal `sp-fastapi-postgres-ai-ci` (application ID) |
| `AZURE_CLIENT_SECRET` | **yes** | service principal password — printed once at creation, stored in `bitbucket-ci.env` |
| `AZURE_SUBSCRIPTION_ID` | no | `e3fba42e-66f5-48e3-8950-dd72016da2bf` |

The pipeline authenticates to Azure as a **service principal** scoped to the resource group (the `update`
step needs ARM access to point `ca-fastapi-ai` at the new image; ACR push uses the admin credentials above).
It already exists as `sp-fastapi-postgres-ai-ci`, with a copy of all three values in
`~/.config/fastapi-postgres-ai/bitbucket-ci.env` (`chmod 600`, outside the repo). To recreate it — the
secret is only printed once:

```bash
az ad sp create-for-rbac --name sp-fastapi-postgres-ai-ci \
  --role contributor \
  --scopes /subscriptions/e3fba42e-66f5-48e3-8950-dd72016da2bf/resourceGroups/rg-fastapi-postgres-ai \
  --years 2
```

Output maps `appId` → `AZURE_CLIENT_ID`, `password` → `AZURE_CLIENT_SECRET`, `tenant` → `AZURE_TENANT_ID`;
paste them into Bitbucket immediately. Locally nothing changes: your `az` login and
`~/.config/fastapi-postgres-ai/azure.env` are still what the script uses — the service principal is only
picked up when all three `AZURE_*` variables are set (i.e. in CI).

Notes: the build step exports `DOCKER_BUILDKIT=0` because Bitbucket's docker service blocks the
`--privileged` builder container that buildx (docker ≥ 23's default `docker build`) wants to start —
`authorization denied by plugin pipelines`, workaround per
[BCLOUD-22066](https://jira.atlassian.com/browse/BCLOUD-22066); the Dockerfile uses no BuildKit-only
syntax. Docker builds count as **2× build minutes** on Bitbucket's free tier, and the smoke test at the
end of a deploy fails the pipeline if the app does not answer — that is deliberate for a deploy, which is
why it stays out of the `default` (test-only) pipeline. Full detail in
[AZURE_RUNBOOK.md](AZURE_RUNBOOK.md#cicd).

### Deploy via GitLab CI

[.gitlab-ci.yml](.gitlab-ci.yml) runs the same thing on GitLab.com (remote
`git@gitlab.com:linchen911/fastapi-postgres-ai.git`): the four test jobs on **every push**, and on
**`main`** the same three deploy steps — each calling [scripts/deploy-azure.sh](scripts/deploy-azure.sh),
so CI and local runs execute identical commands:

| Job | Stage | Image | Script action |
|---|---|---|---|
| `build:image` | build | `docker:27.5-cli` + `docker:27.5-dind` service | `./scripts/deploy-azure.sh build` |
| `deploy:azure` | deploy | `mcr.microsoft.com/azure-cli:2.79.0` | `./scripts/deploy-azure.sh update` |
| `verify:azure` | verify | `alpine:3.22` | `./scripts/deploy-azure.sh verify` |

The `test` stage gates the deploy — a red test job stops the pipeline before anything reaches Azure. The
image tag is the first 7 chars of `$CI_COMMIT_SHA`, resolved by the same script (no Bitbucket variable
involved).

Setup is one-time: add the same values as **CI/CD variables** (Settings → CI/CD → Variables), marking
`ACR_PASSWORD` and `AZURE_CLIENT_SECRET` as **Masked** — the value table is in
[AZURE_RUNBOOK.md](AZURE_RUNBOOK.md#gitlab-ci-gitlabciyml). Unlike Bitbucket, no docker override is
needed: the dind service is privileged, so buildx works as-is.

`deploy:azure` is bound to the GitLab **environment `production`** (Operate → Environments), so every
deploy is tracked there. To redeploy without a code change: **Run pipeline → `main`**, or run
`./scripts/deploy-azure.sh all` locally.

### Verify the deployment

Two suites hit the live site. Neither runs on an ordinary push: [bitbucket-pipelines.yml](bitbucket-pipelines.yml)
and [.gitlab-ci.yml](.gitlab-ci.yml) both keep their test jobs offline-only, because the app scales to zero
and the Free Trial subscription is paused once its credit runs out, so a live check must not gate pull
requests. The HTTP smoke suite *does* run
automatically as the last step of an Azure deploy (`main` push on either pipeline, or the manual
`deploy-azure` pipeline on Bitbucket), where a live check is exactly the point — with
`AZURE_SMOKE_RETRIES=20` to ride out the cold start.

```bash
./scripts/test-azure.sh              # HTTP smoke: SPA, assets, config, /docs + /redoc, /news, auth
cd frontend && npm run test:azure    # browser: login, bad credentials, dashboard, /docs Swagger, news page
```

[scripts/test-azure.sh](scripts/test-azure.sh) retries the first request (cold start) then asserts **22
checks**, including every regression listed below: the SPA and its bundle load, `/docs` and `/redoc` serve
real Swagger/ReDoc (sent with a **browser `Accept: text/html` header** — with curl's default `*/*` you get
Swagger UI even when a browser gets a blank page), `/news` serves without redirecting, `openapi.json` is
not `null`, redirects stay on `https://`, and an authenticated admin can read `/users/`. Override target or
credentials with `AZURE_BASE_URL`, `AZURE_ADMIN_ACCOUNT`, `AZURE_ADMIN_PASSWORD`.

`npm run test:azure` runs [frontend/tests/azure-live.spec.js](frontend/tests/azure-live.spec.js) — **6
tests, no `page.route` mocks**, real API: login form, bad credentials, admin login, `/docs` rendering
Swagger instead of the SPA shell, the news page, and the dashboard — under
[frontend/playwright.azure.config.js](frontend/playwright.azure.config.js) (no `webServer`, longer timeouts
for cold starts). The default `npm run test:e2e` ignores that spec, so CI stays offline.

### Teardown

```bash
az group delete -n rg-fastapi-postgres-ai --yes --no-wait   # removes everything, incl. Postgres
```

### Azure-specific pitfalls (already fixed — don't regress these)

1. **Register slash-less paths on both forms.** The frontend calls `GET /news`, so
   [routers/news.py](routers/news.py) registers `@router.get('')` *and* `@router.get('/')`.
   Without the bare path Starlette answers `/news` with a `307` whose `Location` is built from the
   plain-HTTP ASGI scheme — behind Container Apps' TLS terminator that becomes `http://`, and the
   browser blocks the HTTPS→HTTP downgrade as mixed content (the page shows *"Network Error"*).
   This is invisible on minikube, where everything is already plain HTTP.
2. **Run uvicorn with `--proxy-headers --forwarded-allow-ips=*`** (set in the [Dockerfile](Dockerfile))
   so redirects built from `request.url` use `https://`. Local Compose does not depend on this.
3. **Return the cached OpenAPI schema.** `custom_openapi()` in [main.py](main.py) must
   `return openapi_schema` after caching it, otherwise the first request after every cold start
   responds `null` and Swagger UI loads empty.
4. **Keep `/docs` out of the SPA fallback.** `SPAMiddleware` in [main.py](main.py) serves `index.html` for
   any GET whose `Accept` contains `text/html` — exactly what a browser sends when navigating to `/docs`.
   Doc routes (`/docs`, `/redoc`, `/openapi.json`) therefore return early to FastAPI. Without that the
   request answers `200` with the SPA shell, React Router matches no route, and the page is blank. A plain
   `curl` sends `Accept: */*` and gets real Swagger UI, so only a browser-style Accept header — or
   `./scripts/test-azure.sh` — exposes the problem.

## AWS Deployment

The AWS stack lives in [`terraform/aws/`](terraform/aws/) (ECS Fargate + RDS
PostgreSQL + ALB + ECR + Secrets Manager) and is separate from the Kubernetes
Terraform above. One command builds, pushes and deploys:

```bash
aws configure                       # region eu-north-1, account 912748707475
./scripts/aws-deploy.sh             # build -> ECR push -> terraform apply -> health check
```

Terraform outputs the public `app_url` (HTTPS via CloudFront's default
certificate); log in with the seeded `admin` / `admin123` account and change the
password.

### AWS URLs

| Endpoint | URL | Notes |
|----------|-----|-------|
| **HTTPS (CloudFront — use this)** | https://d35rlqsnxkzzzn.cloudfront.net | Valid TLS cert, HTTP redirects to HTTPS; `app_url` output |
| HTTP (ALB direct) | http://fastapi-postgres-ai-prod-alb-1553405536.eu-north-1.elb.amazonaws.com | Plain HTTP on port 80 only; `alb_url` output |

Re-run `terraform -chdir=terraform/aws output` after any redeploy that changes
infrastructure to refresh these values. Tear everything down with
`./scripts/aws-destroy.sh`.

Full details — architecture, cost, secret rotation, logs, troubleshooting — are
in [AWS_RUNBOOK.md](AWS_RUNBOOK.md).

## Unit Tests

Unit tests use **pytest** and live in [tests/](tests/). They cover the async engine connection-pool configuration (`DB_*` env vars, `pool_pre_ping`, recycle, echo), the AI Summary endpoint's OpenRouter retry/backoff and error-detail behavior, `llmbase.py` singleton/cache behavior (`tests/test_llmbase.py`), and the `data_analysis` pipeline (`tests/test_data_analysis.py`: `clean_data`, `aggregate_for_charting`, `detect_anomalies`, `build_deterministic_chart`, report nodes, helper functions). All new changes are covered.

```bash
pip install -r requirements-dev.txt
python -m pytest tests/
```

Tests run fully offline — no database, network access, or API keys required. (Terraform, Ansible, and Playwright have their own test entrypoints, covered above and below.)

## E2E Tests (Playwright)

End-to-end tests use **Playwright** and live in [frontend/tests/](frontend/tests/). They cover the login flow: form render, failed-login error message, and successful login redirect to `/home` with JWT persistence in `localStorage`. API calls are mocked via `page.route` — tests need no backend, database, or API keys.

```bash
cd frontend
npm install
npx playwright install chromium   # first run only
npm run test:e2e
```

[frontend/playwright.config.js](frontend/playwright.config.js) starts the Vite dev server automatically (`webServer`) on `http://127.0.0.1:5173` — no manual `npm run dev` required. [frontend/vite.config.js](frontend/vite.config.js) binds `127.0.0.1` explicitly so Playwright's probe can reach the dev server (Vite's default `localhost` may bind only `[::1]` on some systems).

**Live Azure suite:** [frontend/tests/azure-live.spec.js](frontend/tests/azure-live.spec.js) runs the same
flows against the deployed Container App with **no mocks** (real login, real JWT, real `/news`, real
`/docs`) — 6 tests covering form render, rejected credentials, admin login, Swagger UI rendering, the news
page and the dashboard. It uses a separate config,
[frontend/playwright.azure.config.js](frontend/playwright.azure.config.js) — no `webServer`, bigger timeouts
for cold starts — and is started with `npm run test:azure`. The default config sets `testIgnore` on that
file, so `npm run test:e2e` (and CI) never touches Azure. See
[Verify the deployment](#verify-the-deployment).

**CI:** [.gitlab-ci.yml](.gitlab-ci.yml) and [bitbucket-pipelines.yml](bitbucket-pipelines.yml) run `npm ci && npm run test:e2e` in `mcr.microsoft.com/playwright:v1.63.0-noble`. The image version must match `@playwright/test` in [frontend/package.json](frontend/package.json) — bump both together or Chromium lookups fail. On failure, `frontend/test-results/` and `frontend/playwright-report/` are uploaded as build artifacts (both gitignored).

## CORS

The backend allows all origins (`*`), methods, and headers for development. Restrict `allow_origins` in [main.py](main.py#L10-L16) for production.

## Database Schema

On startup the app creates any missing tables defined by the SQLAlchemy models in [models/](models/) via `Base.metadata.create_all()` and seeds a default `admin` user if none exists — both in the [main.py](main.py) lifespan (see [Database auto-init & login guarantee](#database-auto-init--login-guarantee)). `create_all` only creates missing tables — it never alters existing ones, so it is **not** a migration tool for schema changes.

`psycopg2-binary` remains in requirements only for the standalone [test.py](test.py) script; the API itself uses `asyncpg`.

### Connection Pooling

The async engine in [database.py](database.py) uses SQLAlchemy's connection pool (`AsyncAdaptedQueuePool`) configured via the `DB_*` environment variables above. Stale connections are checked with `pool_pre_ping` before use and recycled after `DB_POOL_RECYCLE` seconds. On shutdown, the app lifespan in [main.py](main.py) calls `engine.dispose()` so all pooled connections are closed cleanly (important for Docker/K8s rollouts).

## SPA Static File Serving

When a `static/` directory exists (built frontend), `SPAMiddleware` in [main.py](main.py) serves it as a
single-page application, in this order:

| Condition | Response |
|-----------|----------|
| Path is `/docs`, `/redoc` or `/openapi.json` | Passed straight to FastAPI (never the SPA shell) |
| Path resolves to a file under `static/` (`/assets/*`, `/config.json`, `/index.html`, …) | That file |
| `GET` whose `Accept` contains `text/html` | `index.html`, so React Router handles refresh/deep links |
| Anything else (Axios calls use `Accept: application/json`) | Passed to the router unchanged |

The `text/html` condition is what a browser sends when it navigates, which is why a refresh of
`/ai/search` — an SPA path sharing the `/ai` API prefix — gets the SPA instead of a `405`. It is also why
the doc routes need their early return: without it, opening `/docs` returns `index.html` with **HTTP 200**,
React Router matches no route, and the page stays blank while a plain `curl` (default `Accept: */*`) still
sees real Swagger UI. See pitfall 4 in
[Azure-specific pitfalls](#azure-specific-pitfalls-already-fixed--dont-regress-these).

To build and serve the frontend:

```bash
cd frontend
npm install
npm run build
cp -r dist ../static
```

Or use Docker Compose, which builds the frontend automatically.

## Request/Response Logging

`ApiIOMiddleware` logs method, path, status code, duration, and request/response bodies for every request.

**Skipped by default:** `/docs`, `/redoc`, `/openapi.json`, `/docs/oauth2-redirect`, `/favicon.ico`, and `OPTIONS` requests.

**Logs:** Written to `logs/YYYY-MM-DD.log` (one file per day, auto-created). The same file also receives the backend's own output via [app_logging.py](app_logging.py):

- **Python `logging`** - records from the root logger (all app loggers such as `routers.news`) and from `uvicorn` / `uvicorn.error` are formatted as `<time> | <LEVEL> <logger>: <message>`
- **`print()` / stderr** - `sys.stdout` and `sys.stderr` are mirrored to the console and written as `STDOUT: <line>` / `STDERR: <line>` (ANSI colour codes stripped)
- **Daily rollover** - `DailyFileHandler` switches to the new day's file at midnight and flushes every record so the live viewer sees lines immediately
- **No duplicates / noise** - `uvicorn.access` is left on the console only (API I/O already logs each request); SQLAlchemy `echo=True` statements are excluded from the file; noisy third-party loggers (`httpx`, `openai`, `asyncio`, ...) are set to `WARNING`
- **Reload-safe** - `setup_backend_logging()` runs at import and again in the lifespan hook so uvicorn loggers configured after import (reload mode) are bound exactly once

**Config options** (in [main.py](main.py#L11)):

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `skip_paths` | `set[str]` | docs/openapi/favicon paths | Paths to exclude from logging |
| `skip_html` | `bool` | `True` | Skip logging HTML responses (e.g. Swagger UI) |

Binary request/response bodies are logged as `<N bytes binary>` instead of raw content.

## API Docs

http://127.0.0.1:8001/docs

Endpoints marked as authenticated require a valid JWT token in the `Authorization: Bearer <token>` header. Authentication varies by route; the data analysis and search endpoints do not currently require a token.

## Endpoints

### Auth

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| POST | /auth/token | Login and get JWT token (rejects inactive accounts) | No |
| POST | /auth/hashpwd | Hash a password with bcrypt | No |

### Users

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | /users/ | List all users |
| GET | /users/{user_id} | Get user by ID |
| POST | /users/ | Create user |
| PUT | /users/{user_id} | Update user |
| DELETE | /users/{user_id} | Delete user |

### Devices

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | /devices/ | List all devices (optional `?user_account=` filter by role) |
| GET | /devices/{device_id} | Get device by ID |
| POST | /devices/ | Create device |
| PUT | /devices/{device_id} | Update device |
| DELETE | /devices/{device_id} | Delete device |

### Roles

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | /roles/ | List all roles (with associated devices) |
| GET | /roles/{role_id} | Get role by ID |
| POST | /roles/ | Create role with device associations |
| PUT | /roles/{role_id} | Update role and device associations |
| DELETE | /roles/{role_id} | Delete role |

### Events

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | /events | List current events (one per device) |
| PUT | /events | Add/update an event for a device |
| WS | /events/ws?token=\<jwt\> | WebSocket for real-time event updates |

### gRPC

See [gRPC API (internal)](#grpc-api-internal). Proto package `fastapi_postgres.v1` exposes `AuthService.Login`, `DeviceService` CRUD and `EventService.PublishEvent`/`WatchEvents` on port `50051` (plaintext h2c internal only). Authenticated RPCs use metadata `authorization: Bearer <jwt>`.

### AI Summary

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| POST | /ai/summary | Generate AI summary of device statistics via OpenRouter | Yes |

### LangGraph Search Assistant

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| POST | /ai/search | Smart search using LangGraph + Tavily API + OpenRouter LLM (BR.de for Bayern traffic) | No |

### Data Analysis

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| POST | /ai/data | Analyze an uploaded tabular file and return an HTML report with charts | No |
| POST | /ai/data/deep | Run the multi-stage planner/analyst/reporter workflow and return an HTML report | No |

Both endpoints accept `multipart/form-data` with a file field named `file`. Supported formats are CSV, TSV, XLS, XLSX, JSON, JSONL, NDJSON, Parquet, Feather, XML, HTML/HTM, and PBIX. Uploads are limited to 50 MB; `.sql` files are available only to the command-line workflow. Successful responses include an `html` property. The standard endpoint caches completed results in memory for repeated identical uploads; the deep endpoint runs the longer three-stage workflow.

### Traffic Analysis

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| POST | /ai/traffic/cars | Detect vehicles in a video stream using YOLOv8 | Yes |

### News

| Method | Endpoint | Description | Auth |
|--------|----------|-------------|------|
| GET | /news | Fetch traffic messages from BR.de (2-min cache). Also served at `/news/` — both paths are registered on purpose (see [Azure Deployment](#azure-deployment)) | No |
| GET | /news?force=true | Force refresh, bypass cache | No |

## Models

### User

| Field | Type | Description |
|-------|------|-------------|
| Id | Integer | Primary key |
| Account | String(50) | Unique username |
| Name | String(50) | Display name |
| Email | String(50) | Email address |
| Pwd | String(200) | Password hash |
| IsActive | Boolean | Active status |
| RoleId | BigInteger | Role identifier |
| CreatedDate | DateTime | Creation timestamp |
| UpdatedDate | DateTime | Last update timestamp |

### Device

| Field | Type | Description |
|-------|------|-------------|
| Id | Integer | Primary key |
| Code | String(50) | Unique device code |
| Name | String(50) | Device name |
| DeviceType | String(20) | Device type |
| Params | String(200) | Device parameters |
| Lat | Decimal(9,6) | Latitude |
| Lng | Decimal(9,6) | Longitude |
| IsActive | Boolean | Active status |
| Status | String(20) | Device status |
| CreatedDate | DateTime | Creation timestamp |
| UpdatedDate | DateTime | Last update timestamp |

### Role

| Field | Type | Description |
|-------|------|-------------|
| Id | Integer | Primary key |
| Name | String(50) | Role name |
| Devices | Relationship | Associated devices (many-to-many via `roledevices`) |
| CreatedDate | DateTime | Creation timestamp |
| UpdatedDate | DateTime | Last update timestamp |

### RoleDevice (Association Table)

| Field | Type | Description |
|-------|------|-------------|
| RoleId | BigInteger | Foreign key → `roles.id` (composite PK) |
| DeviceId | BigInteger | Foreign key → `devices.id` (composite PK) |

## Authentication

1. Obtain a JWT token via `POST /auth/token` with `account` and `password`
2. Use the token in the `Authorization: Bearer <token>` header for all protected endpoints
3. Tokens expire after 60 minutes
4. Inactive accounts are rejected at login

### Password Security

Passwords are automatically hashed with bcrypt via `security.get_password_hash()` before being stored to the database. This applies to both user creation and updates.

## Frontend

The [frontend/](frontend/) directory contains a React 19 + Vite 8 application with:

- **React Router 7** — client-side routing
- **Bootstrap 5** — UI components
- **Axios** — HTTP client for API calls
- **Chart.js** — Pie and bar charts for dashboard visualizations
- **Leaflet** — Interactive maps with device markers, tooltips, popups, and live stream modal
- **Sidebar** — Active sidebar link highlighting (`Sidebar.css` + `Sidebar.jsx`) and `Data Analysis` navigation item
- **Playwright E2E** — `frontend/tests/data-analysis.spec.js` (upload, disabled buttons, error messages, sidebar nav) + existing `login.spec.js`; `npm run test:e2e` runs offline with `page.route` mocks

### Axios Configuration

The app uses a centralized Axios instance ([frontend/src/axios.js](frontend/src/axios.js)) with a response interceptor that:

- Catches **401 Unauthorized** responses
- Clears stored `token` and `account` from `localStorage`
- Redirects to the login page (`/`)
- Skips the redirect for login requests (`/auth/token`)

### Page Layout

Users, Roles, and Devices pages use `container-fluid` for full-width content area. Other pages (Home, Events, News) also use `container-fluid`.
