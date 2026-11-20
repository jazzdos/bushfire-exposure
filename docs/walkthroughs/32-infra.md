# Walkthrough 32: S3 and CloudFront Terraform

## What changed

This story adds the `infra/` directory: a Terraform root that hosts the public site and its data, plus a small bootstrap config for the state bucket. The files and what each adds:

- `infra/.gitignore` ignores `.terraform/`, state files, plan files and `*.tfvars`.
- `infra/versions.tf` pins Terraform to 1.15 or later and the AWS provider to exactly 5.100.0, sets the `ap-southeast-2` provider with the `fire-exposure-tf` profile, and configures the S3 state backend (`jazzdos-fire-exposure-tfstate`, key `fire-exposure/terraform.tfstate`, native lock file, encrypted).
- `infra/variables.tf` defines `site_bucket_name`, `backup_bucket_name` and `alert_email`. The first two have defaults; `alert_email` has no default and is validated to look like an address.
- `infra/s3.tf` adds the private site bucket with all four public access blocks and a bucket policy that lets only this CloudFront distribution read objects. It also adds the private backup bucket: public access blocked, versioning on, SSE-S3 encryption, and a lifecycle rule that expires noncurrent versions after 90 days (and aborts incomplete multipart uploads after 7 days).
- `infra/cloudfront.tf` adds an Origin Access Control and one distribution. Viewers are redirected to HTTPS and `index.html` is the default root object. `/status.json` and `/data/exposure_latest.*` use a custom cache policy with a 60 second default and 300 second maximum TTL. Everything else uses the AWS managed CachingOptimized policy.
- `infra/iam.tf` adds two IAM users with inline policies and no access keys. The site uploader (`fire-exposure-site-uploader`) may `s3:PutObject` and `s3:DeleteObject` on site objects, `s3:ListBucket` on the site bucket, and `cloudfront:CreateInvalidation` on the distribution. The backup uploader (`fire-exposure-backup-uploader`) may only `s3:PutObject` on backup objects and `s3:ListBucket` on the backup bucket. It has no delete.
- `infra/budget.tf` adds a US$5 monthly cost budget that emails the address from `TF_VAR_alert_email` when actual or forecast spend passes 100 percent.
- `infra/outputs.tf` exposes `site_bucket`, `backup_bucket`, `distribution_id` and `distribution_domain`.
- `infra/tests/access.tftest.hcl` and `infra/tests/publishing.tftest.hcl` hold seven mock-provider plan tests covering the bucket policy, both uploader policies, the backup bucket settings, the budget, outputs, the email validation, and the CloudFront behaviours and cache policies.
- `infra/.terraform.lock.hcl` pins the AWS provider hashes.
- `infra/bootstrap/` is a separate config with local state that creates the state bucket (versioned, public access blocked, SSE-S3). It has `versions.tf`, `variables.tf`, `main.tf`, `outputs.tf`, one test in `tests/state_bucket.tftest.hcl`, and its own `.terraform.lock.hcl`.

Provenance: this is adapted from `~/Documents/accu-tracker/infra` at commit b576c85. These parts were dropped: the basic-auth CloudFront function, the second data bucket, the GitHub OIDC provider and deploy role, and the manifest behaviour. This site is public under the ODbL and publishes from luminosity with an uploader key, not from GitHub Actions, so none of them apply.

This story ran only `init -backend=false`, `validate`, `fmt` and mock-provider tests. `plan` and `apply` are human step H4.

The committed lock files lock three platforms (`darwin_arm64`, `linux_amd64`, `linux_arm64`) because luminosity's CPU architecture is not recorded. They keep the `h1:` hashes and omit the optional `zh:` hashes, because the project's 12-digit account-id scan would otherwise match inside a `zh:` hash.

## Why

