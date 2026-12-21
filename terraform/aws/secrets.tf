resource "random_password" "db" {
  length  = 32
  special = true
  # RDS forbids '/', '"', '@' and spaces in the master password.
  override_special = "!#$%&*()-_=+[]{}<>:?"
}

resource "random_password" "secret_key" {
  length  = 64
  special = false
}

locals {
  db_password    = var.db_password != "" ? var.db_password : random_password.db.result
  app_secret_key = var.secret_key != "" ? var.secret_key : random_password.secret_key.result

  app_secret = {
    POSTGRES_PASSWORD = local.db_password
    SECRET_KEY        = local.app_secret_key
    LLM_API_KEY       = var.llm_api_key
    TAVILY_API_KEY    = var.tavily_api_key
  }
}

resource "aws_secretsmanager_secret" "app" {
  name                    = "${local.name_prefix}/app"
  description             = "Runtime secrets for the ${local.name_prefix} API task."
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "app" {
  secret_id     = aws_secretsmanager_secret.app.id
  secret_string = jsonencode(local.app_secret)
}
