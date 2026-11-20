---
id: st-59bd
title: Provision the S3 bucket and CloudFront distribution with Terraform
type: chore
epic: st-074d
priority: P2
depends_on: []
touches: [docs/walkthroughs/32-infra.md, infra/.gitignore, infra/.terraform.lock.hcl, infra/bootstrap/.terraform.lock.hcl, infra/bootstrap/main.tf, infra/bootstrap/outputs.tf, infra/bootstrap/tests/state_bucket.tftest.hcl, infra/bootstrap/variables.tf, infra/bootstrap/versions.tf, infra/budget.tf, infra/cloudfront.tf, infra/iam.tf, infra/outputs.tf, infra/s3.tf, infra/tests/access.tftest.hcl, infra/tests/publishing.tftest.hcl, infra/variables.tf, infra/versions.tf]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

`infra/` adapted from `~/Documents/accu-tracker/infra/`:

- A private site bucket behind CloudFront Origin Access Control, and a CloudFront distribution (HTTPS only, default root `index.html`, short cache for `status.json` and `data/exposure_latest.*`).
- A site uploader identity for luminosity limited to `s3:PutObject`, `s3:DeleteObject` and `s3:ListBucket` on the site bucket and `cloudfront:CreateInvalidation` on the distribution (accu-tracker `infra/iam.tf` uploader pattern; S33's stale-object delete needs the list).
- A private backup bucket (block public access, versioning, SSE-S3, noncurrent versions expire after 90 days) and a backup uploader limited to `s3:PutObject` and `s3:ListBucket` on it, with no delete, so a compromised host cannot erase the off-site copy (S37).
- A US$5 monthly budget alarm whose address comes from `TF_VAR_alert_email`, never a tracked file.
- State: an S3 backend as accu-tracker does it (`infra/versions.tf`, with its bootstrap config). That bucket exists only after H4, so this story runs `terraform init -backend=false` and never `plan` or `apply`; both are human step H4, which also keeps AWS credentials out of the worker session.
- `infra/.gitignore` with `.terraform/`, `*.tfstate*`, `*.tfplan` and `*.tfvars` (`.terraform.lock.hcl` stays tracked).

## Acceptance Criteria

- [ ] `terraform fmt -check -recursive infra` and `terraform -chdir=infra validate` (after `init -backend=false`) exit 0.
- [ ] `terraform -chdir=infra test` exits 0 with `mock_provider "aws"` (pattern: accu-tracker `infra/tests/access.tftest.hcl`), asserting that the site bucket policy grants `s3:GetObject` only to the distribution, the site uploader's actions are exactly the four listed, and the backup uploader has no `s3:DeleteObject`.
- [ ] `git check-ignore infra/terraform.tfstate infra/x.tfplan infra/x.tfvars` prints all three paths.
- [ ] `scripts/scan-identity` exits 0, and `git grep -nE '[0-9]{12}' -- infra` prints nothing.
- [ ] `docs/walkthroughs/32-infra.md` exists with the four walkthrough headings.

## Implementation Plan

## Plan for st-59bd: S3 bucket, CloudFront and IAM Terraform in infra/

### Verified facts (explored in .worktrees/st-59bd, branch story/st-59bd, cut from b38c664)
- The worktree has no infra/, no scripts/ and no docs/walkthroughs/. Nothing from the story is already present. The root .gitignore has no terraform rules, so infra/.gitignore must carry them (including `.terraform/`).
- accu-tracker reference (read only, HEAD b576c85) at ~/Documents/accu-tracker/infra: versions.tf, variables.tf, s3.tf, cloudfront.tf, iam.tf, budget.tf, outputs.tf, tests/{access,publishing}.tftest.hcl, bootstrap/{main,versions,variables,outputs}.tf plus bootstrap/tests/state_bucket.tftest.hcl, and .terraform.lock.hcl. Provider pin is `= 5.100.0`, Terraform `>= 1.15`, region ap-southeast-2.
- Dropped from the accu-tracker pattern: the CloudFront basic-auth function and the `public` and `basic_auth_credentials` variables (this site is public under ODbL), the second data bucket (here `data/` is a prefix in the one site bucket), the GitHub OIDC provider and deploy role (the daily publish runs on luminosity with an uploader key, not GitHub Actions), and the `data/manifest.json` behaviour.
- scripts/scan-identity exists only in .worktrees/st-a950 (commit 65ec5bc). It runs `git rev-parse --show-toplevel` and scans `git ls-files`, so it scans the cwd repository, but only tracked files. New files must be seen by git: use `git add -N` (intent to add, not a commit) before running it.
- Two traps found while reading:
  1. scan-identity flags any email-shaped string. accu-tracker's mock `<user>@example.invalid` matches the scan regex, so the test must use a value without a dotted domain, e.g. `mock-alert@example`. That still passes the variable validation `^[^@\s]+@[^@\s]+$`.
  2. `git grep -nE '[0-9]{12}' -- infra` must print nothing, but accu-tracker's own lock file contains a `zh:` hash with a 15-digit run, and `terraform providers lock` writes many `zh:` hashes. Mock ARNs must also avoid a 12-digit account id (use `arn:aws:cloudfront::mock:distribution/EMOCKDIST`). Resolution: the committed lock files keep the `h1:` hashes (for darwin_arm64 and linux_amd64) and have the `zh:` lines removed. `zh:` hashes are optional, and Terraform verifies `h1:` on install. If an `h1:` line itself contains 12 consecutive digits, that is a real conflict: write it to the final report and stop on that file.
- The story is implementable as written.

### Resource design (names fixed so every task agrees)
- Region ap-southeast-2, AWS profile name `fire-exposure-tf` (a profile name, never a credential).
- State backend bucket `jazzdos-fire-exposure-tfstate`, key `fire-exposure/terraform.tfstate`, `use_lockfile = true`, `encrypt = true`. infra/bootstrap/ is a local-state config that creates that bucket; it is applied only at H4.
- Variables: `site_bucket_name` (default `jazzdos-fire-exposure-site`), `backup_bucket_name` (default `jazzdos-fire-exposure-backup`), `alert_email` (no default, validated, set via TF_VAR_alert_email).
- Resources: `aws_s3_bucket.site` with public access block and a one-statement policy (`s3:GetObject` to the cloudfront.amazonaws.com service principal, condition AWS:SourceArn equals the distribution ARN); `aws_cloudfront_origin_access_control.this`; `aws_cloudfront_cache_policy.latest` (TTL min 0, default 60, max 300); `aws_cloudfront_distribution.this` with default root `index.html`, `redirect-to-https` on every behaviour, GET and HEAD only, the managed CachingOptimized policy on the default behaviour, ordered behaviours `/status.json` and `/data/exposure_latest.*` on the `latest` policy, default CloudFront certificate and PriceClass_All; `aws_s3_bucket.backup` with public access block, versioning, SSE AES256 and a lifecycle rule (noncurrent versions expire at 90 days, incomplete multipart uploads abort at 7 days); `aws_iam_user.site_uploader` (`fire-exposure-site-uploader`) with inline policy actions exactly s3:PutObject and s3:DeleteObject on site/*, s3:ListBucket on the site bucket and cloudfront:CreateInvalidation on the distribution; `aws_iam_user.backup_uploader` (`fire-exposure-backup-uploader`) with s3:PutObject on backup/* and s3:ListBucket on the backup bucket only; `aws_budgets_budget.cost` (US$5 monthly, ACTUAL and FORECASTED at 100 percent, email from var.alert_email). No access keys are created in Terraform (the secret would land in state); H4 creates them by hand.
- Outputs: `site_bucket`, `backup_bucket`, `distribution_id`, `distribution_domain`.

### Steps
1. Batch 1, task T1 (infra root): write infra/.gitignore, versions.tf, variables.tf, s3.tf, cloudfront.tf, iam.tf, budget.tf, outputs.tf and tests/access.tftest.hcl and tests/publishing.tftest.hcl. Run `terraform -chdir=infra init -backend=false`, then `terraform providers lock -platform=darwin_arm64 -platform=linux_amd64`, and strip `zh:` lines from the lock. Gates: fmt, validate, test, check-ignore, 12-digit grep. Mutation checks prove the tests bite: add s3:DeleteObject to the backup policy and the test fails; broaden the bucket policy action and it fails; add a fifth site uploader action and it fails. Revert each.
2. Batch 1, task T2 (bootstrap, disjoint files): infra/bootstrap/{versions,variables,main,outputs}.tf, tests/state_bucket.tftest.hcl and its lock file. It proves the state bucket has versioning, all four public access block flags and SSE AES256.
3. Batch 2, task T3 (walkthrough and final gates): write docs/walkthroughs/32-infra.md with the four H2 headings, provenance (accu-tracker b576c85), the dropped pieces, the H4 handoff, the lock-file `zh:` note and the exact test result counts from the real run. Then run every acceptance check, including scan-identity from the st-a950 copy and the STANDARDS section 5 one-liner.

### What the tests prove (infra/tests, offline, mock_provider "aws", command = plan)
- Bucket policy has one statement, Action exactly `s3:GetObject`, Principal exactly the CloudFront service, source ARN condition equals the distribution ARN, resource is site/*.
- Site uploader actions, flattened, are exactly the four listed with no duplicates and no wildcard; resource scoping per statement is exact.
- Backup uploader actions are exactly s3:PutObject and s3:ListBucket, with no s3:DeleteObject and no wildcard, and it names only the backup bucket.
- Backup bucket is versioned, SSE AES256, fully public-blocked, noncurrent expiry is 90 days; site bucket is fully public-blocked.
- CloudFront: one origin with the OAC, default root index.html, every behaviour redirects to HTTPS, the two short-cache behaviours use the 300 second max policy, default behaviour uses the managed policy.
- Budget is COST, 5 USD, MONTHLY, two notifications at 100 percent mailing var.alert_email; outputs match; a bad alert_email fails validation.

### Out of scope, do not touch
No `terraform plan` or `apply`, no AWS credentials, no `git commit`, no changes under ~/Documents/accu-tracker, no scripts/, no docs/walkthroughs/README.md, no .gitkeep files, no copying scan-identity into this worktree.

## Implementation Notes

## Questions