- HTTPS redirect rather than https-only: an http request is redirected, not refused. Both settings mean viewers never get plain HTTP content.
- One bucket with a `data/` prefix instead of two: the publishing step (S33) syncs a single tree.
- Short cache on `status.json` and the latest export: if an invalidation fails, the stale copy ages out within five minutes.
- Separate uploader users with inline policies: a leaked site key cannot touch backups, and a leaked backup key cannot delete them.
- No access keys in Terraform: the secret would be stored in state. H4 creates them by hand and stores them in the luminosity 1Password vault.
- Versioning plus noncurrent expiry gives 90 days to notice a bad overwrite in the backup bucket.
- The alert address is a variable with no default, so no personal address is tracked in the repo.
- Mock provider tests need no AWS credentials, so they run in any worker session.
- Lock files are checked with `-lockfile=readonly`: once the `zh:` lines are stripped, a plain `init` would write them back, and the read-only flag makes Terraform verify the installed provider against the kept `h1:` hashes instead.

## How to check

Run from the repository root.

```text
terraform fmt -check -recursive infra
```

Expected: no output, exit 0.

```text
terraform -chdir=infra init -backend=false -lockfile=readonly
terraform -chdir=infra validate
```

Expected from `validate`: `Success! The configuration is valid.` The read-only lock flag stops `init` from writing `zh:` hashes back into the lock file.

```text
terraform -chdir=infra test
```

Expected summary line: `Success! 7 passed, 0 failed.`

```text
terraform -chdir=infra/bootstrap init -backend=false -lockfile=readonly
terraform -chdir=infra/bootstrap test
```

Expected summary line: `Success! 1 passed, 0 failed.`

```text
git check-ignore infra/terraform.tfstate infra/x.tfplan infra/x.tfvars
```

Expected: the three paths are printed.

```text
git grep -nE '[0-9]{12}' -- infra
```

Expected: no output.

The identity scan script (`scripts/scan-identity`) arrives with story st-a950 (S02) and is not on this branch yet. Once st-a950 is merged, run:

```text
scripts/scan-identity
```

Until then, run the st-a950 copy from the repo root:

```text
git show story/st-a950:scripts/scan-identity | bash
```

Expected: exit 0.

### Human step H4 handoff

Do these in order, from a shell where the `fire-exposure-tf` AWS profile works.

1. Set the alert address in the shell: `export TF_VAR_alert_email=...`.
2. In `infra/bootstrap`, run `terraform init -lockfile=readonly`, then `plan` and `apply` with the `fire-exposure-tf` profile. This creates the state bucket.
3. In `infra`, run `terraform init -lockfile=readonly` (this time with the real backend), then `plan` and `apply`. The flag is used so `init` does not write `zh:` hashes into the lock file.
4. Create the two access keys by hand, in the console or with `aws iam create-access-key --user-name fire-exposure-site-uploader` and `aws iam create-access-key --user-name fire-exposure-backup-uploader`.
5. Store both keys in the luminosity 1Password vault.
6. Write the bucket names and the distribution domain (from `terraform output`) to the ops-log and the standards inventory.

If S3 reports a bucket name is taken, change the variable default. For the state bucket, change both `infra/versions.tf` and `infra/bootstrap/variables.tf` so they match.

## Likely questions

**Why is the site bucket not public?**
CloudFront reads it through Origin Access Control, and the bucket policy allows only this distribution's ARN. Direct S3 URLs are refused, so all traffic goes through HTTPS and the cache policies.

**Why does the site uploader need `s3:ListBucket`?**
S33 deletes stale objects from the site bucket, and it must list the bucket to find them.

**Why can the backup uploader not delete, and how does retention work then?**
A compromised luminosity must not be able to erase the off-site copy. Retention comes from the bucket lifecycle rule: versioning keeps overwritten objects as noncurrent versions, and those expire after 90 days.

**Why no `plan` or `apply` in this story?**
They need AWS credentials, which stay out of worker sessions. The story checks the configuration with `validate` and mock-provider tests, and H4 does the real run.

**Why is the state bucket separate from the stack?**
The stack's backend needs the bucket to exist before `init`, so the stack cannot create it. The bootstrap config uses local state to create it once.

**Does the budget stop spending?**
No. It only emails when actual or forecast cost passes US$5 in a month. It does not cap or shut anything off.
