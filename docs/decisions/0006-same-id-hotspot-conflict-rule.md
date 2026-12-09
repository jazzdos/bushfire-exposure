# 0006 Same-id hotspot conflicts are resolved by confidence, then FRP, then first seen

Status: accepted, 2026-12-07.

## Context

`hotspot_id` is the sha1 of longitude and latitude (5 dp), the UTC minute, the
instrument and the satellite. The loader refused a whole body when two rows
shared an id with differing values (rule 5 in `validate_slice`,
`src/fire_exposure/load/hotspots.py`).

`VIIRS_NOAA20_NRT_2026-12-04.csv` holds two pairs of separate N20 detections at
16:28Z that share ids, with differing `frp`, `bright_ti4` and `bright_ti5`. The
loader raised `DuplicateHotspotError` for the body, so the daily hotspots step
failed for partition 2026-12-04 on the 2026-12-05, 2026-12-06 and 2026-12-07
ticks, and no slice for any sensor loaded for that date
([walkthrough 62](../walkthroughs/62-hotspots-partition-failure.md),
[ops log](../ops-log.md#2026-12-07-daily-hotspots-failure-for-partition-2026-12-04)).
A scan of all 1398 landed FIRMS files found conflicting ids in that one file
only.

Exposure filters on confidence class and position, not on FRP or brightness, so
either row of a pair gives the same exposure.

## Decision

Identical duplicate rows collapse. For rows with one id and differing values,
keep the row with the higher `confidence_pct`, then the higher `frp`, then the
first seen. Log each discarded row at WARNING with the id and the names of the
differing fields, and count the discarded rows as `conflicts_resolved` in the
loaded run counts and in the CLI line. Jarrod chose this rule on 2026-12-07.

Rejected alternatives, from walkthrough 62:

- Keep refusing. It leaves 2026-12-04 unloaded and fails the daily run while
  the file is in the lookback window.
- Drop both rows. It loses a real detection for no gain.
- Widen the id with `frp` and the brightness values. It changes every stored id
  and breaks id stability across reloads.
- Always keep the first seen. The result depends on the order of lines in the
  file.

## Consequences

- `DuplicateHotspotError` no longer exists.
- The fix shipped on 2026-12-07. The 2026-12-08 tick loaded 2026-12-04 with
  `conflicts_resolved` 2 (both VIIRS_NOAA20) and 94 `mart.exposure_daily` rows
  ([walkthrough 63](../walkthroughs/63-hotspots-fix-shipped.md),
  [ops log](../ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded)).
- The WARNING lines are in the code container log. They are not in the Dagster
  event log or the compute log of the run.
- A body that is ambiguous in a way that changes exposure, with differing
  positions, cannot arise, because position is part of the id.
- A discarded row is visible only through the counts and the logs, and the raw
  file keeps it. A rise in `conflicts_resolved` is the signal to look at.
