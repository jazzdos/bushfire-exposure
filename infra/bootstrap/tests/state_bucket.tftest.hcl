mock_provider "aws" {}

variables {
  state_bucket_name = "fire-exposure-tfstate-test"
}

run "state_bucket_is_locked_down" {
  command = plan

  assert {
    condition     = aws_s3_bucket_versioning.state.versioning_configuration[0].status == "Enabled"
    error_message = "state bucket versioning must be Enabled"
  }

  assert {
    condition = (
      aws_s3_bucket_public_access_block.state.block_public_acls &&
      aws_s3_bucket_public_access_block.state.block_public_policy &&
      aws_s3_bucket_public_access_block.state.ignore_public_acls &&
      aws_s3_bucket_public_access_block.state.restrict_public_buckets
    )
    error_message = "all four public access block settings must be true"
  }

  assert {
    condition = (
      length(aws_s3_bucket_server_side_encryption_configuration.state.rule) == 1 &&
      alltrue(flatten([
        for rule in aws_s3_bucket_server_side_encryption_configuration.state.rule :
        [for d in rule.apply_server_side_encryption_by_default : d.sse_algorithm == "AES256"]
      ]))
    )
    error_message = "state bucket must use AES256 server-side encryption"
  }

  assert {
    condition     = output.state_bucket == var.state_bucket_name
    error_message = "state_bucket output must equal var.state_bucket_name"
  }
}
