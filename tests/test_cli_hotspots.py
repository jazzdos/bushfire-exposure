"""Tests for the fetch, load and hotspots commands. No test opens a socket."""

import hashlib
import itertools
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest
from typer.testing import CliRunner

from fire_exposure.cli import build_app, hotspots
from fire_exposure.db import connect, migrate

FAKE_KEY = "FAKEKEY0123456789"
DAY = "2026-11-18"
SENSOR = "VIIRS_NOAA20"
FIXTURE = Path(__file__).parent / "fixtures" / "firms" / "viirs_noaa20_nrt.csv"
BODY = FIXTURE.read_text(encoding="utf-8")
HEADER_ONLY = BODY.splitlines(keepends=True)[0]
DROP_LAST = "".join(BODY.splitlines(keepends=True)[:-1])


class FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def read(self) -> bytes:
        return self._body


class FakeFirms:
    """Serves availability and area CSVs; the last area body repeats."""

    def __init__(self, available: tuple[str, ...], bodies: list[str]) -> None:
        self.available = available
        self.bodies = list(bodies)
        self.calls: list[str] = []

    def __call__(self, url: str, timeout: float) -> FakeResponse:
        self.calls.append(url)
        if "data_availability" in url:
            rows = "".join(f"{s},2026-01-01,2026-11-20\n" for s in self.available)
            return FakeResponse(f"data_id,min_date,max_date\n{rows}".encode())
        assert "/area/csv/" in url
        body = self.bodies.pop(0) if len(self.bodies) > 1 else self.bodies[0]
        return FakeResponse(body.encode("utf-8"))


