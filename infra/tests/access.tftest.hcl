# Offline checks of the buckets, IAM uploaders, budget and outputs with a mock aws provider.
# Every run uses command = plan, so these tests make no AWS call.
# override_during = plan makes the overridden ids and ARNs known at plan time, so
# assertions can compare references. Assertions name single attributes, never whole
# resource objects, and the policies are built with jsonencode (an
# aws_iam_policy_document data source returns a random string under the mock).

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


run "site_bucket_policy" {
  command = plan

  assert {
    condition     = length(jsondecode(aws_s3_bucket_policy.site.policy).Statement) == 1
    error_message = "the site bucket policy must have exactly one statement"
  }

  assert {
    condition     = jsondecode(aws_s3_bucket_policy.site.policy).Statement[0].Action == "s3:GetObject"
    error_message = "the site bucket policy must grant only s3:GetObject"
  }

  assert {
    condition     = jsondecode(aws_s3_bucket_policy.site.policy).Statement[0].Principal.Service == "cloudfront.amazonaws.com"
    error_message = "the site bucket policy must grant only the CloudFront service principal"
  }

  assert {
    condition     = jsondecode(aws_s3_bucket_policy.site.policy).Statement[0].Effect == "Allow"
    error_message = "the site bucket policy statement must be an Allow"
  }

  assert {
    condition     = jsondecode(aws_s3_bucket_policy.site.policy).Statement[0].Resource == "${aws_s3_bucket.site.arn}/*"
    error_message = "the site bucket policy must cover only objects in the site bucket"
  }

  assert {
    condition     = jsondecode(aws_s3_bucket_policy.site.policy).Statement[0].Condition.StringEquals["AWS:SourceArn"] == aws_cloudfront_distribution.this.arn
    error_message = "the site bucket policy must be limited to this distribution"
  }

  assert {
    condition = (
      aws_s3_bucket_public_access_block.site.block_public_acls &&
      aws_s3_bucket_public_access_block.site.block_public_policy &&
      aws_s3_bucket_public_access_block.site.ignore_public_acls &&
      aws_s3_bucket_public_access_block.site.restrict_public_buckets
    )
    error_message = "the site bucket must block all public access"
  }

  assert {
    condition = (
      aws_s3_bucket_public_access_block.backup.block_public_acls &&
      aws_s3_bucket_public_access_block.backup.block_public_policy &&
      aws_s3_bucket_public_access_block.backup.ignore_public_acls &&
      aws_s3_bucket_public_access_block.backup.restrict_public_buckets
    )
    error_message = "the backup bucket must block all public access"
  }
}

run "site_uploader" {
  command = plan

  assert {
    condition = jsondecode(aws_iam_user_policy.site_uploader.policy).Statement == [
      {
        Sid      = "WriteSiteObjects"
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:DeleteObject"]
        Resource = "${aws_s3_bucket.site.arn}/*"
      },
      {
        Sid      = "ListSiteBucket"
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = aws_s3_bucket.site.arn
      },
      {
        Sid      = "InvalidateDistribution"
        Effect   = "Allow"
        Action   = ["cloudfront:CreateInvalidation"]
        Resource = aws_cloudfront_distribution.this.arn
      },
    ]
    error_message = "the site uploader may only write and list the site bucket and create invalidations on this distribution"
  }

  assert {
    condition     = toset(flatten([for s in jsondecode(aws_iam_user_policy.site_uploader.policy).Statement : s.Action])) == toset(["s3:PutObject", "s3:DeleteObject", "s3:ListBucket", "cloudfront:CreateInvalidation"])
    error_message = "the site uploader must hold exactly PutObject, DeleteObject, ListBucket and CreateInvalidation"
  }

  assert {
    condition     = length(flatten([for s in jsondecode(aws_iam_user_policy.site_uploader.policy).Statement : s.Action])) == 4
    error_message = "the site uploader must list each of its four actions once"
  }

  assert {
    condition     = alltrue([for a in flatten([for s in jsondecode(aws_iam_user_policy.site_uploader.policy).Statement : s.Action]) : !strcontains(a, "*")])
    error_message = "the site uploader must not use a wildcard action"
  }

  assert {
    condition     = alltrue([for s in jsondecode(aws_iam_user_policy.site_uploader.policy).Statement : !strcontains(s.Resource, aws_s3_bucket.backup.arn)])
    error_message = "the site uploader must not reach the backup bucket"
  }
}

