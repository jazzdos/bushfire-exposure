---
id: st-59bd
title: Provision the S3 bucket and CloudFront distribution with Terraform
type: chore
epic: st-074d
priority: P2
depends_on: []
touches: [infra/**, docs/walkthroughs/32-*]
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

## Implementation Notes

## Questions
