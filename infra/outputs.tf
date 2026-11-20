output "site_bucket" {
  value       = aws_s3_bucket.site.bucket
  description = "Name of the private bucket holding the static site."
}

output "backup_bucket" {
  value       = aws_s3_bucket.backup.bucket
  description = "Name of the private versioned off-site backup bucket."
}

output "distribution_id" {
  value       = aws_cloudfront_distribution.this.id
  description = "CloudFront distribution id, used for cache invalidations."
}

output "distribution_domain" {
  value       = aws_cloudfront_distribution.this.domain_name
  description = "CloudFront domain name serving the site."
}
