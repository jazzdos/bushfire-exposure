---
id: st-7a3d
title: Make scripts/db-up detect a test container that exits at start
type: bug
priority: P3
depends_on: []
discovered_from: st-191c
touches: [docs/walkthroughs/83-db-up-restart.md, scripts/db-up, tests/test_db_up.py]
exclusive: false
created: 2026-12-16
updated: 2026-12-17
---

## Description

On 2026-12-17 at 07:29 AWST on lux, scripts/db-up ran straight after colima start. docker start fire-exposure-testdb succeeded, but the container exited with code 139 (segmentation fault) within a second and wrote no log line. db-up then polled pg_isready for the full 120 s against a container that had already exited, and reported only "not ready after 120s". A plain docker start a few minutes later worked first time, and so did a fresh container with the same flags, so the crash is intermittent and its cause was not found.

The comment in scripts/db-up is also out of date. It says the amd64 image runs under Rosetta. On lux the host has no Rosetta 2 (arch -x86_64 fails), no rosetta entry is registered in the Colima VM, and the VM boots of 2026-12-06 and 2026-12-08 installed the QEMU handler as well, so the image runs under QEMU although colima.yaml has rosetta: true.

Out of scope for st-191c, which ships no code. Found while preparing its test gates.

## Acceptance Criteria

- [ ] While waiting
- [ ] scripts/db-up checks whether the container is still running; if it has exited it starts it again once and continues waiting
- [ ] If the container exits a second time scripts/db-up stops at once with a non-zero exit and prints the container exit code and its last log lines
- [ ] The scripts/db-up header comment states that the image runs under Rosetta when it is available and under QEMU otherwise
- [ ] A test covers the restart-once path and the second-exit path with a stubbed docker command
- [ ] docs/walkthroughs has a file for this story with the four H2 headings; the test gate and the lint gate pass

## Implementation Plan

## Verified against the worktree (.worktrees/st-7a3d, at 1422269)

- `scripts/db-up` exists (executable bash). Its header says "it runs under Rosetta (--vz-rosetta)". The `IMAGE="..."` line must stay literal on one line, because `tests/test_ci_config.py::test_service_image_matches_db_up` and `tests/test_deploy_config.py::_db_up_image` parse it with `^IMAGE="([^"]+)"$`.
- The wait loop is `for _ in $(seq 1 120)` over `docker exec "$NAME" pg_isready ...` and never checks whether the container is still running. This is the defect.
- Highest walkthrough on main is `docs/walkthroughs/82-offsite-shipped.md`, so this story uses `83-db-up-restart.md`. Walkthroughs use the H2 headings What changed, Why, How to check, Likely questions.
- `tests/test_backup_prune.py` and `tests/test_scan_history.py` already run bash scripts with stub programs on PATH (`subprocess.run` with `PATH=<stubdir>:/usr/bin:/bin`). The new test copies that pattern. There is no existing test for `scripts/db-up`.
- The container flags, image and port must not change. README line 134 ("starts it with the vz VM type and Rosetta") describes the `--vz-rosetta` flag and stays accurate, so leave it.

## Steps

1. **Test first: `tests/test_db_up.py` (new).** The tests run `scripts/db-up` with `bash` and a temporary stub directory first on PATH. The stubs are:
   - `colima`: exits 0, so `colima status` succeeds and nothing is started.
   - `sleep`: exits 0 immediately, so the 120-iteration loop is instant.
   - `docker`: a bash script that keeps state in files under `$STUB_STATE`. It logs every invocation (`$*`) to `$STUB_STATE/calls`. Its subcommands:
     - `ps -q ...` prints `abc123` only when the state file `running` holds `1`.
     - `ps -aq ...` always prints `abc123` (the container exists).
     - `start NAME` increments the `starts` counter. In the "crash" modes it sets `running` to 0 and `exitcode` to 139. In the "recovers" mode, the first start sets `running` to 0 and the second sets it to 1.
     - `exec NAME pg_isready ...` exits 0 only if `running` is 1, otherwise exits 2.
     - `inspect -f '{{.State.Running}}' NAME` prints `true` or `false`.
     - `inspect -f '{{.State.ExitCode}}' NAME` prints the `exitcode` file.
     - `logs --tail N NAME` prints two fixed lines, "stub log line 1" and "stub log line 2".
     - Any other call exits 1 with a message, so a surprise docker call fails the test.

   The tests:
   - `test_ready_container_exits_zero_without_restart`: `running=1`, so `exec` succeeds. Asserts exit 0 and `starts` is 0. This proves the new check does not disturb the normal path.
   - `test_exited_container_is_started_again_once_and_waiting_continues`: container stopped, first start crashes, second start works. Asserts exit 0, exactly 2 `docker start` calls, and a stderr/stdout notice that the container exited and was restarted. This proves AC "starts it again once and continues waiting".
   - `test_second_exit_stops_at_once_with_exit_code_and_logs`: every start crashes with exit code 139. Asserts a non-zero return, exactly 2 `docker start` calls (no third), stderr contains `139` and both stub log lines, and the message does not contain "not ready after 120s". This proves the second-exit path. Because `sleep` is stubbed, a failure to stop at once shows up as a wrong call count or a timeout rather than a 120 s wait. Set `timeout=30` on `subprocess.run`.
   - `test_header_comment_states_rosetta_when_available_else_qemu`: reads `scripts/db-up` and asserts the header comment (lines starting with `#` before `set -euo pipefail`) mentions both "Rosetta" and "QEMU" and no longer says the image simply runs under Rosetta. Match on the words "when it is available" and "QEMU" in the same comment block.
   - `test_walkthrough_83_has_the_four_h2_headings`: asserts `docs/walkthroughs/83-db-up-restart.md` exists and its `## ` lines, in order, are What changed, Why, How to check, Likely questions.

   Run `uv run pytest -q tests/test_db_up.py` and confirm the first four tests fail (RED) before the script change.

