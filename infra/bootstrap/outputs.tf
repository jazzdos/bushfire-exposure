output "state_bucket" {
  value       = aws_s3_bucket.state.bucket
  description = "Name of the Terraform state bucket; set this as the bucket in infra/versions.tf."
}
