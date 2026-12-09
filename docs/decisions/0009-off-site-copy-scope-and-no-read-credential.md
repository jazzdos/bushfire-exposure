# 0009 The off-site copy covers raw FIRMS files and the newest dump, never deletes, and has no read credential

Status: accepted, 2026-12-08.

## Context

Two kinds of data cannot be rebuilt from public sources. The raw near-real-time
(NRT) FIRMS files cannot be fetched again once FIRMS replaces them.
`mart.exposure_history` keeps what was reported on each day, which cannot be
rebuilt from the later final data, and the nightly dump carries it. Everything
else rebuilds from public sources
([walkthrough 37](../walkthroughs/37-offsite.md)).

The nightly dumps are described in [walkthrough 26](../walkthroughs/26-backups.md).
They sit on luminosity, so a loss of the machine would lose them too.

## Decision

A weekly `fire-exposure offsite-sync` copies these files to the private
versioned bucket:

- every file under the `firms_*` raw datasets, both NRT and standard
  processing (SP);
- the newest nightly dump and its `.counts` sidecar.

The key is the file's path relative to the data root. Presence is checked by
key only: a key already in the bucket is skipped without comparing contents.
The command has no delete call. The timer in
`deploy/systemd/fire-exposure-offsite.timer` fires `Sun *-*-* 05:11:00 UTC`.

The backup uploader key can only put and list: `infra/iam.tf` allows
`s3:PutObject` and `s3:ListBucket` and the policy was not widened. The system
therefore holds no credential of its own that can read the bucket.

The restore read path was decided by Jarrod on 2026-12-09 (option A, recorded
on the board in story st-191c). A restore reads the bucket with the existing
operator AWS profile on lux, as a one-off. It uses no new key and no policy
change. The rejected alternatives were a read-only policy and key added by
hand, and a size-only comparison of a bucket listing. Walkthrough 37 and the
[ops log](../ops-log.md#2026-12-08-off-site-sync-added-not-yet-shipped) list
the options.

As of the 2026-12-08 ops-log entry, no restore from the bucket had been recorded.

## Consequences

- As of the [ops log](../ops-log.md#2026-12-08-off-site-sync-added-not-yet-shipped)
  entry of 2026-12-08, the sync had been added to the code but not shipped.
  Story st-191c ships it, installs the weekly timer on luminosity and records
  the first copy and a restore check. Once it runs weekly, a copy loses at most
  a week of new files in a total loss of the machine.
- Versioning and the 90 day noncurrent expiry rule in `infra/s3.tf` bound the
  cost of old versions. The local prune of old dumps never touches the bucket.
- A leaked uploader key cannot read or delete, but it can overwrite the
  current version of a key. Versioning keeps the previous version for 90 days.
  Because presence is checked by key only, the sync would not repair an
  overwritten object. Whether to add Object Lock or a longer retention is an
  open question for Jarrod.
- A restore needs an operator session on lux. There is no unattended restore
  path.
- The bucket name and region are literals in `deploy/compose.yaml`, not vault
  references. A reference to a missing field would make `op run` fail for the
  whole stack and for the alert unit.
