output "aws_region" {
  description = "Region the stack is deployed in."
  value       = var.aws_region
}

output "app_url" {
  description = "Public URL of the application (CloudFront HTTPS when enabled)."
  value = var.enable_cloudfront ? "https://${aws_cloudfront_distribution.app[0].domain_name}" : (
    var.acm_certificate_arn != "" ? "https://${aws_lb.main.dns_name}" : "http://${aws_lb.main.dns_name}"
  )
}

output "alb_url" {
  description = "Direct ALB URL (HTTP unless an ACM certificate is configured)."
  value       = var.acm_certificate_arn != "" ? "https://${aws_lb.main.dns_name}" : "http://${aws_lb.main.dns_name}"
}

output "cloudfront_domain_name" {
  description = "CloudFront distribution domain (null when disabled)."
  value       = var.enable_cloudfront ? aws_cloudfront_distribution.app[0].domain_name : null
}

output "alb_dns_name" {
  description = "ALB DNS name (use this for a custom domain CNAME)."
  value       = aws_lb.main.dns_name
}

output "ecr_repository_url" {
  description = "ECR repository to push images to."
  value       = aws_ecr_repository.api.repository_url
}

output "ecs_cluster_name" {
  description = "ECS cluster name."
  value       = aws_ecs_cluster.main.name
}

output "ecs_service_name" {
  description = "ECS service name."
  value       = aws_ecs_service.api.name
}

output "db_endpoint" {
  description = "RDS endpoint (host:port)."
  value       = "${aws_db_instance.main.address}:${aws_db_instance.main.port}"
}

output "db_name" {
  description = "Database name."
  value       = var.db_name
}

output "app_secret_arn" {
  description = "Secrets Manager ARN holding the runtime secrets."
  value       = aws_secretsmanager_secret.app.arn
}
