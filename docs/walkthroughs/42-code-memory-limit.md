# 42 Code container memory limit

## What changed

- `deploy/compose.yaml`: the `code` service `mem_limit` goes from `4g` to `6g`. `cpus` is unchanged at 1.5.
- `tests/test_deploy_config.py`: the `code` row of the resource-limit parametrisation goes from `("code", "4g", 1.5)` to `("code", "6g", 1.5)`.
- `docs/ops-log.md`: a new section, `2026-11-22 Code container memory measurement`, with the method, the figures, the choice of limit, the host memory available and the limit change.
- **Not yet live.** The running container still has the old 4 GiB limit. The new limit takes effect when main is shipped with `deploy/ship.sh`, which the orchestrator does after this story is merged. Nothing was shipped as part of this story.

## Why

- st-83f8's first full WA load saw `docker stats` read 3980.3 MiB of the 4 GiB limit (97.2%) for the code container during `osmium extract --strategy=smart`. `docker stats` mixes anonymous memory with page cache, so that figure does not say how much memory osmium needs. The cgroup `memory.events` showed 682 `max` events and no OOM kill.
- The rule from st-83f8 is that a service peaking above 80% of its limit gets a story to raise it. This story measured the anonymous figure for both osmium commands that `fire-exposure ref fetch-osm` runs, against the existing 977.0 MB Australia extract.
- Measured anonymous peaks (MiB, from the ops-log):
  - **Extract, resident anon:** 3976.0. This was bounded by the old 4 GiB limit, because the kernel was reclaiming page cache and swapping.
  - **Extract, anon plus swap:** 4140.2. This is the anonymous demand and the deciding figure. For context, osmium's own `-v` peak is 4177 MBytes. That is osmium's peak virtual size (`VmPeak`), which is a different quantity and only the same order of magnitude.
  - **Filter, anon plus swap:** 2353.8, so the extract sets the limit.
- The new limit is the smallest whole-gigabyte value that keeps the anonymous peak at or under 80%:
  - 5g (5120 MiB): 4140.2 MiB is 80.9%, which is over 80%. The `VmPeak` figure of 4177 MBytes (81.6%) is consistent with that but is not the deciding figure.
  - 6g (6144 MiB): 4140.2 MiB is 67.4%, which is under 80%. The `VmPeak` figure is 68.0%.
- **Host headroom.** luminosity had 10425 MiB of memory available when the limit was chosen (15769 MiB total). The stack's limits become 6g, 2g, 512m and 512m, 9 GiB in total, and limits are caps rather than steady use.
- Rejected:
  - Leaving 4g because page cache is reclaimable. The anonymous demand alone (4140.2 MiB) is above 4096 MiB, so the extract was running with reclaim and swap, not with spare room.
  - 5g, because the resident anon figure that fits it (77.7%) was squeezed by the old limit; counting the swapped anon puts it at 80.9%.
  - A much higher limit, because the rule does not need one and the host would have less headroom for the other services.

## How to check

```
uv run pytest tests/test_deploy_config.py -q
```

Expected: all tests in the file pass, including the `code` row at `6g` and 1.5 cpus.

```
grep -n 'mem_limit' deploy/compose.yaml
```

Expected: one line per service, with the `code` service at `6g`.

Read the `2026-11-22 Code container memory measurement` section in `docs/ops-log.md` and confirm the figures above.

After the orchestrator has shipped main, on luminosity:

```
ssh luminosity 'docker inspect fire-exposure-code-1 --format "{{.HostConfig.Memory}}"'
```

Expected: `6442450944` (6 GiB in bytes).

```
ssh luminosity 'docker exec fire-exposure-code-1 cat /sys/fs/cgroup/memory.max /sys/fs/cgroup/memory.events'
```

Expected: `memory.max` prints `6442450944`, and `memory.events` shows `oom_kill 0`.

## Likely questions

- **Why was no standards patch written?** The standards repo's `inventory/luminosity.md` and `inventory/projects.md` do not record the code container's memory limit, so there is nothing to change there and no file in `docs/handoffs/`.
- **Why do the measurement and the ship happen separately?** `deploy/ship.sh` ships only commits on main, so it runs after this story is merged. The measurement ran earlier against the live container and the existing extract.
- **Why anon and not `docker stats`?** `docker stats` subtracts only inactive file cache, so active page cache from reading the extract is still counted, and that cache is reclaimable. Anonymous memory is what osmium holds and the kernel cannot drop, so it is the figure the 80% rule should use.
- **Did the measurement touch the raw tree or the existing extract files?** No. It read the existing extract and wrote to a scratch directory under `interim/osm_buildings`, which was removed afterwards. Nothing under the raw tree was written, and the 3 existing items in `interim/osm_buildings` were unchanged.
- **Did `oom_kill` stay 0?** Yes. It was 0 before and 0 after both commands. `max` rose from 682 to 3106 and `sock_throttled` from 0 to 10, which shows the 4 GiB limit was reached and reclaim engaged without a kill.
- **What happens if the next extract is bigger than 977 MB?** The peak scales with the extract. The 80% rule is the trigger to revisit: a new measurement and a new story if the anonymous peak goes above 80% of 6144 MiB (4915 MiB).
- **What does osmium `-v` measure?** Its "Peak memory used" line is libosmium's peak virtual size (`VmPeak`) for that one process. It is not resident or anonymous memory, and it excludes nothing the process mapped, so it is an upper bound for osmium alone. The cgroup anon plus swap figure also includes about 207 MiB of idle Dagster baseline, and osmium's own `VmHWM` was 3899.3 MiB. The two figures are the same order of magnitude but do not match, and the 6g choice rests on 4140.2 MiB.
