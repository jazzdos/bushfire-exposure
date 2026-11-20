locals {
  site_origin_id = "site"

  # AWS managed cache policy "Managed-CachingOptimized"; its id is fixed and documented.
  caching_optimized_policy_id = "658327ea-f89d-4fab-a63d-7e88639e58f6"

  short_cache_paths = ["/status.json", "/data/exposure_latest.*"]
}

resource "aws_cloudfront_origin_access_control" "this" {
  name                              = "fire-exposure-s3"
  description                       = "Signs CloudFront requests to the private site bucket."
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

resource "aws_cloudfront_cache_policy" "latest" {
  name        = "fire-exposure-latest"
  comment     = "Short TTL so a new status.json or latest export shows within five minutes even if an invalidation fails."
  min_ttl     = 0
  default_ttl = 60
  max_ttl     = 300

  parameters_in_cache_key_and_forwarded_to_origin {
    enable_accept_encoding_brotli = true
    enable_accept_encoding_gzip   = true

    cookies_config {
      cookie_behavior = "none"
    }
    headers_config {
      header_behavior = "none"
    }
    query_strings_config {
      query_string_behavior = "none"
    }
  }
}

resource "aws_cloudfront_distribution" "this" {
  enabled             = true
  comment             = "fire-exposure site and data"
  default_root_object = "index.html"
  # Australian edge locations are only in PriceClass_All.
  price_class = "PriceClass_All"

  origin {
    origin_id                = local.site_origin_id
    domain_name              = aws_s3_bucket.site.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.this.id
  }

  default_cache_behavior {
    target_origin_id       = local.site_origin_id
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD"]
    cached_methods         = ["GET", "HEAD"]
    compress               = true
    cache_policy_id        = local.caching_optimized_policy_id
  }

  dynamic "ordered_cache_behavior" {
    for_each = local.short_cache_paths

    content {
      path_pattern           = ordered_cache_behavior.value
      target_origin_id       = local.site_origin_id
      viewer_protocol_policy = "redirect-to-https"
      allowed_methods        = ["GET", "HEAD"]
      cached_methods         = ["GET", "HEAD"]
      compress               = true
      cache_policy_id        = aws_cloudfront_cache_policy.latest.id
    }
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }
}
