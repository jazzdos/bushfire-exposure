# Access keys for both users are created by hand at human step H4 so secrets never
# enter Terraform state. Terraform creates no aws_iam_access_key.

# Uploader for the daily site publish. Least privilege: write and delete site objects,
# list the site bucket and invalidate this distribution, nothing else.
resource "aws_iam_user" "site_uploader" {
  name = "fire-exposure-site-uploader"
}

resource "aws_iam_user_policy" "site_uploader" {
  name = "publish-site"
  user = aws_iam_user.site_uploader.name

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "WriteSiteObjects"
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:DeleteObject"]
        Resource = "${aws_s3_bucket.site.arn}/*"
      },
      # s3:ListBucket is needed for the stale-object delete in the daily publish.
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
  })
}

# Uploader for off-site backups. No delete, so a compromised host cannot erase the
# off-site copy.
resource "aws_iam_user" "backup_uploader" {
  name = "fire-exposure-backup-uploader"
}

resource "aws_iam_user_policy" "backup_uploader" {
  name = "put-and-list-backups"
  user = aws_iam_user.backup_uploader.name

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "PutBackupObjects"
        Effect   = "Allow"
        Action   = ["s3:PutObject"]
        Resource = "${aws_s3_bucket.backup.arn}/*"
      },
      {
        Sid      = "ListBackupBucket"
        Effect   = "Allow"
        Action   = ["s3:ListBucket"]
        Resource = aws_s3_bucket.backup.arn
      },
    ]
  })
}