2. **Edit `scripts/db-up` (GREEN).**
   - Header comment: replace the Rosetta sentence with text such as "The image is published for linux/amd64 only. It runs under Rosetta when the host has it and under QEMU otherwise (colima.yaml may say rosetta: true on a host that has no Rosetta 2, and then QEMU is used). PostgreSQL 17 is pinned because 18 images move the data directory." Add a line describing the wait loop: "While waiting, the script checks the container is still running. If it has exited it starts it once more. A second exit stops the script with the exit code and the last log lines." Do not touch the `IMAGE=` line, `NAME=`, the `colima start` line or the `docker run` flags.
   - Replace the final wait loop with the following (keep the existing TCP-check comment):
     ```
     restarted=0
     for _ in $(seq 1 120); do
       if docker exec "$NAME" pg_isready -h 127.0.0.1 -U postgres >/dev/null 2>&1; then
         exit 0
       fi
       if [ "$(docker inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null)" != "true" ]; then
         code="$(docker inspect -f '{{.State.ExitCode}}' "$NAME" 2>/dev/null || echo unknown)"
         if [ "$restarted" -eq 0 ]; then
           restarted=1
           echo "db-up: ${NAME} exited with code ${code}; starting it again once" >&2
           docker start "$NAME" >/dev/null
           continue
         fi
         echo "db-up: ${NAME} exited again with code ${code}; last log lines:" >&2
         docker logs --tail 20 "$NAME" >&2 || true
         exit 1
       fi
       sleep 1
     done
     ```
     Keep the final "not ready after 120s" message and `exit 1` after the loop. Both initial paths (`docker start` of an existing container and `docker run`) are unchanged. The `docker start` in the restart branch runs under `set -e`; if it fails, the script exits non-zero with docker's own error, which is acceptable.
   - Run the new tests (GREEN), then `bash -n scripts/db-up`.

3. **Walkthrough `docs/walkthroughs/83-db-up-restart.md` (new).** Four H2 sections, in order:
   - What changed: `scripts/db-up` restart-once and second-exit behaviour, corrected header comment, `tests/test_db_up.py`, this file. Container flags, image and port are unchanged.
   - Why: the 2026-12-17 07:29 AWST exit-139 incident on lux, which was polled for 120 s with no diagnosis. One restart is allowed because a plain `docker start` worked minutes later and the crash is intermittent and unexplained. A second exit stops at once because it is not transient. The QEMU/Rosetta correction: lux has no Rosetta 2, so the image runs under QEMU. Do not write the home path, user name or IPs.
   - How to check: `uv run pytest -q tests/test_db_up.py`, `scripts/scan-identity`, and the two gates.
   - Likely questions: why only one restart, why not log the cause, why `--vz-rosetta` is still passed (harmless where Rosetta is missing; falls back to QEMU), whether the CI IMAGE parsing is affected (no), and that the 139 cause is still unknown.

4. **Gates.** Run `uv run pytest -q` (db-marked tests need Colima running and `scripts/db-up` run first; do not break an already-running testdb), then `uv run ruff check && uv run ruff format --check && uv run mypy`, then `scripts/scan-identity`, which must print nothing. The test file needs full type annotations for mypy. The build runner runs the full suite once at the end; the orchestrator commits.

## Implementation Notes

- 2026-12-17T06:43:56.998Z: Reading the acceptance criteria: the first two checklist items are one criterion that story create split at a comma: 'While waiting, scripts/db-up checks whether the container is still running; if it has exited it starts it again once and continues waiting.' The walkthrough takes the next free number, 83 (82-offsite-shipped.md is the highest on main at a2ed9b2 and later). scripts/db-up is also parsed by CI for its IMAGE line, which must stay literal on one line. The fix must not change the container's flags, image or port.

## Questions
