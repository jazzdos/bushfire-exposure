"""Nightly pg_dump backups under deploy/backup: retention, scripts and units.

Scripts run against stub `docker`, `systemctl` and `discord-post.sh` programs
written into tmp_path. Nothing here reaches luminosity or the network.
"""

import configparser
import importlib.util
import random
import re
import shutil
import stat
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path
from types import ModuleType
from typing import Final

import pytest

ROOT = Path(__file__).resolve().parents[1]
BACKUP_SRC: Final = ROOT / "deploy" / "backup"
UNIT_SRC: Final = ROOT / "deploy" / "systemd"
LOGROTATE_SRC: Final = ROOT / "deploy" / "logrotate" / "fire-exposure.conf"


def _load() -> ModuleType:
    path = ROOT / "deploy" / "backup" / "prune.py"
    spec = importlib.util.spec_from_file_location("backup_prune", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["backup_prune"] = module
    # deploy/ tests read every file under it as text, so leave no .pyc there
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


prune_mod = _load()
END = date(2026, 11, 22)


def name(d: date) -> str:
    return f"{d.isoformat()}.dump"


def dates_to_names(days: list[date]) -> list[str]:
    return [name(d) for d in days]


def consecutive(n: int, end: date = END) -> list[date]:
    return [end - timedelta(days=i) for i in range(n - 1, -1, -1)]


def parse(n: str) -> date:
    return date.fromisoformat(n.removesuffix(".dump"))


def iso_week(n: str) -> tuple[int, int]:
    iso = parse(n).isocalendar()
    return (iso.year, iso.week)


def assert_weekly_picks(names: list[str], keep: list[str]) -> None:
    """The kept non-daily names are the newest remaining dump of 8 weeks."""
    ordered = sorted(names)
    daily = ordered[-14:]
    rest = ordered[:-14]
    weekly = [n for n in keep if n not in daily]
    assert len(weekly) == 8
    assert len({iso_week(n) for n in weekly}) == 8
    newest_by_week: dict[tuple[int, int], str] = {}
    for n in rest:
        newest_by_week[iso_week(n)] = n  # ascending, so the last wins
    expected = sorted(newest_by_week.values())[-8:]
    assert weekly == expected


def test_long_history_keeps_14_daily_and_8_weekly() -> None:
    names = dates_to_names(consecutive(200))
    result = prune_mod.prune(names)
    assert len(result.keep) == 22
    ordered = sorted(names)
    assert set(ordered[-14:]) <= set(result.keep)
    assert_weekly_picks(names, result.keep)
    weekly = [n for n in result.keep if n not in ordered[-14:]]
    assert all(n < ordered[-14] for n in weekly)
    assert set(result.keep).isdisjoint(result.delete)
    assert sorted(result.keep + result.delete) == ordered
    assert result.keep == sorted(result.keep)
    assert result.delete == sorted(result.delete)


@pytest.mark.parametrize("count", [0, 1, 13, 14])
def test_short_history_keeps_everything(count: int) -> None:
    names = dates_to_names(consecutive(count))
    result = prune_mod.prune(names)
    assert result.keep == sorted(names)
    assert result.delete == []


def test_history_with_gaps() -> None:
    days = consecutive(200)
    # Drop a few days, including a Sunday, inside the 8-week weekly region
    # (indexed from the end, so they are recent). A Sunday ends its ISO week,
    # so the last one before the daily window is that week's normal pick.
    sunday = next(d for d in reversed(days[-70:-14]) if d.weekday() == 6)
    dropped = {sunday, days[-20], days[-21], days[-35]}
    kept_days = [d for d in days if d not in dropped]
    names = dates_to_names(kept_days)
    result = prune_mod.prune(names)
    assert len(result.keep) == 22
    assert_weekly_picks(names, result.keep)
    # The week that lost its Sunday is represented by an earlier day.
    sunday_week = (sunday.isocalendar().year, sunday.isocalendar().week)
    picks = {iso_week(n): n for n in result.keep}
    assert sunday_week in picks
    assert parse(picks[sunday_week]) < sunday


def test_order_and_duplicates_do_not_matter() -> None:
    names = dates_to_names(consecutive(120))
    expected = prune_mod.prune(names)
    shuffled = names + names[:30]
    random.Random(7).shuffle(shuffled)
    again = prune_mod.prune(shuffled)
    assert again.keep == expected.keep
    assert again.delete == expected.delete
    assert prune_mod.prune(expected.keep).delete == []


def test_junk_names_are_ignored() -> None:
    junk = ["notes.txt", "2026-11-22.dump.tmp", "2026-13-40.dump", "2026-11-22.counts"]
    names = dates_to_names(consecutive(40)) + junk
    result = prune_mod.prune(names)
    for j in junk:
        assert j not in result.keep
        assert j not in result.delete
    assert len(result.keep) + len(result.delete) == 40


def make_files(directory: Path, days: list[date]) -> None:
    for d in days:
        (directory / name(d)).write_text("dump")
        (directory / f"{d.isoformat()}.counts").write_text("counts")
    (directory / "notes.txt").write_text("keep me")


def test_cli_removes_deleted_dumps_and_sidecars(tmp_path: Path) -> None:
    days = consecutive(40)
    make_files(tmp_path, days)
    expected = prune_mod.prune(dates_to_names(days))
    assert expected.delete

    assert prune_mod.main([str(tmp_path)]) == 0

    remaining = {p.name for p in tmp_path.iterdir()}
    kept_stems = {n.removesuffix(".dump") for n in expected.keep}
    want = set(expected.keep) | {f"{s}.counts" for s in kept_stems} | {"notes.txt"}
    assert remaining == want


def test_cli_dry_run_removes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    days = consecutive(40)
    make_files(tmp_path, days)
    before = {p.name for p in tmp_path.iterdir()}
    expected = prune_mod.prune(dates_to_names(days))

    assert prune_mod.main([str(tmp_path), "--dry-run"]) == 0

    assert {p.name for p in tmp_path.iterdir()} == before
    out = capsys.readouterr().out
    assert f"kept {len(expected.keep)}, deleted {len(expected.delete)}" in out
    for n in expected.delete:
        assert n in out


def test_cli_missing_argument_returns_2(capsys: pytest.CaptureFixture[str]) -> None:
    assert prune_mod.main([]) == 2
    capsys.readouterr()


# ------------------------------------------------------------ script harness

SCRIPTS: Final = (
    "backup.sh",
    "restore-test.sh",
    "discord-post.sh",
    "install.sh",
)
LIB_FILES: Final = (
    "backup.sh",
    "restore-test.sh",
    "discord-post.sh",
    "prune.py",
    "lib.sh",
)
UNITS: Final = (
    "fire-exposure-backup.service",
    "fire-exposure-backup.timer",
    "fire-exposure-restore-test.service",
    "fire-exposure-restore-test.timer",
    "fire-exposure-logrotate.service",
    "fire-exposure-logrotate.timer",
    "fire-exposure-offsite.service",
    "fire-exposure-offsite.timer",
)
TIMERS: Final = tuple(u for u in UNITS if u.endswith(".timer"))
ALERT: Final = "fire-exposure-alert@%n.service"
PG_DUMP_LINE: Final = (
    "exec -i stubcid pg_dump -Fc -n meta -n core -n mart -U postgres exposure"
)
COUNTS: Final = "core.hotspot 10\nmart.exposure 5\nmeta.migration 3\n"

# argv and stdin of every call land in STUB_DIR; files there steer the stub.
STUB_DOCKER: Final = r"""#!/usr/bin/env bash
set -u
d="$STUB_DIR"
echo "$*" >> "$d/argv.log"
if [ "$1" = "ps" ]; then
  if [ -f "$d/no-container" ]; then exit 0; fi
  echo stubcid
  if [ -f "$d/two-containers" ]; then echo stubcid2; fi
  exit 0
fi
shift 3
cmd="$1"; shift
case "$cmd" in
  psql)
    db=""; sql=0; prev=""
    for a in "$@"; do
      [ "$prev" = "-d" ] && db="$a"
      [ "$prev" = "-f" ] && [ "$a" = "-" ] && sql=1
      prev="$a"
    done
    if [ "$sql" = 1 ]; then
      n=$(( $(cat "$d/n-$db" 2>/dev/null || echo 0) + 1 ))
      echo "$n" > "$d/n-$db"
      cat > "$d/stdin-$db-$n"
      f="$d/counts-$db-$n"
      [ -f "$f" ] || f="$d/counts-$db"
      cat "$f"
    fi
    ;;
  pg_dump)
    printf 'PGDMP stub\n'
    if [ -f "$d/pg_dump.fail" ]; then exit 3; fi
    ;;
  pg_restore)
    cat > "$d/restore-stdin"
    if [ "$1" = "-l" ]; then
      if [ -f "$d/restore-l.fail" ]; then exit 1; fi
      exit 0
    fi
    if [ -f "$d/restore.stderr" ]; then cat "$d/restore.stderr" >&2; fi
    if [ -f "$d/restore.rc" ]; then exit "$(cat "$d/restore.rc")"; fi
    ;;
esac
exit 0
"""
STUB_DISCORD: Final = """#!/usr/bin/env bash
printf '%s\\n' "$1" >> "$STUB_DIR/discord.log"
if [ -f "$STUB_DIR/discord.fail" ]; then exit 1; fi
exit 0
"""
STUB_SYSTEMCTL: Final = """#!/usr/bin/env bash
echo "$*" >> "$STUB_DIR/systemctl.log"
"""


class Harness:
    """Stub programs on PATH plus a copy of deploy/backup to run from."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.stub = root / "stub"
        self.bin = root / "bin"
        self.lib = root / "lib"
        self.dumps = root / "dumps"
        self.home = root / "home"
        for d in (self.stub, self.bin, self.home):
            d.mkdir()
        shutil.copytree(
            BACKUP_SRC, self.lib, ignore=shutil.ignore_patterns("__pycache__")
        )
        self._program("docker", STUB_DOCKER)
        self._program("systemctl", STUB_SYSTEMCTL)
        self._program("python3", f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')

    def _program(self, name: str, text: str) -> None:
        path = self.bin / name
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    def stub_discord(self) -> None:
        path = self.lib / "discord-post.sh"
        path.write_text(STUB_DISCORD, encoding="utf-8")
        path.chmod(0o755)

    def set(self, name: str, text: str = "") -> None:
        (self.stub / name).write_text(text, encoding="utf-8")

    def argv(self) -> list[str]:
        log = self.stub / "argv.log"
        return log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    def stdin_of(self, db: str, n: int = 1) -> str:
        return (self.stub / f"stdin-{db}-{n}").read_text(encoding="utf-8")

    def log(self, name: str) -> list[str]:
        path = self.stub / name
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def env(self, **extra: str) -> dict[str, str]:
        env = {
            "PATH": f"{self.bin}:/usr/bin:/bin",
            "HOME": str(self.home),
            "STUB_DIR": str(self.stub),
            "FIRE_EXPOSURE_BACKUP_DIR": str(self.dumps),
        }
        env.update(extra)
        return env

    def run(
        self, script: str, *args: str, **extra: str
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(self.lib / script), *args],
            env=self.env(**extra),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )


@pytest.fixture
def h(tmp_path: Path) -> Harness:
    return Harness(tmp_path)


# ------------------------------------------------------------ backup.sh

DAY = "2026-11-21"


def backup(h: Harness) -> subprocess.CompletedProcess[str]:
    return h.run("backup.sh", FIRE_EXPOSURE_BACKUP_DATE=DAY)


def test_backup_runs_the_exact_pg_dump_command(h: Harness) -> None:
    h.set("counts-exposure", COUNTS)
    result = backup(h)
    assert result.returncode == 0, result.stderr
    calls = h.argv()
    assert PG_DUMP_LINE in calls
    execs = [c for c in calls if not c.startswith("ps ")]
    assert all(c.startswith("exec -i stubcid ") for c in execs)
    assert "pg_restore -l" in " ".join(calls)
    sql = h.stdin_of("exposure", 1)
    assert "query_to_xml" in sql and "information_schema.tables" in sql


def test_backup_finds_the_container_by_compose_labels_not_a_compose_file(
    h: Harness,
) -> None:
    h.set("counts-exposure", COUNTS)
    assert backup(h).returncode == 0
    calls = h.argv()
    ps = [c for c in calls if c.startswith("ps ")]
    assert ps
    for c in ps:
        assert "label=com.docker.compose.project=fire-exposure" in c
        assert "label=com.docker.compose.service=postgis" in c
    assert not any("compose" in c.split()[0:1] for c in calls)


def test_backup_fails_when_the_postgis_container_is_not_running(h: Harness) -> None:
    h.set("counts-exposure", COUNTS)
    h.set("no-container")
    result = backup(h)
    assert result.returncode != 0
    assert "postgis container" in result.stderr
    assert list(h.dumps.glob("*.dump")) == []


def test_backup_fails_when_two_postgis_containers_match(h: Harness) -> None:
    h.set("counts-exposure", COUNTS)
    h.set("two-containers")
    result = backup(h)
    assert result.returncode != 0
    assert "exactly one" in result.stderr


def test_backup_writes_the_dump_atomically_and_leaves_no_tmp(h: Harness) -> None:
    h.set("counts-exposure", COUNTS)
    assert backup(h).returncode == 0
    assert (h.dumps / f"{DAY}.dump").read_text(encoding="utf-8") == "PGDMP stub\n"
    assert list(h.dumps.glob("*.tmp")) == []


def test_backup_writes_a_counts_sidecar_when_counts_are_stable(h: Harness) -> None:
    h.set("counts-exposure", COUNTS)
    result = backup(h)
    assert result.returncode == 0
    assert (h.dumps / f"{DAY}.counts").read_text(encoding="utf-8") == COUNTS
    assert f"{DAY}.dump" in result.stdout and "3 tables" in result.stdout


def test_backup_omits_the_sidecar_when_counts_change_during_the_dump(
    h: Harness,
) -> None:
    h.dumps.mkdir()
    (h.dumps / f"{DAY}.counts").write_text("stale 1\n", encoding="utf-8")
    h.set("counts-exposure-1", COUNTS)
    h.set("counts-exposure-2", COUNTS.replace("core.hotspot 10", "core.hotspot 11"))
    result = backup(h)
    assert result.returncode == 0, result.stderr
    assert (h.dumps / f"{DAY}.dump").exists()
    assert not (h.dumps / f"{DAY}.counts").exists()
    assert "sidecar" in result.stdout and "writes" in result.stdout


def test_backup_same_day_rerun_overwrites_the_dump(h: Harness) -> None:
    h.set("counts-exposure", COUNTS)
    h.dumps.mkdir()
    (h.dumps / f"{DAY}.dump").write_text("old", encoding="utf-8")
    assert backup(h).returncode == 0
    assert (h.dumps / f"{DAY}.dump").read_text(encoding="utf-8") == "PGDMP stub\n"


def test_backup_fails_and_leaves_no_files_when_pg_dump_fails(h: Harness) -> None:
    h.set("counts-exposure", COUNTS)
    h.set("pg_dump.fail")
    result = backup(h)
    assert result.returncode != 0
    assert list(h.dumps.iterdir()) == []


def test_backup_fails_and_leaves_no_files_when_the_dump_is_unreadable(
    h: Harness,
) -> None:
    h.set("counts-exposure", COUNTS)
    h.set("restore-l.fail")
    result = backup(h)
    assert result.returncode != 0
    assert list(h.dumps.iterdir()) == []


def test_backup_fails_when_the_counts_query_fails(h: Harness) -> None:
    # no counts-exposure file: the stub psql exits nonzero
    result = backup(h)
    assert result.returncode != 0
    assert list(h.dumps.glob("*.dump")) == []


def test_backup_prunes_old_dumps_beyond_policy(h: Harness) -> None:
    h.set("counts-exposure", COUNTS)
    h.dumps.mkdir()
    old = consecutive(60, end=date(2026, 11, 20))
    for d in old:
        (h.dumps / name(d)).write_text("x", encoding="utf-8")
        (h.dumps / name(d).replace(".dump", ".counts")).write_text(
            "x", encoding="utf-8"
        )
    keep = set(prune_mod.prune([*dates_to_names(old), f"{DAY}.dump"]).keep)
    assert backup(h).returncode == 0
    assert {p.name for p in h.dumps.glob("*.dump")} == keep
    assert {p.name for p in h.dumps.glob("*.counts")} == {
        n.replace(".dump", ".counts") for n in keep if n != f"{DAY}.dump"
    } | {f"{DAY}.counts"}


# ------------------------------------------------------------ restore-test.sh

DUMP = "2026-11-20.dump"
REF_ERROR = (
    "pg_restore: error: could not execute query: ERROR:  relation "
    '"ref.building_version" does not exist\n'
    "Command was: ALTER TABLE ONLY mart.exposure ADD CONSTRAINT fk "
    "FOREIGN KEY (building_id) REFERENCES ref.building_version(id);\n"
    "pg_restore: warning: errors ignored on restore: 1\n"
)
OTHER_ERROR = (
    "pg_restore: error: could not execute query: ERROR:  relation "
    '"core.hotspot" already exists\n'
    "Command was: CREATE TABLE core.hotspot (id integer);\n"
    "pg_restore: warning: errors ignored on restore: 1\n"
)


def prepare_restore(
    h: Harness, sidecar: str | None = COUNTS, restored: str = COUNTS
) -> None:
    h.dumps.mkdir()
    (h.dumps / DUMP).write_text("PGDMP stub\n", encoding="utf-8")
    if sidecar is not None:
        (h.dumps / DUMP.replace(".dump", ".counts")).write_text(
            sidecar, encoding="utf-8"
        )
    h.set("counts-exposure_restore_test", restored)
    h.set("counts-exposure", COUNTS)


def test_restore_passes_when_restored_counts_match_the_sidecar(h: Harness) -> None:
    prepare_restore(h)
    result = h.run("restore-test.sh")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "restore-test: PASS" in result.stdout
    assert DUMP in result.stdout and "sidecar" in result.stdout
    assert "3 tables" in result.stdout
    assert "core.hotspot 10 10 OK" in result.stdout


def test_restore_creates_and_always_drops_the_scratch_database(h: Harness) -> None:
    prepare_restore(h)
    assert h.run("restore-test.sh").returncode == 0
    calls = h.argv()
    drop = "DROP DATABASE IF EXISTS exposure_restore_test WITH (FORCE)"
    assert len([c for c in calls if drop in c]) == 2
    assert calls[-1].endswith(drop)
    create = next(
        i for i, c in enumerate(calls) if "CREATE DATABASE exposure_restore_test" in c
    )
    ext = next(i for i, c in enumerate(calls) if "CREATE EXTENSION postgis" in c)
    restore = next(i for i, c in enumerate(calls) if "--no-owner --no-privileges" in c)
    assert create < ext < restore
    assert "-U postgres -d exposure_restore_test" in calls[restore]
    assert (h.stub / "restore-stdin").read_text(encoding="utf-8") == "PGDMP stub\n"


def test_restore_drops_the_scratch_database_on_failure(h: Harness) -> None:
    prepare_restore(h, restored="")
    assert h.run("restore-test.sh").returncode == 1
    assert "DROP DATABASE IF EXISTS exposure_restore_test" in h.argv()[-1]


def test_restore_defaults_to_the_newest_dump_and_accepts_an_explicit_one(
    h: Harness,
) -> None:
    prepare_restore(h)
    (h.dumps / "2026-11-10.dump").write_text("PGDMP old\n", encoding="utf-8")
    assert f"dump {DUMP}" in h.run("restore-test.sh").stdout
    explicit = h.run("restore-test.sh", str(h.dumps / "2026-11-10.dump"))
    assert "2026-11-10.dump" in explicit.stdout


def test_restore_fails_on_one_differing_count(h: Harness) -> None:
    prepare_restore(h, restored=COUNTS.replace("mart.exposure 5", "mart.exposure 4"))
    result = h.run("restore-test.sh")
    assert result.returncode == 1
    assert "mart.exposure 5 4 DIFF" in result.stdout
    assert "core.hotspot 10 10 OK" in result.stdout
    assert "restore-test: FAIL" in result.stdout


def test_restore_fails_on_a_missing_restored_table(h: Harness) -> None:
    prepare_restore(h, restored="core.hotspot 10\nmeta.migration 3\n")
    result = h.run("restore-test.sh")
    assert result.returncode == 1
    assert "mart.exposure 5 - DIFF" in result.stdout


def test_restore_fails_when_no_tables_are_compared(h: Harness) -> None:
    prepare_restore(h, sidecar="", restored="")
    result = h.run("restore-test.sh")
    assert result.returncode == 1
    assert "restore-test: FAIL" in result.stdout and "0 tables" in result.stdout


def test_restore_tolerates_errors_that_mention_ref(h: Harness) -> None:
    prepare_restore(h)
    h.set("restore.stderr", REF_ERROR)
    h.set("restore.rc", "1")
    result = h.run("restore-test.sh")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "restore-test: PASS" in result.stdout
    assert "1 tolerated" in result.stdout
    assert 'relation "ref.building_version" does not exist' in result.stdout


def test_restore_fails_on_an_error_that_does_not_mention_ref(h: Harness) -> None:
    prepare_restore(h)
    h.set("restore.stderr", REF_ERROR + OTHER_ERROR)
    h.set("restore.rc", "1")
    result = h.run("restore-test.sh")
    assert result.returncode == 1
    assert "restore-test: FAIL" in result.stdout
    assert '"core.hotspot" already exists' in result.stdout


def test_restore_fails_when_pg_restore_fails_without_any_error_text(
    h: Harness,
) -> None:
    prepare_restore(h)
    h.set("restore.rc", "1")
    assert h.run("restore-test.sh").returncode == 1


def test_restore_live_flag_compares_against_the_live_database(h: Harness) -> None:
    live = COUNTS.replace("core.hotspot 10", "core.hotspot 12")
    prepare_restore(h, sidecar=COUNTS, restored=live)
    h.set("counts-exposure", live)
    assert h.run("restore-test.sh").returncode == 1
    result = h.run("restore-test.sh", "--live")
    assert result.returncode == 0, result.stdout
    assert "basis live" in result.stdout


def test_restore_without_a_sidecar_uses_live_counts(h: Harness) -> None:
    prepare_restore(h, sidecar=None)
    result = h.run("restore-test.sh")
    assert result.returncode == 0, result.stdout
    assert "basis live" in result.stdout


def test_restore_skips_a_newest_dump_without_a_sidecar_for_the_newest_with_one(
    h: Harness,
) -> None:
    prepare_restore(h)  # DUMP and its sidecar
    newer = "2026-11-22.dump"
    (h.dumps / newer).write_text("PGDMP newer\n", encoding="utf-8")
    # live counts have moved on since the newer dump was taken
    h.set("counts-exposure", COUNTS.replace("core.hotspot 10", "core.hotspot 99"))
    result = h.run("restore-test.sh")
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"dump {DUMP}" in result.stdout
    assert "basis sidecar" in result.stdout
    assert newer in result.stdout and "no counts sidecar" in result.stdout


def test_restore_live_flag_keeps_the_newest_dump_even_without_a_sidecar(
    h: Harness,
) -> None:
    prepare_restore(h)
    newer = "2026-11-22.dump"
    (h.dumps / newer).write_text("PGDMP newer\n", encoding="utf-8")
    result = h.run("restore-test.sh", "--live")
    assert f"dump {newer}" in result.stdout
    assert "basis live" in result.stdout


def test_restore_notify_posts_the_summary_on_pass(h: Harness) -> None:
    prepare_restore(h)
    h.stub_discord()
    result = h.run("restore-test.sh", "--notify")
    assert result.returncode == 0
    posted = h.log("discord.log")
    assert len(posted) == 1 and posted[0].startswith("restore-test: PASS")


def test_restore_notify_posts_the_summary_on_fail(h: Harness) -> None:
    prepare_restore(h, restored="")
    h.stub_discord()
    result = h.run("restore-test.sh", "--notify")
    assert result.returncode == 1
    posted = h.log("discord.log")
    assert len(posted) == 1 and posted[0].startswith("restore-test: FAIL")


def test_restore_notify_posts_a_failure_when_the_script_dies_early(
    h: Harness,
) -> None:
    h.dumps.mkdir()  # no dumps at all
    h.stub_discord()
    result = h.run("restore-test.sh", "--notify")
    assert result.returncode != 0
    posted = h.log("discord.log")
    assert len(posted) == 1 and posted[0].startswith("restore-test: FAIL")


def test_restore_notify_failure_does_not_mask_the_real_status(h: Harness) -> None:
    h.stub_discord()
    h.set("discord.fail")
    prepare_restore(h)
    assert h.run("restore-test.sh", "--notify").returncode == 0
    h.set("counts-exposure_restore_test", "")
    assert h.run("restore-test.sh", "--notify").returncode == 1


# ------------------------------------------------------------ static checks


def _parse_unit(path: Path) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str  # type: ignore[assignment,method-assign]
    parser.read_string(path.read_text(encoding="utf-8"))
    return parser


def _unit_files() -> list[Path]:
    return [UNIT_SRC / u for u in UNITS]


def test_all_eight_units_exist() -> None:
    for unit in _unit_files():
        assert unit.is_file(), unit


def test_backup_timer_is_daily_and_persistent() -> None:
    timer = _parse_unit(UNIT_SRC / "fire-exposure-backup.timer")
    assert timer["Timer"]["OnCalendar"] == "*-*-* 02:30:00"
    assert timer["Timer"]["Persistent"] == "true"
    assert timer["Install"]["WantedBy"] == "timers.target"


def test_restore_timer_is_quarterly_and_persistent() -> None:
    timer = _parse_unit(UNIT_SRC / "fire-exposure-restore-test.timer")
    assert timer["Timer"]["OnCalendar"] == "quarterly"
    assert timer["Timer"]["Persistent"] == "true"
    assert timer["Install"]["WantedBy"] == "timers.target"


def test_logrotate_timer_is_daily_and_persistent() -> None:
    timer = _parse_unit(UNIT_SRC / "fire-exposure-logrotate.timer")
    assert timer["Timer"]["OnCalendar"] == "daily"
    assert timer["Timer"]["Persistent"] == "true"
    assert timer["Install"]["WantedBy"] == "timers.target"


def test_offsite_timer_is_weekly_on_sunday_and_persistent() -> None:
    timer = _parse_unit(UNIT_SRC / "fire-exposure-offsite.timer")
    assert timer["Timer"]["OnCalendar"] == "Sun *-*-* 05:11:00 UTC"
    assert timer["Timer"]["Persistent"] == "true"
    assert timer["Install"]["WantedBy"] == "timers.target"


def test_offsite_service_alerts_on_failure_and_runs_oneshot() -> None:
    # Its ExecStart runs under /bin/sh with no %h specifier, so it is not in
    # the parametrized test below.
    unit = _parse_unit(UNIT_SRC / "fire-exposure-offsite.service")
    assert unit["Unit"]["OnFailure"] == ALERT
    assert unit["Service"]["Type"] == "oneshot"


@pytest.mark.parametrize("stem", ["backup", "restore-test", "logrotate"])
def test_services_alert_on_failure_and_run_oneshot(stem: str) -> None:
    unit = _parse_unit(UNIT_SRC / f"fire-exposure-{stem}.service")
    assert unit["Unit"]["OnFailure"] == ALERT
    assert unit["Service"]["Type"] == "oneshot"
    assert "%h" in unit["Service"]["ExecStart"]


def test_backup_service_runs_the_installed_script_with_an_hour_timeout() -> None:
    service = _parse_unit(UNIT_SRC / "fire-exposure-backup.service")["Service"]
    assert service["ExecStart"] == "%h/.local/lib/fire-exposure/backup/backup.sh"
    assert service["TimeoutStartSec"] == "1h"
    assert service["Environment"] == "PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin"


def test_restore_service_notifies_with_the_op_credential_in_the_release() -> None:
    service = _parse_unit(UNIT_SRC / "fire-exposure-restore-test.service")["Service"]
    alert = _parse_unit(UNIT_SRC / "fire-exposure-alert@.service")["Service"]
    assert (
        service["ExecStart"]
        == "%h/.local/lib/fire-exposure/backup/restore-test.sh --notify"
    )
    assert service["LoadCredential"] == alert["LoadCredential"]
    assert service["WorkingDirectory"] == "%h/projects/fire-exposure/current"
    assert service["Environment"] == "PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin"


def test_logrotate_service_uses_the_user_state_and_config() -> None:
    service = _parse_unit(UNIT_SRC / "fire-exposure-logrotate.service")["Service"]
    assert service["ExecStart"] == (
        "/usr/sbin/logrotate --state %h/.local/state/fire-exposure/logrotate.status "
        "%h/.config/fire-exposure/logrotate.conf"
    )


def test_logrotate_template_rotates_weekly_keeping_eight_with_copytruncate() -> None:
    text = LOGROTATE_SRC.read_text(encoding="utf-8")
    assert text.count("@LOG_DIR@") == 1
    assert "@LOG_DIR@/*.log {" in text
    for directive in (
        "weekly",
        "rotate 8",
        "compress",
        "delaycompress",
        "missingok",
        "notifempty",
        "copytruncate",
    ):
        assert re.search(rf"^\s*{directive}\s*$", text, re.MULTILINE), directive


def _shipped_files() -> list[Path]:
    return [
        *(BACKUP_SRC / s for s in SCRIPTS),
        BACKUP_SRC / "prune.py",
        BACKUP_SRC / "row-counts.sql",
        BACKUP_SRC / "lib.sh",
        *_unit_files(),
        LOGROTATE_SRC,
    ]


def test_shipped_files_hold_no_personal_paths_or_addresses() -> None:
    home_dirs = ("/hom" + "e/", "/User" + "s/")
    ip = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
    for path in _shipped_files():
        text = path.read_text(encoding="utf-8")
        assert not any(d in text for d in home_dirs), path
        assert ip.search(text) is None, path


@pytest.mark.parametrize("script", SCRIPTS)
def test_scripts_are_executable_bash_with_strict_mode(script: str) -> None:
    path = BACKUP_SRC / script
    assert path.stat().st_mode & stat.S_IXUSR
    text = path.read_text(encoding="utf-8")
    assert text.startswith("#!/usr/bin/env bash\n")
    assert "\nset -euo pipefail\n" in text
    assert subprocess.run(["bash", "-n", str(path)], check=False).returncode == 0


@pytest.mark.skipif(shutil.which("shellcheck") is None, reason="shellcheck missing")
@pytest.mark.parametrize("script", SCRIPTS)
def test_scripts_pass_shellcheck(script: str) -> None:
    result = subprocess.run(
        ["shellcheck", "-x", "-P", "SCRIPTDIR", str(BACKUP_SRC / script)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout


@pytest.mark.skipif(shutil.which("shellcheck") is None, reason="shellcheck missing")
def test_lib_sh_passes_shellcheck() -> None:
    result = subprocess.run(
        ["shellcheck", "--shell=bash", str(BACKUP_SRC / "lib.sh")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout


def test_row_counts_sql_counts_base_tables_exactly() -> None:
    sql = (BACKUP_SRC / "row-counts.sql").read_text(encoding="utf-8")
    assert "query_to_xml" in sql and "xpath" in sql
    assert "table_type = 'BASE TABLE'" in sql
    assert "'meta'" in sql and "'core'" in sql and "'mart'" in sql
    assert "ORDER BY" in sql


# ------------------------------------------------------------ install.sh


def install(h: Harness) -> subprocess.CompletedProcess[str]:
    # run from a copy of the deploy tree, as on luminosity
    deploy = h.root / "tree" / "deploy"
    if not deploy.exists():
        shutil.copytree(
            ROOT / "deploy", deploy, ignore=shutil.ignore_patterns("__pycache__")
        )
    return subprocess.run(
        ["bash", str(deploy / "backup" / "install.sh")],
        env=h.env(),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_install_places_scripts_units_and_rendered_logrotate_config(
    h: Harness,
) -> None:
    result = install(h)
    assert result.returncode == 0, result.stderr
    lib = h.home / ".local" / "lib" / "fire-exposure" / "backup"
    for script in LIB_FILES:
        mode = 0o644 if script == "lib.sh" else 0o755
        assert stat.S_IMODE((lib / script).stat().st_mode) == mode, script
        assert (lib / script).read_bytes() == (BACKUP_SRC / script).read_bytes()
    assert stat.S_IMODE((lib / "row-counts.sql").stat().st_mode) == 0o644
    units = h.home / ".config" / "systemd" / "user"
    for unit in UNITS:
        assert stat.S_IMODE((units / unit).stat().st_mode) == 0o644, unit
        assert (units / unit).read_bytes() == (UNIT_SRC / unit).read_bytes()
    assert (h.home / ".local" / "state" / "fire-exposure").is_dir()
    assert (h.home / "logs" / "fire-exposure").is_dir()
    rendered = (h.home / ".config" / "fire-exposure" / "logrotate.conf").read_text(
        encoding="utf-8"
    )
    assert "@" not in rendered
    assert f"{h.home}/logs/fire-exposure/*.log {{" in rendered


def test_install_reloads_and_enables_only_the_four_timers(h: Harness) -> None:
    assert install(h).returncode == 0
    calls = h.log("systemctl.log")
    assert calls == [
        "--user daemon-reload",
        "--user enable --now fire-exposure-backup.timer "
        "fire-exposure-restore-test.timer fire-exposure-logrotate.timer "
        "fire-exposure-offsite.timer",
    ]
    assert not any("fire-exposure.service" in c for c in calls)


def test_install_is_idempotent(h: Harness) -> None:
    assert install(h).returncode == 0
    assert install(h).returncode == 0
    assert len(h.log("systemctl.log")) == 4


@pytest.mark.skipif(shutil.which("logrotate") is None, reason="logrotate missing")
def test_rendered_logrotate_config_passes_a_logrotate_debug_run(h: Harness) -> None:
    assert install(h).returncode == 0
    conf = h.home / ".config" / "fire-exposure" / "logrotate.conf"
    result = subprocess.run(
        ["logrotate", "-d", "--state", str(h.root / "state"), str(conf)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    out = result.stdout + result.stderr
    assert not any(line.startswith("error:") for line in out.splitlines())
