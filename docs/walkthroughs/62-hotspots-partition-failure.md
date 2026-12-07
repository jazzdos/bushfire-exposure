# 62 Daily hotspots failure for partition 2026-12-04

## What changed

The daily hotspots step failed for partition 2026-12-04 on three ticks in a row (2026-12-05, 2026-12-06 and 2026-12-07). The cause was two pairs of separate FIRMS detections in the NOAA20 body that share a `hotspot_id`. The loader used to refuse the whole body for that. It now keeps one row of each pair and counts the other. The fix is in this branch and is not shipped. Nothing was run on luminosity and nothing changed there.

- `src/fire_exposure/load/hotspots.py`: `validate_slice` resolves same-id rows with differing values. It keeps the higher `confidence_pct`, then the higher `frp`, then the first seen. Each discarded row is logged at WARNING with the id and the differing field names, and counted as `conflicts_resolved`. `SliceLoadResult` gains `conflicts_resolved`, and `DuplicateHotspotError` is removed.
- `src/fire_exposure/cli/hotspots.py`: the `loaded` run counts gain `conflicts_resolved`, and the echo line reads `(N duplicates collapsed, M conflicts resolved)`.
- `tests/test_load_hotspots.py`: the resolution rule, its order independence, the WARNING, and a reproduction with the four real rows. The reproduction fails with `DuplicateHotspotError` before the fix and passes after.
- `docs/ops-log.md`: the entry `2026-12-07 Daily hotspots failure for partition 2026-12-04` with the three failed runs, the error, the root cause, the repair path and the approvals.
- `docs/walkthroughs/62-hotspots-partition-failure.md`: this file.
- `docs/walkthroughs/10-slice-replace.md`: one sentence at the end of the duplicates answer pointing here.
- `tests/test_hotspots_partition_failure_records.py`: pins the ops-log entry, this file and the pointer.

## Why

- **Root cause.** The body `VIIRS_NOAA20_NRT_2026-12-04.csv` holds two pairs of separate N20 detections at 16:28Z, at lat -19.5337 lon 123.60883 and at lat -19.52851 lon 123.61006. Each pair has the same id, because the id is the sha1 of longitude and latitude at 5 dp, the UTC minute, the instrument and the satellite. Within a pair `frp`, `bright_ti4` and `bright_ti5` differ and scan, track, confidence, version and daynight are equal. Rule 5 of the loader re-run rules in `src/fire_exposure/load/hotspots.py` refused a body with such rows, so the load raised `DuplicateHotspotError`, `core.hotspot_slice` got no 2026-12-04 slice for any sensor, and there is no 2026-12-04 exposure. A scan of all 1398 landed FIRMS files found this in this one file only.
- **The refusal was right but too wide.** It stopped ambiguous data, which is deliberate. But exposure filters on confidence class and position, not on FRP or brightness, so either row of a pair gives the same exposure. One ambiguous pair should not remove a whole day.
- **The rule.** Keep the higher `confidence_pct`, then the higher `frp`, then the first seen. Higher confidence keeps the detection the sensor is surer of. FRP then keeps the stronger fire. First seen only breaks a full tie.
- **Rejected: keep refusing.** It leaves 2026-12-04 unloaded and fails the daily run for as long as the file is in the lookback window.
- **Rejected: drop both rows.** It loses a real detection from the exposure count for no gain.
- **Rejected: widen the id to include `frp` and the brightness.** It would change every stored id, break id stability across reloads, and break the pinned id tests. The two detections are also the same place and minute, and the id is meant to say so.
- **Rejected: always keep the first seen.** The result would depend on the order of lines in the file, so the same data could load differently.
- **Visibility.** The WARNING and `conflicts_resolved` keep the discard visible in the logs, the run counts and the CLI line.

## How to check

The db tests need the test server, so run `scripts/db-up` first.

```
scripts/db-up
uv run pytest -q tests/test_load_hotspots.py tests/test_hotspots_partition_failure_records.py
```

Expected: every test passes, with no failures.

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected: the whole suite passes, ruff reports all checks passed and all files formatted, and mypy reports no issues.

```
scripts/scan-identity; echo rc=$?
```

Expected: `rc=0` with no findings listed.

One read-only check on luminosity counts the slices for 2026-12-04 through the PostGIS container, found by compose labels. It prints the number of sensors that have a slice:

```
ssh luminosity "docker exec -e PGOPTIONS=-cdefault_transaction_read_only=on \$(docker ps -q --filter label=com.docker.compose.project=fire-exposure --filter label=com.docker.compose.service=postgis) psql -U postgres -d exposure -Atc \"select count(*) from core.hotspot_slice where utc_date = '2026-12-04'\""
```

Expected before the fix is shipped and a later tick has run: `0`. Expected after the repair, with one slice per sensor: `3`.

## Likely questions

- **Why not shorten the check to warn only?** A warning with no rule would still need a choice of row, because the primary key is `hotspot_id`. The rule makes the choice explicit, order independent and counted.
- **Does this lose a detection?** One row of each affected pair is not stored, so yes, by one row per conflict. In this file that is two rows of 2468 data lines. The position and the confidence class are used for exposure, and the pair shares the position, so the exposure is the same. The discarded row is still in the raw file under `raw/firms_viirs_noaa20_nrt/`.
- **Why confidence and then FRP?** Confidence is the sensor's own quality statement, so it comes first. FRP is the next signal that is a property of the detection. The first seen only decides a tie in both, and the kept row takes the first-seen position in the output.
- **What happens to 2026-12-04?** It stays unloaded until the fix is shipped and a daily tick covers it again. Each daily tick covers the five days before the tick date. The 2026-12-08 tick covers 2026-12-03 to 2026-12-07 and the 2026-12-09 tick covers 2026-12-04 to 2026-12-08, so either retries it. The 2026-12-10 tick is the first that does not. Shipped today, the 2026-12-08 tick repairs it. Shipped on 2026-12-08, that tick fails once more the same way and the 2026-12-09 tick repairs it. There is no manual single-partition run.
- **Would an alert have shown it?** The `run_failure_alert` sensor in `src/fire_exposure/orchestration/alerts.py` posts one Discord message per failed run for every job. Whether the three messages were delivered was not checked in this story.
- **What must Jarrod approve?** The resolution rule, which replaces the refusal in rule 5 of the loader re-run rules in `src/fire_exposure/load/hotspots.py`. He chose it on 2026-12-07. He also approved shipping main once as soon as this story merges, with `deploy/ship.sh` inside 04:30Z to 15:00Z and with no run in progress. The ship and the check that 2026-12-04 loaded are a follow-up story. See `docs/ops-log.md` for the readings and `docs/walkthroughs/10-slice-replace.md` for the original rule.
