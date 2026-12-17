# 83 db-up restart

## What changed

- `scripts/db-up` now checks, while it waits for PostgreSQL, whether the container is still running. If it has exited, the script starts it again once and keeps waiting. If it exits a second time, the script stops at once with a non-zero exit and prints the container exit code and the last 20 log lines to stderr.
- The header comment of `scripts/db-up` is corrected: the amd64 image runs under Rosetta when it is available and under QEMU otherwise.
- `tests/test_db_up.py` runs the script against stub `colima`, `docker` and `sleep` programs. It covers a ready container, one restart that recovers, a second exit, the header comment and the sections of this file.
- This file.
- The container's `docker run` flags, the image, the port, the container name and the `colima start` line are unchanged.

## Why

On 2026-12-17 at 07:29 AWST on lux, `db-up` ran straight after `colima start`. The container exited with code 139 within a second and wrote no log line. `db-up` then polled the dead container for the full 120 s and reported only "not ready after 120s".

A plain `docker start` a few minutes later worked, and so did a fresh container with the same flags. The crash is intermittent and its cause was not found. One restart is allowed for that reason. A second exit is treated as not transient and stops the script at once, with the evidence needed to look into it.

lux has no Rosetta 2, so the image runs under QEMU there, although `colima.yaml` has `rosetta: true`. The old header comment said Rosetta.

## How to check

```sh
uv run pytest -q tests/test_db_up.py
scripts/scan-identity
```

The tests pass and `scripts/scan-identity` prints nothing. The tests use stub programs on `PATH`, so they never touch the real Docker daemon or the running test database container.

## Likely questions

- Why only one restart? A container that exits twice in a row is not behaving like the one-off crash seen on 2026-12-17. Further restarts would hide a real fault, and the exit code and log lines are more useful than a longer wait.
- Why is the cause of the 139 not fixed here? It happened once, left no log line, and did not recur on a plain start or a fresh container. There is nothing to reproduce yet. The restart covers the symptom, and the second-exit output records the evidence if it comes back.
- Why is `--vz-rosetta` still passed to `colima start`? It is harmless on a host without Rosetta 2 and gives Rosetta on a host that has it. Changing the `colima start` line is outside this story.
- Is CI parsing of the `IMAGE` line affected? No. The `IMAGE="..."` line is unchanged and still on one line.
