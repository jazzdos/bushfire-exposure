"""Tests for the SP catch-up. No test opens a socket."""

import csv
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import dagster as dg
import psycopg
import pytest
from dagster._utils.schedules import cron_string_iterator
from typer.testing import CliRunner

import exposure_helpers as eh
import test_orchestration
from fire_exposure import catchup
from fire_exposure.cli import build_app, hotspots
from fire_exposure.orchestration import asset_checks, definitions
from fire_exposure.sources import firms

D = date(2026, 7, 10)
NOAA20 = "VIIRS_NOAA20"
NOAA21 = "VIIRS_NOAA21"
SNPP = "VIIRS_SNPP"


def availability_csv(rows: dict[str, tuple[str, str]]) -> str:
    """The data_availability CSV text for `{data_id: (min_date, max_date)}`."""
    lines = ["data_id,min_date,max_date"]
    lines.extend(f"{key},{first},{last}" for key, (first, last) in rows.items())
    return "\n".join(lines) + "\n"


def availability_of(rows: dict[str, tuple[str, str]]) -> firms.Availability:
    return firms.parse_availability(availability_csv(rows))


def add_slice(
    conn: psycopg.Connection[Any],
    sensor: str,
    day: date,
    product: str = "NRT",
    row_count: int = 0,
) -> None:
    """Insert a `core.hotspot_slice` row directly; no hotspot rows are needed."""
    conn.execute(
        "INSERT INTO core.hotspot_slice (sensor, utc_date, product, source, "
        "version, sha256, row_count) VALUES (%s, %s, %s, %s, '2', %s, %s)",
        (sensor, day, product, f"{sensor}_{product}", "0" * 64, row_count),
    )


def test_max_dates_constant() -> None:
    assert catchup.SP_CATCHUP_MAX_DATES == 60


@pytest.mark.db
def test_sp_due_returns_covered_nrt_dates(db_dsn: str) -> None:
    conn = eh.migrated(db_dsn)
    for offset in range(-2, 4):
        add_slice(conn, NOAA20, D + timedelta(days=offset))
    avail = availability_of({"VIIRS_NOAA20_SP": ("2018-04-01", D.isoformat())})
    due = catchup.sp_due(conn, avail, "wa")
    assert due == [D - timedelta(days=2), D - timedelta(days=1), D]


@pytest.mark.db
def test_sp_due_skips_sp_slices_and_uncovered_sensors(db_dsn: str) -> None:
    conn = eh.migrated(db_dsn)
    add_slice(conn, NOAA20, D, product="SP")
    add_slice(conn, NOAA20, D - timedelta(days=1))
    add_slice(conn, NOAA21, D)
    avail = availability_of({"VIIRS_NOAA20_SP": ("2018-04-01", D.isoformat())})
    assert catchup.sp_due(conn, avail, "wa") == [D - timedelta(days=1)]
    assert catchup.sp_due_slices(conn, avail, "wa") == [(D - timedelta(days=1), NOAA20)]
    covered = availability_of({"VIIRS_NOAA21_SP": ("2018-04-01", D.isoformat())})
    assert catchup.sp_due_slices(conn, covered, "wa") == [(D, NOAA21)]


@pytest.mark.db
def test_sp_due_ignores_sensor_outside_its_range(db_dsn: str) -> None:
    conn = eh.migrated(db_dsn)
    add_slice(conn, SNPP, date(2026, 11, 10))
    add_slice(conn, SNPP, date(2026, 11, 2))
    avail = availability_of({"VIIRS_SNPP_SP": ("2018-04-01", "2026-11-20")})
    assert catchup.sp_due_slices(conn, avail, "wa") == [(date(2026, 11, 2), SNPP)]


@pytest.mark.db
def test_sp_due_lists_a_date_once(db_dsn: str) -> None:
    conn = eh.migrated(db_dsn)
    add_slice(conn, NOAA20, D)
    add_slice(conn, NOAA21, D)
    add_slice(conn, SNPP, D)
    avail = availability_of(
        {f"{s}_SP": ("2018-04-01", D.isoformat()) for s in (NOAA20, NOAA21, SNPP)}
    )
    assert catchup.sp_due(conn, avail, "wa") == [D]
    assert len(catchup.sp_due_slices(conn, avail, "wa")) == 3


