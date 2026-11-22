---
id: st-8518
title: Raise the code container memory limit for the OSM fetch
type: chore
priority: P2
depends_on: []
discovered_from: st-83f8
touches: [deploy/compose.yaml, docs/ops-log.md, docs/walkthroughs/42-code-memory-limit.md, tests/test_deploy_config.py]
exclusive: false
created: 2026-11-22
updated: 2026-11-22
---

## Description

During ref fetch-osm on luminosity (story st-83f8, 2026-11-22, Australia extract australia-261121.osm.pbf, 977.0 MB), docker stats for fire-exposure-code-1 read 3980.3 MiB of its 4 GiB mem_limit (97.2%) at 07:16:53Z, in the osmium extract step (--strategy=smart, WA bbox) of src/fire_exposure/sources/osm.py. It stayed between 2174 and 3395 MiB through the clip and dropped to about 54 MiB once the fetch ended. The cgroup v2 counters read afterwards: memory.peak 4294967296 (exactly the limit), memory.events max 682, oom 0, oom_kill 0. So the cgroup reached its limit and the kernel reclaimed memory 682 times without an OOM kill. docker stats subtracts only inactive_file, so the figure mixes anonymous memory with active page cache from osmium reading the extract; the split at the peak was not captured. The st-83f8 spec says a service that peaks above 80% of its mem_limit gets a story to raise it. The host had about 15.4 GiB of RAM and about 10 GiB available at filing. Out of scope for st-83f8, which is a live-load story that changes no deploy config. The next OSM fetch (osm_monthly or a manual refresh) is the next time this matters.

## Acceptance Criteria

- [ ] The anonymous memory peak of the two osmium commands that ref fetch-osm runs (extract --strategy=smart on the WA bbox
- [ ] then tags-filter) is measured on luminosity against the current Australia extract
- [ ] separately from page cache (for example the anon field of the code container's cgroup memory.stat sampled every second
- [ ] or the max RSS that GNU time reports for each command)
- [ ] without writing anything under the raw landing tree; the figures and the method are recorded in docs/ops-log.md.
- [ ] deploy/compose.yaml sets the code service mem_limit so the measured anonymous peak is at most 80% of it
- [ ] and tests/test_deploy_config.py asserts the new value.
- [ ] The ops-log entry records the new limit and the luminosity memory available when it was set
- [ ] and the change is shipped with deploy/ship.sh; memory.events oom_kill for the code container stays 0 through the measurement.

## Implementation Plan

## Verified in the story worktree

- `deploy/compose.yaml` code service: `mem_limit: 4g`, `cpus: 1.5` (line 90). Other limits: postgis 2g, webserver 512m, daemon 512m.
- `tests/test_deploy_config.py` lines 105-119: parametrised `test_compose_service_has_memory_and_cpu_limits`, with `("code", "4g", 1.5)`.
- `src/fire_exposure/sources/osm.py` `clip_and_filter`: `osmium extract --bbox=<west>,<south>,<east>,<north> --strategy=smart --overwrite -o <clipped> <source>`, then `osmium tags-filter --overwrite -o <filtered> <clipped> nwr/building!=no`. The bbox string is built as `f"{west!r},{south!r},{east!r},{north!r}"`, and the WA values in `src/fire_exposure/areas.toml` are west 112.5, south -35.5, east 129.1, north -13.5, so the argument is `--bbox=112.5,-35.5,129.1,-13.5`.
- No other file records the 4g value (grep of deploy/, docs/, tests/, README.md). The standards repo's `inventory/luminosity.md` and `inventory/projects.md` do not record the code container memory limit (they mention only the mem-alert timer). So no `docs/handoffs/` patch is needed; the walkthrough says so.
- `docs/ops-log.md` has two entries ("2026-11-22 First deploy to luminosity", "2026-11-22 Nightly backups and restore test"). Walkthroughs 40 and 41 exist and 42 is free, so the new file is `docs/walkthroughs/42-code-memory-limit.md`.
- The AGENTS.md rule about not committing to the standards repo is respected by omission: nothing in the standards repo changes.

## Steps

1. Measure on luminosity (task t1). Run both osmium commands one at a time inside the running code container against the existing Australia extract, writing only to a new scratch directory under `/mnt/data/fire-exposure/interim/osm_buildings/`. Capture, per command: osmium `-v` peak memory, VmHWM/VmRSS of the osmium process sampled from /proc every second, the container cgroup `anon` and `file` fields from memory.stat sampled every second, and the Python `resource.getrusage(RUSAGE_CHILDREN).ru_maxrss` of a wrapper that runs the command. Record memory.events (oom_kill) before and after. Remove only the scratch directory. Add the measurement and the chosen limit to `docs/ops-log.md`.
2. Change the test first (task t2). Edit the `code` row of the parametrised test to the new limit, run `uv run pytest tests/test_deploy_config.py -q` and see that case fail on `4g`, then edit `deploy/compose.yaml` and see it pass. The test proves the compose code service limit is exactly the value the ops-log justifies, and that cpus stays 1.5.
3. Finish the ops-log entry with the new limit, the luminosity memory available when it was chosen, and the statement that the limit takes effect when main is next shipped with `deploy/ship.sh` (task t2).
4. Write `docs/walkthroughs/42-code-memory-limit.md` (task t3).
5. Run the identity scan and ruff (task t3). The orchestrator commits, ships main with `deploy/ship.sh` after `story done`, checks the live limit with docker inspect, and records the result in a story note. Build-flow tasks never run `ship.sh`, `docker compose up/down`, or change the live container limits.

## What each test proves

- `tests/test_deploy_config.py::test_compose_service_has_memory_and_cpu_limits[code]`: the compose file sets the code mem_limit to the new value and cpus 1.5. The other three cases prove the other limits did not change.

## Implementation Notes

- 2026-11-22T09:14:36.267Z: Shipped main b3abdb7 to luminosity with deploy/ship.sh on 2026-11-22 (exit 0, no migrations to apply). docker inspect: fire-exposure-code-1 HostConfig.Memory 6442450944 (6g), NanoCpus 1500000000, image fire-exposure:b3abdb7...; postgis 2g, webserver and daemon 512m unchanged. In the recreated container memory.max reads 6442450944 and memory.events oom_kill 0 (all counters 0). All 4 containers up, postgis and code healthy. free -m: 10188 MiB available after the ship.

## Questions
