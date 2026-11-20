---
id: st-a4a6
title: Backfill the 2020-21 WA season from FIRMS SP
type: chore
epic: st-1380
priority: P1
complexity: hard
depends_on: [st-83f8]
touches: [docs/ops-log.md, docs/walkthroughs/27-backfill.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Launch a Dagster backfill of the 365 partitions from 2020-07-01 to 2021-06-30. The sensors in range are VIIRS S-NPP SP, VIIRS NOAA-20 SP and MODIS SP (Terra and Aqua); NOAA-21 SP starts 2023-03-01, so `sensors_for` leaves it out. That is 1095 FIRMS calls costing about 1825 transactions (365 days × (2 + 2 + 1), using the cost formula in epic E1), plus one availability call per UTC day. Run it under the S24a run queue limit of two concurrent runs, which keeps use far below 5000 transactions per 10 minutes. Read `/mapserver/mapkey_status/` before, during and after and record the peak. Monitor without interrupting other luminosity jobs. Record duration, call count, transactions and failures in the ops-log.

## Acceptance Criteria

- [ ] The backfill finishes with every partition succeeded; status and duration are in the ops-log entry.
- [ ] `core.hotspot_slice` has an SP row for every date in range for VIIRS S-NPP, NOAA-20 and MODIS, and no NOAA-21 row.
- [ ] The ops-log entry records the peak `mapkey_status` transaction count seen during the backfill.
- [ ] For the Postal Area containing the Wooroloo townsite (31.80 S, 116.31 E, found by spatial lookup), `buildings_exposed` at 1 km is above 0 on at least one UTC date from 2021-01-31 to 2021-02-06.
- [ ] Re-materializing three random partitions in range leaves mart checksums unchanged.
- [ ] `fire-exposure check` reports no blocking failure for any date in range.
- [ ] `docs/walkthroughs/27-backfill.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