def test_unknown_area_raises() -> None:
    with pytest.raises(ValueError, match="unknown area"):
        catchup.sp_due(None, {}, "nowhere")  # type: ignore[arg-type]


TODAY = date(2026, 11, 21)
COVER = {"VIIRS_NOAA20_SP": ("2018-04-01", "2026-07-10")}


@pytest.mark.db
def test_overdue_counts_old_nrt_with_sp_coverage(db_dsn: str) -> None:
    conn = eh.migrated(db_dsn)
    add_slice(conn, NOAA20, date(2026, 3, 1))
    assert catchup.nrt_overdue_count(conn, availability_of(COVER), "wa", TODAY) == 1


@pytest.mark.db
def test_overdue_is_zero_once_the_slice_is_sp(db_dsn: str) -> None:
    conn = eh.migrated(db_dsn)
    add_slice(conn, NOAA20, date(2026, 3, 1), product="SP")
    assert catchup.nrt_overdue_count(conn, availability_of(COVER), "wa", TODAY) == 0


@pytest.mark.db
def test_overdue_ignores_recent_slices(db_dsn: str) -> None:
    conn = eh.migrated(db_dsn)
    add_slice(conn, NOAA20, date(2026, 5, 21))
    assert catchup.nrt_overdue_count(conn, availability_of(COVER), "wa", TODAY) == 0


@pytest.mark.db
def test_overdue_needs_sp_coverage(db_dsn: str) -> None:
    conn = eh.migrated(db_dsn)
    add_slice(conn, NOAA20, date(2026, 3, 1))
    assert catchup.nrt_overdue_count(conn, availability_of({}), "wa", TODAY) == 0


FAKE_KEY = "FAKEKEY0123456789"
CLI_DAY = date(2019, 10, 1)
SP_FIXTURE = Path(__file__).parent / "fixtures" / "firms" / "viirs_noaa20_sp.csv"
SP_BODY = SP_FIXTURE.read_text(encoding="utf-8")
SP_HEADER_ONLY = SP_BODY.splitlines(keepends=True)[0]
CLI_AVAILABILITY = {
    "VIIRS_NOAA20_SP": ("2018-04-01", "2026-07-31"),
    "VIIRS_NOAA20_NRT": ("2026-06-01", "2026-11-20"),
}


class FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def read(self) -> bytes:
        return self._body


