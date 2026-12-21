# AWS Deployment Runbook — ECS Fargate + RDS

Deploys the FastAPI + PostgreSQL + React app to AWS as a single container
behind an Application Load Balancer, with a managed PostgreSQL database and
secrets in AWS Secrets Manager.

Everything lives in [`terraform/aws/`](terraform/aws/) and is independent of the
existing Kubernetes/Helm/Azure Terraform in [`terraform/`](terraform/) — those
files and their state are untouched.

## Architecture

```
Internet
   │  https://<id>.cloudfront.net  (default CloudFront certificate)
   ▼
CloudFront                       no caching, forwards all methods/headers
   │  http :80 (origin)
   ▼
Application Load Balancer        public subnets, 2 AZs
   │  :8001
   ▼
ECS Fargate service (1 task)     public subnets, public IP, no NAT gateway
   │  :5432
   ▼
RDS PostgreSQL 16                private subnets, not publicly accessible

ECR             image registry (last 10 images kept)
Secrets Manager runtime secrets (DB password, JWT key, LLM/Tavily keys)
CloudWatch Logs /ecs/<project>-<env>
```

Design notes:

- **CloudFront provides HTTPS without a domain.** Browsers auto-upgrade typed
  URLs to HTTPS; the ALB has no 443 listener, so those requests hang. CloudFront's
  default `*.cloudfront.net` certificate fixes that. It also means clients never
  need to reach the ALB directly. Set `enable_cloudfront = false` to remove it.
- **No NAT gateway.** Fargate tasks run in public subnets with a public IP so
  they can reach ECR, Secrets Manager and CloudWatch. Their security group only
  accepts traffic from the ALB. This saves ~$32/month versus a NAT gateway.
- **No DB init scripts.** The app runs `Base.metadata.create_all()` and seeds
  the `admin` user on startup (`main.py` lifespan), so RDS only needs an empty
  `dzservice` database.
- **Health check is `/docs`.** The app has no `/health` endpoint; `/docs`
  returns 200 and bypasses the SPA fallback middleware.

## What Terraform creates

| Resource | Name |
|---|---|
| VPC, IGW, 2 public + 2 private subnets | `<project>-<env>-vpc` |
| ECR repository | `<project>-<env>` |
| RDS PostgreSQL 16 (`db.t4g.micro`, 20 GiB gp3) | `<project>-<env>-db` |
| Secrets Manager secret | `<project>-<env>/app` |
| ECS cluster / service / task definition | `<project>-<env>` / `<project>-<env>-api` |
| ALB + target group | `<project>-<env>-alb` / `<project>-<env>-tg` |
| CloudWatch log group | `/ecs/<project>-<env>` |
| IAM execution role | `<project>-<env>-ecs-execution` |

Defaults: `project = fastapi-postgres-ai`, `env = prod`, region `eu-north-1`.

## Prerequisites

- Terraform >= 1.6 (tested with 1.9.5)
- Docker (running)
- AWS CLI v2 (`aws --version`)
- AWS credentials for account `912748707475` with permission to create
  VPC/ECR/ECS/RDS/ALB/Secrets Manager/IAM resources
  (the `AccountFullAccessRole` from the console is sufficient)

### Credentials

**Workshop / Event Engine / CloudShell accounts** (`AccountFullAccessRole`):
open the account page's **Get AWS CLI credentials** dialog and copy the three
values, then on this machine run:

```bash
aws configure
# AWS Access Key ID, Secret Access Key, region: eu-north-1
# paste the session token when prompted? `aws configure` does not ask for it.
```

`aws configure` cannot store a session token. For temporary credentials write
`~/.aws/credentials` directly:

```ini
[default]
aws_access_key_id     = ASIA...
aws_secret_access_key = ...
aws_session_token     = ...
```

**Long-lived IAM user**:

```bash
aws configure            # access key, secret, region eu-north-1
# or: aws configure sso && aws sso login
```

Verify:

```bash
aws sts get-caller-identity
# Account 912748707475, Arn ...:assumed-role/AccountFullAccessRole/...
```

If the CLI is not on PATH, this environment has it at `~/.local/bin/aws`.

## Deploy

```bash
# optional: pin settings (region, sizing, ALB CIDRs, ACM cert)
cp terraform/aws/terraform.tfvars.example terraform/aws/terraform.tfvars

# build -> push -> terraform apply -> wait for healthy
./scripts/aws-deploy.sh
```

The script:

1. loads app secrets from `.env` (`LLM_API_KEY`, `LLM_BASE_URL`,
   `LLM_BASE_MODEL`, `TAVILY_API_KEY`, `SECRET_KEY`) into `TF_VAR_*`;
2. checks AWS credentials;
3. creates the ECR repository first (`terraform apply -target`);
4. builds `linux/amd64` and pushes `<timestamp>` + `latest`;
5. runs the full `terraform apply` with `api_image_tag=<timestamp>`;
6. polls `http://<alb-dns>/docs` until it returns 200.

First run takes ~10–15 minutes (RDS is the slow part). Later deploys are ~2–4
minutes because only the task definition and service change.

Outputs:

```bash
terraform -chdir=terraform/aws output
# app_url, alb_dns_name, ecr_repository_url, ecs_cluster_name,
# ecs_service_name, db_endpoint, db_name, app_secret_arn, aws_region
```

Open `app_url` and log in with the seeded account:

- **Account:** `admin`
- **Password:** `admin123`  ← change it immediately from the Users page.

## Configuration

Set in `terraform/aws/terraform.tfvars` or via `TF_VAR_*`:

| Variable | Default | Purpose |
|---|---|---|
| `aws_region` | `eu-north-1` | deployment region |
| `project_name` / `environment` | `fastapi-postgres-ai` / `prod` | resource naming |
| `alb_ingress_cidrs` | `["0.0.0.0/0"]` | who can reach the ALB |
| `acm_certificate_arn` | `""` | enables HTTPS + HTTP→HTTPS redirect |
| `db_instance_class` | `db.t4g.micro` | RDS size |
| `db_multi_az` | `false` | RDS standby |
| `db_backup_retention_days` | `1` | 0 disables backups |
| `api_cpu` / `api_memory` | `512` / `1024` | Fargate task size |
| `api_desired_count` | `1` | task count |
| `llm_api_key`, `llm_base_url`, `llm_base_model`, `tavily_api_key` | from `.env` | AI features |
| `secret_key` | generated | JWT signing key |
| `db_password` | generated | RDS master password |

Non-secret app config (`POSTGRES_HOST`, `POSTGRES_DB`, `LLM_BASE_URL`, …) is set
as plain container environment; secrets are injected from Secrets Manager at
task start.

### HTTPS with a custom domain

By default the app is served at `https://<id>.cloudfront.net` using CloudFront's
default certificate, and port 80 redirects to HTTPS. To use your own domain you
need a certificate in **ACM in `us-east-1`** (CloudFront only accepts
certificates from that region) plus a Route 53 alias to the distribution. That
requires extending `cloudfront.tf` with `aliases` and a `viewer_certificate`
block.

If you prefer the ALB to terminate TLS instead, set `enable_cloudfront = false`,
request a certificate in the deployment region (`eu-north-1`), point a CNAME at
`alb_dns_name`, and set `acm_certificate_arn`. Terraform then adds a 443 listener
and redirects port 80 to it.

## Operations

```bash
REGION=eu-north-1
CLUSTER=fastapi-postgres-ai-prod
SERVICE=fastapi-postgres-ai-prod-api
LOG_GROUP=/ecs/fastapi-postgres-ai-prod

# live logs
aws logs tail "$LOG_GROUP" --follow --region "$REGION"

# service state and recent events
aws ecs describe-services --cluster "$CLUSTER" --services "$SERVICE" \
  --region "$REGION" --query 'services[0].[runningCount,desiredCount,events[0:5]]'

# shell inside the running task (python + asyncpg are available)
TASK=$(aws ecs list-tasks --cluster "$CLUSTER" --service-name "$SERVICE" \
  --query 'taskArns[0]' --output text --region "$REGION")
aws ecs execute-command --cluster "$CLUSTER" --task "$TASK" \
  --container api --interactive --command "/bin/bash" --region "$REGION"
```

### Redeploy

```bash
./scripts/aws-deploy.sh              # new image, new task definition revision
IMAGE_TAG=hotfix ./scripts/aws-deploy.sh
```

### Rotate secrets

ECS resolves `secrets` only when a task starts, so update the secret and force
a new deployment:

```bash
SECRET_ARN=$(terraform -chdir=terraform/aws output -raw app_secret_arn)
aws secretsmanager put-secret-value --secret-id "$SECRET_ARN" --region eu-north-1 \
  --secret-string '{"POSTGRES_PASSWORD":"...","SECRET_KEY":"...","LLM_API_KEY":"...","TAVILY_API_KEY":"..."}'
aws ecs update-service --cluster "$CLUSTER" --service "$SERVICE" \
  --force-new-deployment --region "$REGION"
```