def install_firms(
    monkeypatch: pytest.MonkeyPatch,
    bodies: list[str],
    available: tuple[str, ...] = ("VIIRS_NOAA20_NRT",),
) -> FakeFirms:
    fake = FakeFirms(available, bodies)
    monkeypatch.setattr(hotspots, "OPENER", fake)
    return fake


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Point data, log and key env vars at tmp_path; NOW steps one second a call."""
    monkeypatch.setenv("FIRE_EXPOSURE_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("FIRE_EXPOSURE_LOG_ROOT", str(tmp_path / "logs"))
    monkeypatch.setenv("FIRMS_MAP_KEY", FAKE_KEY)
    monkeypatch.delenv("FIRE_EXPOSURE_DSN", raising=False)
    base = datetime(2026, 11, 20, 1, 0, 0, tzinfo=UTC)
    ticks = itertools.count()
    monkeypatch.setattr(hotspots, "NOW", lambda: base + timedelta(seconds=next(ticks)))
    return tmp_path


@pytest.fixture
def dsn(db_dsn: str, env: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    with connect(db_dsn) as conn:
        migrate(conn)
    monkeypatch.setenv("FIRE_EXPOSURE_DSN", db_dsn)
    yield db_dsn


def run_cli(*args: str) -> Any:
    return CliRunner().invoke(build_app(), list(args))


def one(dsn: str, query: str, *params: object) -> Any:
    with psycopg.connect(dsn) as conn:
        row = conn.execute(query, params).fetchone()
    assert row is not None
    return row[0]


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def raw_files(env: Path, dataset: str) -> list[Path]:
    return sorted((env / "data" / "raw" / dataset).glob(f"*/*_{DAY}.csv"))


@pytest.mark.db
def test_hotspots_fetches_lands_logs_and_loads(
    dsn: str, env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_firms(monkeypatch, [BODY])
    result = run_cli("hotspots", "--date", DAY, "--sensor", SENSOR)
    assert result.exit_code == 0, result.output
    assert one(dsn, "SELECT count(*) FROM core.hotspot") == 20
    assert one(dsn, "SELECT count(*) FROM core.hotspot_slice") == 1
    assert one(dsn, "SELECT status FROM meta.run") == "succeeded"
    run_id = one(dsn, "SELECT run_id::text FROM meta.run")
    files = raw_files(env, "firms_viirs_noaa20_nrt")
    assert len(files) == 1
    assert files[0].name == f"VIIRS_NOAA20_NRT_{DAY}.csv"
    assert re.fullmatch(r"\d{8}T\d{6}Z", files[0].parent.name)
    assert files[0].with_name(files[0].name + ".sha256").exists()
    assert one(dsn, "SELECT count(*) FROM meta.fetch_log") == 1
    assert one(dsn, "SELECT run_id FROM meta.fetch_log") == run_id
    url = one(dsn, "SELECT url_redacted FROM meta.fetch_log")
    assert "/***/" in url
    assert FAKE_KEY not in url


@pytest.mark.db
def test_body_without_trailing_newline_lands_and_loads(
    dsn: str, env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = BODY.rstrip("\n")
    install_firms(monkeypatch, [body])
    result = run_cli("hotspots", "--date", DAY, "--sensor", SENSOR)
    assert result.exit_code == 0, result.output
    assert one(dsn, "SELECT count(*) FROM core.hotspot") == 20
    assert one(dsn, "SELECT count(*) FROM core.hotspot_slice") == 1
    files = raw_files(env, "firms_viirs_noaa20_nrt")
    assert len(files) == 1
    assert files[0].read_bytes() == body.encode("utf-8")
    loaded = run_cli("load", "--date", DAY)
    assert loaded.exit_code == 0, loaded.output
    assert one(dsn, "SELECT count(*) FROM core.hotspot") == 20


@pytest.mark.db
def test_refetch_with_new_bytes_lands_both_and_load_uses_newest(
    dsn: str, env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_firms(monkeypatch, [BODY, DROP_LAST])
    for _ in range(2):
        result = run_cli("fetch", "--date", DAY, "--sensor", SENSOR)
        assert result.exit_code == 0, result.output
    assert len(raw_files(env, "firms_viirs_noaa20_nrt")) == 2
    assert one(dsn, "SELECT count(*) FROM meta.fetch_log") == 2
    result = run_cli("load", "--date", DAY, "--sensor", SENSOR)
    assert result.exit_code == 0, result.output
    assert one(dsn, "SELECT sha256 FROM core.hotspot_slice") == sha(DROP_LAST)
    assert one(dsn, "SELECT row_count FROM core.hotspot_slice") == 19
    assert one(dsn, "SELECT count(*) FROM core.hotspot") == 19


@pytest.mark.db
def test_unavailable_sensor_is_recorded_and_not_requested(
    dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = install_firms(monkeypatch, [BODY])
    result = run_cli(
        "hotspots", "--date", DAY, "--sensor", SENSOR, "--sensor", "VIIRS_NOAA21"
    )
    assert result.exit_code == 0, result.output
    assert not any("NOAA21" in url for url in fake.calls)
    noaa21 = one(
        dsn, "SELECT count(*) FROM core.hotspot_slice WHERE sensor = 'VIIRS_NOAA21'"
    )
    assert noaa21 == 0
    unavailable = one(dsn, "SELECT counts->'unavailable'->'VIIRS_NOAA21' FROM meta.run")
    assert unavailable == [DAY]
    assert one(dsn, "SELECT status FROM meta.run") == "succeeded"


@pytest.mark.db
def test_load_failure_marks_run_failed_at_the_load_step(
    dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_firms(monkeypatch, [BODY])

    def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("load broke")

    monkeypatch.setattr(hotspots, "replace_slice", boom)
    result = run_cli("hotspots", "--date", DAY, "--sensor", SENSOR)
    assert result.exit_code == 1
    assert one(dsn, "SELECT status FROM meta.run") == "failed"
    assert one(dsn, "SELECT failed_step FROM meta.run") == "load:VIIRS_NOAA20"
    assert one(dsn, "SELECT finished_at IS NOT NULL FROM meta.run") is True


@pytest.mark.db
def test_stale_running_run_is_abandoned(
    dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_firms(monkeypatch, [BODY])
    with connect(dsn) as conn:
        conn.execute(
            "INSERT INTO meta.run (run_id, kind, started_at) VALUES "
            "(gen_random_uuid(), 'daily', now() - interval '7 hours')"
        )
    result = run_cli("hotspots", "--date", DAY, "--sensor", SENSOR)
    assert result.exit_code == 0, result.output
    assert one(dsn, "SELECT status FROM meta.run WHERE kind = 'daily'") == "abandoned"


@pytest.mark.db
def test_run_row_carries_code_environment(
    dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_firms(monkeypatch, [BODY])
    monkeypatch.setenv("FIRE_EXPOSURE_GIT_SHA", "abc123")
    monkeypatch.setenv("FIRE_EXPOSURE_UV_LOCK_SHA256", "def456")
    result = run_cli("hotspots", "--date", DAY, "--sensor", SENSOR)
    assert result.exit_code == 0, result.output
    assert one(dsn, "SELECT git_sha FROM meta.run") == "abc123"
    assert one(dsn, "SELECT uv_lock_sha256 FROM meta.run") == "def456"


@pytest.mark.db
def test_run_row_records_proj_version(
    dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_firms(monkeypatch, [BODY])
    result = run_cli("hotspots", "--date", DAY, "--sensor", SENSOR)
    assert result.exit_code == 0, result.output
    expected = one(dsn, "SELECT postgis_proj_version()")
    assert one(dsn, "SELECT proj_version FROM meta.run") == expected


@pytest.mark.db
def test_key_never_reaches_log_or_output(
    dsn: str, env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_firms(monkeypatch, [BODY])
    result = run_cli("hotspots", "--date", DAY, "--sensor", SENSOR)
    assert result.exit_code == 0, result.output
    log = (env / "logs" / "fire-exposure.log").read_text(encoding="utf-8")
    assert log.strip()
    assert FAKE_KEY not in log
    assert FAKE_KEY not in result.output


@pytest.mark.db
def test_key_in_exception_text_is_scrubbed_everywhere(
    dsn: str, env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_firms(monkeypatch, [BODY])

    def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError(f"upstream said {FAKE_KEY} is bad")

    monkeypatch.setattr(hotspots, "replace_slice", boom)
    result = run_cli("hotspots", "--date", DAY, "--sensor", SENSOR)
    assert result.exit_code == 1
    assert "***" in result.output
    assert FAKE_KEY not in result.output
    log = (env / "logs" / "fire-exposure.log").read_text(encoding="utf-8")
    assert FAKE_KEY not in log
    assert FAKE_KEY not in one(dsn, "SELECT row_to_json(r)::text FROM meta.run r")


def test_help_lists_options(env: Path) -> None:
    hot = run_cli("hotspots", "--help")
    assert hot.exit_code == 0
    assert "--date" in hot.output
    assert "--allow-empty" in hot.output
    fetch = run_cli("fetch", "--help")
    assert fetch.exit_code == 0
    assert "--date" in fetch.output
    assert "--sensor" in fetch.output
    assert "--allow-empty" in run_cli("load", "--help").output


def test_missing_dsn_exits_2(env: Path) -> None:
    result = run_cli("hotspots", "--date", DAY, "--sensor", SENSOR)
    assert result.exit_code == 2
    assert "DSN" in result.output
    assert FAKE_KEY not in result.output


@pytest.mark.db
@pytest.mark.parametrize(
    ("args", "unset_key"),
    [
        (["hotspots", "--date", DAY, "--sensor", SENSOR], True),
        (["fetch", "--date", DAY, "--sensor", SENSOR], True),
        (["hotspots", "--date", "2026-13-45", "--sensor", SENSOR], False),
        (["hotspots", "--date", DAY, "--sensor", "VIIRS_NOPE"], False),
        (["hotspots", "--date", DAY, "--area", "mars"], False),
        (["load", "--date", "not-a-date"], False),
    ],
    ids=["no-key", "fetch-no-key", "bad-date", "bad-sensor", "bad-area", "load-date"],
)
def test_bad_input_exits_2_without_a_run(
    dsn: str,
    monkeypatch: pytest.MonkeyPatch,
    args: list[str],
    unset_key: bool,
) -> None:
    if unset_key:
        monkeypatch.delenv("FIRMS_MAP_KEY")
    result = run_cli(*args)
    assert result.exit_code == 2
    assert FAKE_KEY not in result.output
    assert one(dsn, "SELECT count(*) FROM meta.run") == 0


@pytest.mark.db
def test_empty_body_over_a_filled_slice_needs_allow_empty(
    dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_firms(monkeypatch, [BODY, HEADER_ONLY])
    assert run_cli("hotspots", "--date", DAY, "--sensor", SENSOR).exit_code == 0
    refused = run_cli("hotspots", "--date", DAY, "--sensor", SENSOR)
    assert refused.exit_code == 1
    failed = one(dsn, "SELECT failed_step FROM meta.run WHERE status = 'failed'")
    assert failed == "load:VIIRS_NOAA20"
    assert one(dsn, "SELECT count(*) FROM core.hotspot") == 20
    allowed = run_cli("hotspots", "--date", DAY, "--sensor", SENSOR, "--allow-empty")
    assert allowed.exit_code == 0, allowed.output
    assert one(dsn, "SELECT count(*) FROM core.hotspot") == 0
    assert one(dsn, "SELECT version FROM core.hotspot_slice") == "none"


@pytest.mark.db
def test_load_with_nothing_landed_fails_at_the_load_step(
    dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("FIRMS_MAP_KEY")
    result = run_cli("load", "--date", DAY, "--sensor", SENSOR)
    assert result.exit_code == 1
    assert "no landed" in result.output
    assert one(dsn, "SELECT failed_step FROM meta.run") == "load:VIIRS_NOAA20"


@pytest.mark.db
def test_split_fetch_then_load_skips_unlanded_default_sensor(
    dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_firms(monkeypatch, [BODY])
    monkeypatch.setattr(
        hotspots.firms,
        "sensors_for",
        lambda area, day: ("VIIRS_NOAA21", SENSOR),
    )
    fetched = run_cli("fetch", "--date", DAY)
    assert fetched.exit_code == 0, fetched.output
    loaded = run_cli("load", "--date", DAY)
    assert loaded.exit_code == 0, loaded.output
    assert one(dsn, "SELECT count(*) FROM core.hotspot") > 0
    unlanded = one(
        dsn,
        "SELECT counts->'unlanded'->'VIIRS_NOAA21' FROM meta.run "
        "WHERE counts ? 'unlanded'",
    )
    assert unlanded == [DAY]


@pytest.mark.db
def test_unwritable_log_root_exits_1_without_a_run_row(
    dsn: str, env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_firms(monkeypatch, [BODY])
    blocker = env / "logblock"
    blocker.write_text("file, not a directory", encoding="utf-8")
    monkeypatch.setenv("FIRE_EXPOSURE_LOG_ROOT", str(blocker / "logs"))
    result = run_cli("hotspots", "--date", DAY, "--sensor", SENSOR)
    assert result.exit_code == 1
    assert "log file" in result.output
    assert one(dsn, "SELECT count(*) FROM meta.run") == 0


@pytest.mark.db
def test_fail_error_is_suppressed_and_original_failure_printed(
    dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_firms(monkeypatch, [BODY])

    def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError(f"upstream said {FAKE_KEY} is bad")

    def fail_boom(*args: object, **kwargs: object) -> None:
        raise psycopg.OperationalError("connection lost")

    monkeypatch.setattr(hotspots, "replace_slice", boom)
    monkeypatch.setattr(hotspots.runlog, "fail", fail_boom)
    result = run_cli("hotspots", "--date", DAY, "--sensor", SENSOR)
    assert result.exit_code == 1
    assert FAKE_KEY not in result.output
    assert "***" in result.output
    assert not isinstance(result.exception, psycopg.Error)


def test_unreachable_database_exits_1_cleanly(
    env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_firms(monkeypatch, [BODY])
    result = run_cli(
        "hotspots",
        "--date",
        DAY,
        "--sensor",
        SENSOR,
        "--dsn",
        "postgresql://nobody@127.0.0.1:1/none?connect_timeout=2",
    )
    assert result.exit_code == 1
    assert not isinstance(result.exception, psycopg.Error)