class FakeSources:
    """Serves the availability CSV and one configured body per source."""

    def __init__(self, bodies: dict[str, str]) -> None:
        self.bodies = bodies
        self.calls: list[str] = []

    def __call__(self, url: str, timeout: float) -> FakeResponse:
        self.calls.append(url)
        if "data_availability" in url:
            return FakeResponse(availability_csv(CLI_AVAILABILITY).encode())
        source = url.split("/area/csv/", 1)[1].split("/")[1]
        if source not in self.bodies:
            raise AssertionError(f"unexpected source {source}")
        return FakeResponse(self.bodies[source].encode("utf-8"))

    @property
    def area_calls(self) -> list[str]:
        return [url for url in self.calls if "/area/csv/" in url]


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setenv("FIRE_EXPOSURE_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("FIRE_EXPOSURE_LOG_ROOT", str(tmp_path / "logs"))
    monkeypatch.setenv("FIRMS_MAP_KEY", FAKE_KEY)
    monkeypatch.delenv("FIRE_EXPOSURE_DSN", raising=False)
    return tmp_path


def install(monkeypatch: pytest.MonkeyPatch, bodies: dict[str, str]) -> FakeSources:
    fake = FakeSources(bodies)
    monkeypatch.setattr(hotspots, "OPENER", fake)
    return fake


def run_cli(*args: str) -> Any:
    return CliRunner().invoke(build_app(), list(args))


@pytest.fixture
def seeded(db_dsn: str, env: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """A migrated database with an NRT slice, a loaded building, the DSN set."""
    with open(SP_FIXTURE, newline="", encoding="utf-8") as handle:
        first = next(csv.DictReader(handle))
    conn = eh.migrated(db_dsn)
    conn.autocommit = True
    row = conn.execute(
        "SELECT ST_X(g), ST_Y(g) FROM (SELECT ST_Transform("
        "ST_SetSRID(ST_MakePoint(%s, %s), 4326), 9473) AS g) AS s",
        (float(first["longitude"]), float(first["latitude"])),
    ).fetchone()
    assert row is not None
    x, y = row
    conn.execute(
        "INSERT INTO ref.postal_area (poa_code_2021, geom) "
        "VALUES ('6258', ST_Multi(ST_GeomFromText(%s, 9473)))",
        (eh.square(x, y, 20000),),
    )
    eh.add_mesh_block(
        conn, "50000000001", "6258", dwellings=3, geom=eh.square(x, y, 5000)
    )
    vid = eh.add_building_version(conn, date(2026, 11, 1))
    eh.add_building(conn, vid, 1, eh.point(x + 300, y), "50000000001")
    eh.mark_loaded(conn, vid)
    add_slice(conn, NOAA20, CLI_DAY)
    conn.close()
    monkeypatch.setenv("FIRE_EXPOSURE_DSN", db_dsn)
    return db_dsn


def scalar(dsn: str, query: str) -> Any:
    with psycopg.connect(dsn) as conn:
        row = conn.execute(query).fetchone()
    assert row is not None
    return row[0]


HISTORY_COUNT = (
    "SELECT count(*) FROM mart.exposure_history_version WHERE utc_date = '2019-10-01'"
)
SLICE = "SELECT product, row_count FROM core.hotspot_slice"


def test_help_lists_sp_catchup() -> None:
    result = run_cli("--help")
    assert result.exit_code == 0
    assert "sp-catchup" in result.output


def test_sp_catchup_needs_a_dsn(env: Path) -> None:
    result = run_cli("sp-catchup")
    assert result.exit_code == 2
    assert "a database DSN is required" in result.output


def test_sp_catchup_needs_a_key(env: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FIRMS_MAP_KEY")
    result = run_cli("sp-catchup", "--dsn", "postgresql:///unused")
    assert result.exit_code == 2
    assert "the FIRMS key is required: set FIRMS_MAP_KEY" in result.output


def test_sp_catchup_rejects_an_unknown_area(env: Path) -> None:
    result = run_cli("sp-catchup", "--dsn", "postgresql:///unused", "--area", "x")
    assert result.exit_code == 2
    assert "unknown area" in result.output


@pytest.mark.db
def test_sp_catchup_replaces_nrt_and_recomputes_exposure(
    seeded: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    baseline = run_cli("exposure", "--date", CLI_DAY.isoformat())
    assert baseline.exit_code == 0, baseline.output
    before = scalar(seeded, HISTORY_COUNT)
    install(monkeypatch, {"VIIRS_NOAA20_SP": SP_BODY})
    result = run_cli("sp-catchup")
    assert result.exit_code == 0, result.output
    assert "2019-10-01" in result.output
    assert "1 dates due" in result.output
    assert scalar(seeded, SLICE) == "SP"
    assert scalar(seeded, "SELECT row_count FROM core.hotspot_slice") == 20
    assert scalar(seeded, HISTORY_COUNT) == before + 1
    assert FAKE_KEY not in result.output


@pytest.mark.db
def test_sp_catchup_with_an_empty_sp_body_clears_the_due_date(
    seeded: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    install(monkeypatch, {"VIIRS_NOAA20_SP": SP_HEADER_ONLY})
    result = run_cli("sp-catchup")
    assert result.exit_code == 0, result.output
    assert scalar(seeded, SLICE) == "SP"
    assert scalar(seeded, "SELECT row_count FROM core.hotspot_slice") == 0
    with psycopg.connect(seeded) as conn:
        avail = availability_of(CLI_AVAILABILITY)
        assert catchup.sp_due(conn, avail, "wa") == []


@pytest.mark.db
def test_sp_catchup_dry_run_changes_nothing(
    seeded: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = install(monkeypatch, {})
    result = run_cli("sp-catchup", "--dry-run")
    assert result.exit_code == 0, result.output
    assert "2019-10-01" in result.output
    assert scalar(seeded, SLICE) == "NRT"
    assert scalar(seeded, "SELECT count(*) FROM meta.run") == 0
    assert fake.area_calls == []


@pytest.mark.db
@pytest.mark.parametrize("body", ["Invalid MAP_KEY.", None])
def test_sp_catchup_reports_a_failed_fetch_and_keeps_the_slice(
    seeded: str, env: Path, monkeypatch: pytest.MonkeyPatch, body: str | None
) -> None:
    if body is None:

        def boom(url: str, timeout: float) -> FakeResponse:
            if "data_availability" in url:
                return FakeResponse(availability_csv(CLI_AVAILABILITY).encode())
            raise OSError(f"connection reset for {url}")

        monkeypatch.setattr(hotspots, "OPENER", boom)
    else:
        install(monkeypatch, {"VIIRS_NOAA20_SP": body})
    monkeypatch.setattr(firms.time, "sleep", lambda seconds: None)
    result = run_cli("sp-catchup")
    assert result.exit_code == 1
    assert result.output.strip()
    assert scalar(seeded, SLICE) == "NRT"
    assert "still due: 2019-10-01 VIIRS_NOAA20" in result.output
    assert FAKE_KEY not in result.output
    log = (env / "logs" / hotspots.LOG_NAME).read_text(encoding="utf-8")
    assert FAKE_KEY not in log
    assert "still due after the run" in log


@pytest.mark.db
def test_sp_catchup_names_the_recovery_when_the_recompute_fails(
    seeded: str, env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fire_exposure.cli import sp_catchup

    def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("recompute broke")

    install(monkeypatch, {"VIIRS_NOAA20_SP": SP_BODY})
    monkeypatch.setattr(sp_catchup, "compute_exposure", boom)
    result = run_cli("sp-catchup")
    assert result.exit_code == 1
    assert scalar(seeded, SLICE) == "SP"
    assert "fire-exposure exposure --date 2019-10-01" in result.output
    assert FAKE_KEY not in result.output
    log = (env / "logs" / hotspots.LOG_NAME).read_text(encoding="utf-8")
    assert "fire-exposure exposure --date 2019-10-01" in log
    assert FAKE_KEY not in log


# --- Dagster schedule and check ------------------------------------------------

# Re-exported so pytest finds the database-backed fixtures in this module.
bare = test_orchestration.bare


@pytest.fixture
def alert_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """The alert resource reads these at resolution time, though no test sends."""
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://hooks.example/unused")
    monkeypatch.setenv("KUMA_PUSH_URL", "https://kuma.example/unused")


class AvailabilityOnly:
    """An opener that serves only the availability CSV."""

    def __init__(self, rows: dict[str, tuple[str, str]]) -> None:
        self.body = availability_csv(rows).encode()
        self.calls: list[str] = []

    def __call__(self, url: str, timeout: float) -> FakeResponse:
        self.calls.append(url)
        if "data_availability" not in url:
            raise AssertionError(f"unexpected request {url!r}")
        return FakeResponse(self.body)


def test_sp_catchup_schedule_metadata() -> None:
    schedule = definitions.sp_catchup
    assert schedule.cron_schedule == "23 4 * * 0"
    assert schedule.execution_timezone == "UTC"
    assert schedule.default_status == dg.DefaultScheduleStatus.STOPPED
    assert schedule.job_name == "sp_catchup_assets"
    assert definitions.defs.resolve_job_def("sp_catchup_assets") is not None
    start = datetime(2026, 11, 21, tzinfo=UTC)
    ticks = cron_string_iterator(start.timestamp(), "23 4 * * 0", "UTC")
    fires = [next(ticks) for _ in range(3)]
    assert fires == [
        datetime(2026, 11, 22, 4, 23, tzinfo=UTC),
        datetime(2026, 11, 29, 4, 23, tzinfo=UTC),
        datetime(2026, 12, 6, 4, 23, tzinfo=UTC),
    ]
    assert all(fire.weekday() == 6 for fire in fires)


@pytest.mark.db
def test_sp_catchup_schedule_caps_at_sixty_oldest_first(
    bare: test_orchestration.Orch, alert_env: None
) -> None:
    first = date(2026, 1, 1)
    with psycopg.connect(bare.dsn, autocommit=True) as conn:
        for offset in range(75):
            add_slice(conn, NOAA20, first + timedelta(days=offset))
    fake = AvailabilityOnly({"VIIRS_NOAA20_SP": ("2018-04-01", "2026-07-31")})
    resources = {**definitions.RESOURCES, "opener": fake}
    scoped = dg.Definitions(
        assets=definitions.ALL_ASSETS,
        jobs=[definitions.sp_catchup_job],
        schedules=[definitions.sp_catchup],
        resources=resources,
    )
    context = dg.build_schedule_context(
        instance=dg.DagsterInstance.ephemeral(),
        scheduled_execution_time=datetime(2026, 11, 22, 4, 23, tzinfo=UTC),
        resources=resources,
        repository_def=scoped.get_repository_def(),
    )
    data = definitions.sp_catchup.evaluate_tick(context)
    requests = list(data.run_requests)
    expected = [(first + timedelta(days=n)).isoformat() for n in range(60)]
    assert [r.partition_key for r in requests] == expected
    for request in requests:
        assert request.tags["dagster/partition"] == request.partition_key
        assert request.run_key == f"sp:{request.partition_key}@2026-11-22"
    assert len({r.run_key for r in requests}) == 60
    assert len(fake.calls) == 1
    assert bare.key_marker not in str(requests)
    assert bare.key_marker not in str([r.run_config for r in requests])


def _run_check(resources: dict[str, Any]) -> dg.AssetCheckResult:
    context = dg.build_asset_check_context(resources=resources)
    result = asset_checks.nrt_overdue(context)
    assert isinstance(result, dg.AssetCheckResult)
    return result


@pytest.mark.db
def test_nrt_overdue_check_warns_then_passes(
    bare: test_orchestration.Orch, alert_env: None
) -> None:
    old = datetime.now(UTC).date() - timedelta(days=245)
    with psycopg.connect(bare.dsn, autocommit=True) as conn:
        add_slice(conn, NOAA20, old)
    fake = AvailabilityOnly(
        {"VIIRS_NOAA20_SP": ("2018-04-01", (old + timedelta(days=30)).isoformat())}
    )
    resources = {**definitions.RESOURCES, "opener": fake}
    result = _run_check(resources)
    assert result.passed is False
    assert result.severity == dg.AssetCheckSeverity.WARN
    assert result.metadata["count"].value == 1
    with psycopg.connect(bare.dsn, autocommit=True) as conn:
        conn.execute(
            "UPDATE core.hotspot_slice SET product = 'SP', source = 'VIIRS_NOAA20_SP'"
        )
    result = _run_check(resources)
    assert result.passed is True
    assert result.metadata["count"].value == 0
    assert bare.key_marker not in str(result)


def test_nrt_overdue_check_is_advisory_and_outside_all_checks() -> None:
    spec = next(iter(asset_checks.nrt_overdue.check_specs))
    assert spec.name == "nrt_overdue"
    assert spec.blocking is False
    assert spec.asset_key.to_user_string() == "hotspots"
    assert asset_checks.nrt_overdue not in asset_checks.ALL_CHECKS
    assert asset_checks.nrt_overdue in asset_checks.SP_CHECKS
    graph = definitions.defs.resolve_asset_graph()
    assert "nrt_overdue" in {k.name for k in graph.asset_check_keys}


def test_sp_catchup_walkthrough_has_required_headings_in_order() -> None:
    path = (
        Path(__file__).resolve().parents[1]
        / "docs"
        / "walkthroughs"
        / "36-sp-catchup.md"
    )
    text = path.read_text(encoding="utf-8")
    assert "—" not in text
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == [
        "## What changed",
        "## Why",
        "## How to check",
        "## Likely questions",
    ]