Keep all four JSON keys — replacing the secret with a partial object breaks the
task. If you rotate `POSTGRES_PASSWORD`, also update the RDS master password
(`aws rds modify-db-instance --master-user-password ... --apply-immediately`).

### Backups

Automated backups run daily with 1-day retention by default. Manual snapshot:

```bash
aws rds create-db-snapshot --db-instance-identifier fastapi-postgres-ai-prod-db \
  --db-snapshot-identifier fastapi-postgres-ai-manual-$(date +%Y%m%d) \
  --region eu-north-1
```

## Cost (eu-north-1, always-on)

| Item | Approx. monthly |
|---|---|
| Fargate 0.5 vCPU / 1 GiB | $15–20 |
| RDS `db.t4g.micro` + 20 GiB gp3 | $15 |
| ALB + LCU | $18–22 |
| ECR / Secrets Manager / CloudWatch | $1–2 |
| **Total** | **~$50–60** |

No NAT gateway. For a short-lived demo, run `./scripts/aws-destroy.sh` when
finished; RDS and the ALB dominate the bill.

## Teardown

```bash
./scripts/aws-destroy.sh          # asks for confirmation
./scripts/aws-destroy.sh --yes
```

This deletes the ECS service, ALB, RDS instance **and its data**, the secret
(recovery window 0), the ECR repository (`force_delete`) and the VPC.

### Temporary deploy user (this workshop environment)

Because CloudShell credentials expire every ~9 minutes, a temporary IAM user
`fastapi-postgres-ai-deploy` with `AdministratorAccess` was created and its keys
stored in `~/.aws/credentials` (never in the repo). It survives deploys and can
be removed once the stack is destroyed. Run this from a principal that still
has credentials (CloudShell / the workshop role), **after**
`./scripts/aws-destroy.sh`:

```bash
aws iam list-access-keys --user-name fastapi-postgres-ai-deploy
aws iam delete-access-key --user-name fastapi-postgres-ai-deploy \
  --access-key-id AKIA...
aws iam detach-user-policy --user-name fastapi-postgres-ai-deploy \
  --policy-arn arn:aws:iam::aws:policy/AdministratorAccess
aws iam delete-user --user-name fastapi-postgres-ai-deploy
rm -f ~/.aws/credentials
```

The user cannot delete itself: removing its only access key first invalidates
the session used by the delete call, hence the external principal.

## Troubleshooting

| Symptom | Check |
|---|---|
| `NoCredentials` locally | `aws sts get-caller-identity`; workshop creds need `aws_session_token` in `~/.aws/credentials` |
| Task stops immediately | `aws ecs describe-tasks ... --query 'tasks[0].stoppedReason'`; usually image tag missing in ECR or secret ARN/permissions |
| `CannotPullContainerError` | image tag exists in ECR and execution role has `AmazonECSTaskExecutionRolePolicy` |
| ALB returns 502/503 | target group health: task must answer `/docs` 200 within 90 s; check logs for DB connection errors |
| App starts then crashes | RDS SG must allow 5432 from the ECS SG; confirm `POSTGRES_HOST` points at the RDS endpoint |
| Login returns 500 / "relation users does not exist" | startup `create_all` failed; check logs for DB auth errors |
| `terraform apply` times out on ECS | first boot can be slow (`preload_cache` at startup); re-run apply, or raise `health_check_grace_period_seconds` |
| 504 after long AI requests | ALB idle timeout is 120 s; long LLM calls may exceed it |
| `terraform destroy` leaves resources | check the AWS console for RDS deletion protection or ENIs held by the ALB |
| Browser hangs / "took too long to respond" | the browser is trying HTTPS; use the CloudFront `app_url`, or the `http://` ALB URL (`alb_url` output) |
| CloudFront 504 on long AI requests | origin read timeout is 30 s; AI calls slower than that need a different front door or async job |

### Security notes

- Change the seeded `admin` password right after the first login.
- Default listener is plain HTTP. Restrict `alb_ingress_cidrs` or add an ACM
  certificate for any non-demo deployment.
- Terraform state contains the generated DB password and JWT key. Keep
  `terraform/aws/terraform.tfstate` local (git-ignored) or move to an encrypted
  S3 backend before sharing the project.
