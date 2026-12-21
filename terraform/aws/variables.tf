variable "aws_region" {
  description = "AWS region to deploy into."
  type        = string
  default     = "eu-north-1"
}

variable "project_name" {
  description = "Short name used to prefix and tag AWS resources."
  type        = string
  default     = "fastapi-postgres-ai"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,20}$", var.project_name))
    error_message = "project_name must be 2-21 characters: lowercase letters, digits and dashes."
  }
}

variable "environment" {
  description = "Deployment environment name (used in resource names)."
  type        = string
  default     = "prod"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,15}$", var.environment))
    error_message = "environment must be 2-16 characters: lowercase letters, digits and dashes."
  }
}

variable "vpc_cidr" {
  description = "CIDR block for the VPC."
  type        = string
  default     = "10.20.0.0/16"
}

variable "availability_zone_count" {
  description = "Number of AZs to spread subnets across (minimum 2)."
  type        = number
  default     = 2

  validation {
    condition     = var.availability_zone_count >= 2 && var.availability_zone_count <= 4
    error_message = "availability_zone_count must be between 2 and 4."
  }
}

variable "alb_ingress_cidrs" {
  description = "CIDRs allowed to reach the load balancer."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "acm_certificate_arn" {
  description = "Optional ACM certificate ARN. When set, HTTPS is enabled and HTTP redirects to it."
  type        = string
  default     = ""
}

variable "enable_cloudfront" {
  description = "Front the ALB with CloudFront so the app is reachable over HTTPS on the default *.cloudfront.net domain."
  type        = bool
  default     = true
}

# --- Database -------------------------------------------------------------

variable "db_instance_class" {
  description = "RDS instance class."
  type        = string
  default     = "db.t4g.micro"
}

variable "db_name" {
  description = "Initial database name."
  type        = string
  default     = "dzservice"
}

variable "db_username" {
  description = "RDS master username."
  type        = string
  default     = "postgres"
}

variable "db_password" {
  description = "RDS master password. Leave empty to generate a strong one."
  type        = string
  default     = ""
  sensitive   = true

  validation {
    condition     = var.db_password == "" || length(var.db_password) >= 8
    error_message = "db_password must be empty (auto-generated) or at least 8 characters."
  }
}

variable "db_multi_az" {
  description = "Enable a standby RDS instance (doubles DB cost)."
  type        = bool
  default     = false
}

variable "db_allocated_storage" {
  description = "RDS storage in GiB (gp3, autoscaling up to 5x)."
  type        = number
  default     = 20
}

variable "db_backup_retention_days" {
  description = "Automated backup retention period. 0 disables backups."
  type        = number
  default     = 1
}

# --- Application secrets --------------------------------------------------

variable "secret_key" {
  description = "JWT signing key. Leave empty to generate one."
  type        = string
  default     = ""
  sensitive   = true
}

variable "llm_api_key" {
  description = "OpenRouter (or compatible) API key."
  type        = string
  default     = ""
  sensitive   = true
}

variable "llm_base_url" {
  description = "LLM API base URL."
  type        = string
  default     = "https://openrouter.ai/api/v1"
}

variable "llm_base_model" {
  description = "LLM model identifier."
  type        = string
  default     = "openrouter/free"
}

variable "tavily_api_key" {
  description = "Tavily search API key."
  type        = string
  default     = ""
  sensitive   = true
}

# --- API container --------------------------------------------------------

variable "api_image_tag" {
  description = "Image tag deployed to ECS (set by scripts/aws-deploy.sh)."
  type        = string
  default     = "latest"
}

variable "api_cpu" {
  description = "Fargate task CPU units (256, 512, 1024, ...)."
  type        = number
  default     = 512
}

variable "api_memory" {
  description = "Fargate task memory in MiB."
  type        = number
  default     = 1024
}

variable "api_desired_count" {
  description = "Number of API tasks to run."
  type        = number
  default     = 1
}

variable "log_retention_days" {
  description = "CloudWatch log retention for the API container."
  type        = number
  default     = 14
}