run "backup_uploader" {
  command = plan

  assert {
    condition     = toset(flatten([for s in jsondecode(aws_iam_user_policy.backup_uploader.policy).Statement : s.Action])) == toset(["s3:PutObject", "s3:ListBucket"])
    error_message = "the backup uploader must hold exactly PutObject and ListBucket"
  }

  assert {
    condition     = length(flatten([for s in jsondecode(aws_iam_user_policy.backup_uploader.policy).Statement : s.Action])) == 2
    error_message = "the backup uploader must list each of its two actions once"
  }

  assert {
    condition     = !contains(flatten([for s in jsondecode(aws_iam_user_policy.backup_uploader.policy).Statement : s.Action]), "s3:DeleteObject")
    error_message = "the backup uploader must not be able to delete backups"
  }

  assert {
    condition     = alltrue([for a in flatten([for s in jsondecode(aws_iam_user_policy.backup_uploader.policy).Statement : s.Action]) : !strcontains(a, "*")])
    error_message = "the backup uploader must not use a wildcard action"
  }

  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_user_policy.backup_uploader.policy).Statement :
      contains([aws_s3_bucket.backup.arn, "${aws_s3_bucket.backup.arn}/*"], s.Resource)
    ])
    error_message = "every backup uploader resource must be the backup bucket or its objects"
  }

  assert {
    condition     = alltrue([for s in jsondecode(aws_iam_user_policy.backup_uploader.policy).Statement : !strcontains(s.Resource, aws_s3_bucket.site.arn)])
    error_message = "the backup uploader must not reach the site bucket"
  }
}

run "backup_bucket" {
  command = plan

  assert {
    condition     = aws_s3_bucket_versioning.backup.versioning_configuration[0].status == "Enabled"
    error_message = "backup bucket versioning must be Enabled"
  }

  assert {
    condition     = alltrue([for r in aws_s3_bucket_server_side_encryption_configuration.backup.rule : alltrue([for d in r.apply_server_side_encryption_by_default : d.sse_algorithm == "AES256"])])
    error_message = "backup bucket default encryption must be AES256"
  }

  assert {
    condition     = length(aws_s3_bucket_lifecycle_configuration.backup.rule) == 1
    error_message = "the backup bucket must have exactly one lifecycle rule"
  }

  assert {
    condition     = alltrue([for r in aws_s3_bucket_lifecycle_configuration.backup.rule : r.status == "Enabled"])
    error_message = "the backup lifecycle rule must be Enabled"
  }

  assert {
    condition     = alltrue([for r in aws_s3_bucket_lifecycle_configuration.backup.rule : alltrue([for n in r.noncurrent_version_expiration : n.noncurrent_days == 90])])
    error_message = "noncurrent backup versions must expire after 90 days"
  }
}

run "budget_and_outputs" {
  command = plan

  assert {
    condition     = aws_budgets_budget.cost.budget_type == "COST"
    error_message = "the budget must track cost"
  }

  assert {
    condition     = aws_budgets_budget.cost.limit_amount == "5"
    error_message = "the budget limit must be 5"
  }

  assert {
    condition     = aws_budgets_budget.cost.limit_unit == "USD"
    error_message = "the budget limit must be in USD"
  }

  assert {
    condition     = aws_budgets_budget.cost.time_unit == "MONTHLY"
    error_message = "the budget must reset monthly"
  }

  assert {
    condition     = length(aws_budgets_budget.cost.notification) == 2
    error_message = "the budget must have exactly two notifications"
  }

  assert {
    condition     = toset([for n in aws_budgets_budget.cost.notification : n.notification_type]) == toset(["ACTUAL", "FORECASTED"])
    error_message = "the budget must notify on both ACTUAL and FORECASTED spend"
  }

  assert {
    condition     = alltrue([for n in aws_budgets_budget.cost.notification : n.threshold == 100])
    error_message = "every budget notification must trigger at a threshold of 100"
  }

  assert {
    condition     = alltrue([for n in aws_budgets_budget.cost.notification : n.threshold_type == "PERCENTAGE"])
    error_message = "every budget notification threshold must be a percentage"
  }

  assert {
    condition     = alltrue([for n in aws_budgets_budget.cost.notification : n.comparison_operator == "GREATER_THAN"])
    error_message = "every budget notification must use GREATER_THAN"
  }

  assert {
    condition     = alltrue([for n in aws_budgets_budget.cost.notification : contains(n.subscriber_email_addresses, var.alert_email)])
    error_message = "every budget notification must email var.alert_email"
  }

  assert {
    condition     = output.site_bucket == var.site_bucket_name
    error_message = "site_bucket must output the site bucket name"
  }

  assert {
    condition     = output.backup_bucket == var.backup_bucket_name
    error_message = "backup_bucket must output the backup bucket name"
  }

  assert {
    condition     = output.distribution_id == "EMOCKDIST"
    error_message = "distribution_id must output the CloudFront distribution id"
  }

  assert {
    condition     = output.distribution_domain == "emockdist.cloudfront.net"
    error_message = "distribution_domain must output the CloudFront domain name"
  }
}

run "alert_email_must_look_like_an_address" {
  command = plan

  variables {
    alert_email = "not-an-address"
  }

  expect_failures = [var.alert_email]
}
