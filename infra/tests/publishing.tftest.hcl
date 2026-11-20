# Offline checks of the distribution and cache behaviours with a mock aws provider.
# Every run uses command = plan, so these tests make no AWS call.
# override_during = plan makes the overridden ids and ARNs known at plan time, so
# assertions can compare references. Assertions name attributes, never whole resource
# objects: a failing assertion that renders an aws_s3_bucket object crashes
# Terraform 1.15.8 ("value has marks, so it cannot be serialized as JSON").

mock_provider "aws" {
  override_during = plan

  override_resource {
    target = aws_s3_bucket.site
    values = {
      id                          = "mock-site"
      arn                         = "arn:aws:s3:::mock-site"
      bucket_regional_domain_name = "mock-site.s3.ap-southeast-2.amazonaws.com"
    }
  }

  override_resource {
    target = aws_s3_bucket.backup
    values = {
      id  = "mock-backup"
      arn = "arn:aws:s3:::mock-backup"
    }
  }

  override_resource {
    target = aws_cloudfront_origin_access_control.this
    values = { id = "EMOCKOAC" }
  }

  override_resource {
    target = aws_cloudfront_cache_policy.latest
    values = { id = "mock-latest-policy" }
  }

  override_resource {
    target = aws_cloudfront_distribution.this
    values = {
      id          = "EMOCKDIST"
      arn         = "arn:aws:cloudfront::mock:distribution/EMOCKDIST"
      domain_name = "emockdist.cloudfront.net"
    }
  }
}

variables {
  alert_email = "mock-alert@example"
}


run "cloudfront" {
  command = plan

  assert {
    condition     = aws_cloudfront_distribution.this.default_root_object == "index.html"
    error_message = "the default root object must be index.html"
  }

  assert {
    condition = (
      aws_cloudfront_origin_access_control.this.origin_access_control_origin_type == "s3" &&
      aws_cloudfront_origin_access_control.this.signing_behavior == "always" &&
      aws_cloudfront_origin_access_control.this.signing_protocol == "sigv4"
    )
    error_message = "the OAC must sign every S3 request with sigv4"
  }

  assert {
    condition = length(aws_cloudfront_distribution.this.origin) == 1 && alltrue([
      for o in aws_cloudfront_distribution.this.origin :
      o.origin_access_control_id == aws_cloudfront_origin_access_control.this.id
    ])
    error_message = "there must be exactly one origin and it must use the OAC"
  }

  assert {
    condition = alltrue([
      for b in concat(aws_cloudfront_distribution.this.default_cache_behavior, aws_cloudfront_distribution.this.ordered_cache_behavior) :
      b.viewer_protocol_policy == "redirect-to-https"
    ])
    error_message = "every behaviour must redirect HTTP to HTTPS"
  }

  assert {
    condition = alltrue([
      for b in concat(aws_cloudfront_distribution.this.default_cache_behavior, aws_cloudfront_distribution.this.ordered_cache_behavior) :
      toset(b.allowed_methods) == toset(["GET", "HEAD"]) && length(b.allowed_methods) == 2
    ])
    error_message = "every behaviour must allow exactly GET and HEAD"
  }

  assert {
    condition     = toset([for b in aws_cloudfront_distribution.this.ordered_cache_behavior : b.path_pattern]) == toset(["/status.json", "/data/exposure_latest.*"])
    error_message = "the ordered behaviours must cover exactly /status.json and /data/exposure_latest.*"
  }

  assert {
    condition     = length(aws_cloudfront_distribution.this.ordered_cache_behavior) == 2
    error_message = "there must be exactly two ordered behaviours"
  }

  assert {
    condition = alltrue([
      for b in aws_cloudfront_distribution.this.ordered_cache_behavior :
      b.cache_policy_id == aws_cloudfront_cache_policy.latest.id
    ])
    error_message = "every ordered behaviour must use the short-TTL latest cache policy"
  }

  assert {
    condition     = aws_cloudfront_cache_policy.latest.max_ttl <= 300
    error_message = "the latest cache policy must cap the TTL at five minutes"
  }

  assert {
    condition     = aws_cloudfront_distribution.this.default_cache_behavior[0].cache_policy_id == "658327ea-f89d-4fab-a63d-7e88639e58f6"
    error_message = "the default behaviour must use the managed CachingOptimized policy"
  }

  assert {
    condition     = aws_cloudfront_distribution.this.viewer_certificate[0].cloudfront_default_certificate
    error_message = "the distribution must use the default CloudFront certificate"
  }

  assert {
    condition = alltrue([
      for b in concat(aws_cloudfront_distribution.this.default_cache_behavior, aws_cloudfront_distribution.this.ordered_cache_behavior) :
      length(b.function_association) == 0
    ])
    error_message = "no behaviour may have a function association"
  }
}
