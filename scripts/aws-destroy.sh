#!/usr/bin/env bash
# Tear down everything created by terraform/aws.
#
# Usage:  ./scripts/aws-destroy.sh [--yes]
#
# Deletes the ECS service, ALB, RDS instance (with its data), secrets and VPC.
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
TF_DIR="$ROOT/terraform/aws"

if [[ "${1:-}" != "--yes" ]]; then
  printf 'This destroys the AWS stack in %s, including the database and its data.\n' "$TF_DIR"
  read -r -p 'Type "destroy" to continue: ' answer
  [[ "$answer" == "destroy" ]] || { echo "Aborted."; exit 1; }
fi

terraform -chdir="$TF_DIR" init -input=false
terraform -chdir="$TF_DIR" destroy -input=false -auto-approve
