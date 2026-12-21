#!/usr/bin/env bash
# Build the API image, push it to ECR and roll it out to ECS Fargate.
#
# Usage:  ./scripts/aws-deploy.sh
#
# Reads app secrets from .env (LLM_API_KEY, LLM_BASE_URL, LLM_BASE_MODEL,
# TAVILY_API_KEY, SECRET_KEY) unless the matching TF_VAR_* variables are
# already set. AWS credentials/region come from the standard AWS CLI chain
# (`aws configure`, SSO, AWS_PROFILE, AWS_REGION).
#
# Env overrides:
#   IMAGE_TAG   tag to build/push (default: UTC timestamp)
#   AWS_PROFILE standard AWS CLI profile
#   AWS_REGION  overrides terraform var aws_region
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
TF_DIR="$ROOT/terraform/aws"

log() { printf '\n==> %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

for bin in aws docker terraform; do
  command -v "$bin" >/dev/null 2>&1 || die "$bin not found on PATH"
done

# --- application secrets ---------------------------------------------------
if [[ -f "$ROOT/.env" ]]; then
  log "Loading application secrets from .env"
  set -a
  # shellcheck disable=SC1091
  . "$ROOT/.env"
  set +a
fi

export TF_VAR_llm_api_key="${TF_VAR_llm_api_key:-${LLM_API_KEY:-}}"
export TF_VAR_llm_base_url="${TF_VAR_llm_base_url:-${LLM_BASE_URL:-}}"
export TF_VAR_llm_base_model="${TF_VAR_llm_base_model:-${LLM_BASE_MODEL:-}}"
export TF_VAR_tavily_api_key="${TF_VAR_tavily_api_key:-${TAVILY_API_KEY:-}}"
export TF_VAR_secret_key="${TF_VAR_secret_key:-${SECRET_KEY:-}}"

# AWS_REGION wins over the terraform default only when TF_VAR_aws_region or
# terraform.tfvars do not set it.
if [[ -z "${TF_VAR_aws_region:-}" ]]; then
  if [[ -n "${AWS_REGION:-}" ]]; then
    export TF_VAR_aws_region="$AWS_REGION"
  elif [[ -n "${AWS_DEFAULT_REGION:-}" ]]; then
    export TF_VAR_aws_region="$AWS_DEFAULT_REGION"
  fi
fi

# --- credentials -----------------------------------------------------------
log "Checking AWS credentials"
if ! aws sts get-caller-identity >/dev/null 2>&1; then
  die "no AWS credentials found. Run 'aws configure' (or 'aws sso login --profile <name>' and export AWS_PROFILE)."
fi
aws sts get-caller-identity --query '[Account, Arn]' --output text

# --- ECR repository (needed before the first image push) -------------------
log "Initialising Terraform"
terraform -chdir="$TF_DIR" init -input=false

log "Ensuring the ECR repository exists"
terraform -chdir="$TF_DIR" apply -input=false -auto-approve -target=aws_ecr_repository.api

REGION="$(terraform -chdir="$TF_DIR" output -raw aws_region 2>/dev/null || true)"
REPO="$(terraform -chdir="$TF_DIR" output -raw ecr_repository_url)"
# A targeted apply does not persist outputs that only depend on variables, so
# fall back to the region embedded in the repository URL.
if [[ -z "$REGION" ]]; then
  REGION="$(printf '%s' "$REPO" | cut -d. -f4)"
fi
REGISTRY="${REPO%%/*}"
TAG="${IMAGE_TAG:-$(date -u +%Y%m%d-%H%M%S)}"

# --- build and push --------------------------------------------------------
log "Building image ${REPO}:${TAG}"
# Fargate task is X86_64; force the platform so arm64 hosts still produce a
# runnable image.
docker build --platform linux/amd64 -t "${REPO}:${TAG}" -t "${REPO}:latest" "$ROOT"

log "Logging in to ECR (${REGISTRY})"
aws ecr get-login-password --region "$REGION" \
  | docker login --username AWS --password-stdin "$REGISTRY"

log "Pushing ${TAG} and latest"
docker push "${REPO}:${TAG}"
docker push "${REPO}:latest"

# --- deploy ----------------------------------------------------------------
log "Applying infrastructure and rolling out ${TAG} (first run: 10-15 min)"
terraform -chdir="$TF_DIR" apply -input=false -auto-approve -var="api_image_tag=${TAG}"

URL="$(terraform -chdir="$TF_DIR" output -raw app_url)"

log "Waiting for the ALB to answer"
code=""
for _ in $(seq 1 18); do
  code="$(curl -s -o /dev/null -w '%{http_code}' "${URL}/docs" || true)"
  [[ "$code" == "200" ]] && break
  sleep 10
done

printf '\nDeployed image: %s\n' "${REPO}:${TAG}"
printf 'Application URL: %s\n' "$URL"
printf 'Health check:    %s/docs -> %s\n' "$URL" "${code:-no response}"
[[ "$code" == "200" ]] || die "the ALB is not returning 200 on /docs yet; check 'aws logs tail /ecs/<project>-<env> --follow' and the ECS service events."
