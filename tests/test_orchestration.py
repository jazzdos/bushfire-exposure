"""Tests for the Dagster orchestration layer. No test opens a socket."""

import csv
import importlib.metadata
import json
import os
import re
import subprocess
import sys
import tomllib
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import dagster as dg
import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

import exposure_helpers as eh
from fire_exposure import heat_mask
from fire_exposure.orchestration import definitions, steps
from fire_exposure.orchestration.resources import Database, DataPaths

REPO = Path(__file__).resolve().parent.parent
PYPROJECT = REPO / "pyproject.toml"
ORCHESTRATION = REPO / "src" / "fire_exposure" / "orchestration"
FIXTURE = Path(__file__).parent / "fixtures" / "firms" / "viirs_noaa20_nrt.csv"
DAY = "2026-11-18"


def _dependency_specs() -> dict[str, str]:
    data = tomllib.loads(PYPROJECT.read_text())
    specs: dict[str, str] = {}
    for dependency in data["project"]["dependencies"]:
        name = re.split("[=<>!~\\[ ;]", dependency, maxsplit=1)[0]
        specs[name] = dependency.replace(" ", "")
    return specs


def test_dagster_packages_pinned_to_paired_minor_series() -> None:
    specs = _dependency_specs()
    core = re.fullmatch("dagster==1[.]([0-9]+)[.][*]", specs.get("dagster", ""))
    webserver = re.fullmatch(
        "dagster-webserver==1[.]([0-9]+)[.][*]", specs.get("dagster-webserver", "")
    )
    postgres = re.fullmatch(
        "dagster-postgres==0[.]([0-9]+)[.][*]", specs.get("dagster-postgres", "")
    )
    assert core, specs.get("dagster")
    assert webserver, specs.get("dagster-webserver")
    assert postgres, specs.get("dagster-postgres")

    assert core.group(1) == webserver.group(1)
    assert int(postgres.group(1)) == int(core.group(1)) + 16

    minor = int(core.group(1))
    assert importlib.metadata.version("dagster").startswith(f"1.{minor}.")
    assert importlib.metadata.version("dagster-webserver").startswith(f"1.{minor}.")
    assert importlib.metadata.version("dagster-postgres").startswith(f"0.{minor + 16}.")


# --- definitions and graph ---------------------------------------------------


def test_definitions_validate_exits_zero(tmp_path: Path) -> None:
    home = tmp_path / "dagster_home"
    home.mkdir()
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("FIRMS_MAP_KEY", "FIRE_EXPOSURE_DSN")
    }
    env["DAGSTER_HOME"] = str(home)
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "dagster",
            "definitions",
            "validate",
            "-m",
            "fire_exposure.orchestration.definitions",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert proc.returncode == 0, proc.stderr


def test_secret_resources_are_env_vars() -> None:
    dsn = definitions.RESOURCES["database"].dsn
    key = definitions.RESOURCES["firms_key"].map_key
    assert isinstance(dsn, dg.EnvVar)
    assert dsn.env_var_name == "FIRE_EXPOSURE_DSN"
    assert isinstance(key, dg.EnvVar)
    assert key.env_var_name == "FIRMS_MAP_KEY"


def _dep_names(asset: dg.AssetsDefinition) -> set[str]:
    spec = asset.specs_by_key[asset.key]
    return {dep.asset_key.to_user_string() for dep in spec.deps}


def test_partitions_and_asset_graph() -> None:
    daily = definitions.DAILY
    assert daily.get_first_partition_key() == "2020-07-01"
    assert daily.timezone == "UTC"
    by_name = {a.key.to_user_string(): a for a in definitions.ALL_ASSETS}
    for name in ("firms_raw", "hotspots", "exposure_daily"):
        assert by_name[name].partitions_def == daily
    for name in ("abs_layers", "osm_buildings"):
        assert by_name[name].partitions_def is None
    assert _dep_names(by_name["hotspots"]) == {"firms_raw"}
    assert _dep_names(by_name["exposure_daily"]) == {
        "hotspots",
        "abs_layers",
        "osm_buildings",
    }
    assert definitions.static_heat_source in definitions.ALL_ASSETS
    heat = by_name["static_heat_source"]
    assert heat.partitions_def is None
    assert _dep_names(heat) == set()


def test_heat_mask_job_selects_only_the_mask_asset() -> None:
    assert definitions.heat_mask_job in definitions.defs.jobs
    job = definitions.defs.resolve_job_def("heat_mask_job")
    assert {k.to_user_string() for k in job.asset_layer.executable_asset_keys} == {
        "static_heat_source"
    }
    assert len(definitions.ALL_ASSETS) == 7
    assert len(definitions.defs.jobs or []) == 6


def _tick(schedule: dg.ScheduleDefinition, when: datetime) -> Any:
    ctx = dg.build_schedule_context(
        instance=dg.DagsterInstance.ephemeral(),
        scheduled_execution_time=when,
        repository_def=definitions.defs.get_repository_def(),
    )
    return schedule.evaluate_tick(ctx)


def test_daily_refresh_requests_five_previous_utc_dates() -> None:
    data = _tick(definitions.daily_refresh, datetime(2026, 11, 21, 2, 17, tzinfo=UTC))
    requests = list(data.run_requests)
    keys = [r.partition_key for r in requests]
    assert keys == [f"2026-11-{d}" for d in range(16, 21)]
    for request in requests:
        assert request.tags["dagster/partition"] == request.partition_key
        extra = {tag for tag in request.tags if not tag.startswith("dagster/")}
        assert extra == {"fire_exposure/tick_date"}
        assert request.tags["fire_exposure/tick_date"] == "2026-11-21"
    run_keys = [r.run_key for r in requests]
    assert len(set(run_keys)) == 5
    assert all("2026-11-21" in k for k in run_keys)

    plus8 = timezone(timedelta(hours=8))
    data = _tick(definitions.daily_refresh, datetime(2026, 1, 1, 0, 5, tzinfo=plus8))
    keys = [r.partition_key for r in data.run_requests]
    assert keys == [
        "2025-12-26",
        "2025-12-27",
        "2025-12-28",
        "2025-12-29",
        "2025-12-30",
    ]

    assert definitions.daily_refresh.cron_schedule == "17 2 * * *"
    assert definitions.daily_refresh.execution_timezone == "UTC"


def test_osm_monthly_schedule() -> None:
    schedule = definitions.osm_monthly
    assert schedule.cron_schedule == "41 3 3 * *"
    assert schedule.execution_timezone == "UTC"
    graph = definitions.defs.resolve_asset_graph()
    assert definitions.osm_job.selection.resolve(graph) == {
        dg.AssetKey("osm_buildings")
    }
    data = _tick(schedule, datetime(2026, 12, 3, 3, 41, tzinfo=UTC))
    requests = list(data.run_requests)
    assert len(requests) == 1
    config = requests[0].run_config["ops"]["osm_buildings"]["config"]
    assert config["threshold_mb"] == 1500.0


# --- step helpers ------------------------------------------------------------


def test_run_kind_maps_dagster_tags() -> None:
    assert steps.run_kind({"dagster/backfill": "x", "dagster/schedule_name": "s"}) == (
        "backfill"
    )
    assert steps.run_kind({"dagster/schedule_name": "daily_refresh"}) == "daily"
    assert steps.run_kind({}) == "manual"
    assert steps.run_kind({"dagster/partition": "2026-11-18"}) == "manual"


def test_scrub_masks_dsn_password_and_key() -> None:
    dsn = "host=db.example port=5432 user=bob password=hunter2pass dbname=fire"
    secrets = [*steps.dsn_secrets(dsn), "KEY123abc"]
    assert "hunter2pass" in secrets
    text = f"could not connect with {dsn}: bad password hunter2pass, key KEY123abc"
    scrubbed = steps.scrub(text, secrets)
    assert "hunter2pass" not in scrubbed
    assert "KEY123abc" not in scrubbed
    assert "***" in scrubbed
    assert steps.scrub("nothing here", ["", "x" * 5]) == "nothing here"
    assert steps.dsn_secrets("not a ::: dsn") == ["not a ::: dsn"]


def test_failures_scrubbed_keeps_secret_out_of_event_log() -> None:
    marker = "secretmarker" + uuid.uuid4().hex

    @dg.asset
    def leaky() -> None:
        with steps.failures_scrubbed([marker]):
            raise RuntimeError(f"boom {marker}")

    instance = dg.DagsterInstance.ephemeral()
    result = dg.materialize([leaky], instance=instance, raise_on_error=False)
    assert not result.success
    logs = [dg.serialize_value(e) for e in instance.all_logs(result.run_id)]
    assert all(marker not in line for line in logs)
    assert any("***" in line for line in logs)


class FakeResponse:
    def __init__(self, body: bytes = b"", headers: dict[str, str] | None = None):
        self._body = body
        self.status = 200
        self.headers = headers or {}

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def read(self) -> bytes:
        return self._body


class FakeHeadOpener:
    """Answers every HEAD with a large Content-Length and records requests."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def __call__(self, target: Any, timeout: float = 0) -> FakeResponse:
        if isinstance(target, urllib.request.Request):
            self.calls.append((target.get_method(), target.full_url))
        else:
            self.calls.append(("GET", str(target)))
        return FakeResponse(headers={"Content-Length": "300000000"})


def test_abs_layers_refuses_over_threshold_without_get(tmp_path: Path) -> None:
    opener = FakeHeadOpener()
    instance = dg.DagsterInstance.ephemeral()
    result = dg.materialize(
        [definitions.abs_layers],
        resources={
            "database": Database(dsn="host=unused"),
            "paths": DataPaths(
                data_root=str(tmp_path / "data"), log_root=str(tmp_path / "logs")
            ),
            "opener": opener,
        },
        instance=instance,
        raise_on_error=False,
    )
    assert not result.success
    assert opener.calls
    assert [c for c in opener.calls if c[0] == "GET"] == []
    logs = " ".join(dg.serialize_value(e) for e in instance.all_logs(result.run_id))
    assert "refusing to download" in logs


def test_osm_buildings_materializes_skip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def skipped(*args: object, **kwargs: object) -> tuple[str, str, None]:
        return "skipping: nothing downloaded", "australia-261121.osm.pbf", None

    monkeypatch.setattr(steps, "refresh_osm", skipped)
    result = dg.materialize(
        [definitions.osm_buildings],
        resources={
            "database": Database(dsn="host=unused"),
            "paths": DataPaths(
                data_root=str(tmp_path / "data"), log_root=str(tmp_path / "logs")
            ),
            "opener": None,
        },
        instance=dg.DagsterInstance.ephemeral(),
    )
    assert result.success
    events = result.get_asset_materialization_events()
    assert len(events) == 1
    metadata = events[0].materialization.metadata
    assert {k: v.value for k, v in metadata.items()} == {
        "extract": "australia-261121.osm.pbf",
        "action": "skipped",
    }


def test_orchestration_has_no_sql() -> None:
    pattern = re.compile(r"(?<![A-Za-z_])(SELECT|INSERT|DELETE)(?![A-Za-z_])")
    scanned = set()
    for path in ORCHESTRATION.rglob("*"):
        if "__pycache__" in path.parts or not path.is_file():
            continue
        scanned.add(path.name)
        assert pattern.search(path.read_text()) is None, path.name
    assert {"definitions.py", "resources.py", "steps.py"} <= scanned


# --- database-backed runs ----------------------------------------------------


class FakeFirms:
    """Serves availability and the NRT fixture; records calls and key leaks."""

    def __init__(self, key_marker: str) -> None:
        self.key_marker = key_marker
        self.calls: list[str] = []
        self.key_seen = False
        self.body = FIXTURE.read_text(encoding="utf-8")

    def __call__(self, url: str, timeout: float) -> FakeResponse:
        self.calls.append(url)
        if self.key_marker in url:
            self.key_seen = True
        if "data_availability" in url:
            text = "data_id,min_date,max_date\nVIIRS_NOAA20_NRT,2026-01-01,2026-11-20\n"
            return FakeResponse(text.encode())
        assert "/area/csv/" in url
        return FakeResponse(self.body.encode("utf-8"))


@dataclass
class Orch:
    dsn: str
    key_marker: str
    dsn_marker: str
    fake: FakeFirms
    resources: dict[str, Any]


def _daily(orch: Orch, instance: dg.DagsterInstance | None = None) -> Any:
    by_name = {a.key.to_user_string(): a for a in definitions.ALL_ASSETS}
    instance = instance or dg.DagsterInstance.ephemeral()
    result = dg.materialize(
        definitions.ALL_ASSETS,
        selection=[
            by_name["firms_raw"],
            by_name["hotspots"],
            by_name["exposure_daily"],
        ],
        partition_key=DAY,
        resources=orch.resources,
        instance=instance,
    )
    return result, instance


@pytest.fixture
def bare(db_dsn: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Orch:
    """A migrated database and the real EnvVar resources, with a fake opener."""
    eh.migrated(db_dsn).close()
    key_marker = "fxkeymarker" + uuid.uuid4().hex
    dsn_marker = "fxdsnmarker_" + uuid.uuid4().hex
    marked = make_conninfo(db_dsn, application_name=dsn_marker)
    monkeypatch.setenv("FIRE_EXPOSURE_DSN", marked)
    monkeypatch.setenv("FIRMS_MAP_KEY", key_marker)
    monkeypatch.setenv("FIRE_EXPOSURE_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("FIRE_EXPOSURE_LOG_ROOT", str(tmp_path / "logs"))
    # Resolving every resource (as the alert sensor does) needs the site env vars too.
    for name, value in {
        "FIRE_EXPOSURE_SITE_BUCKET": "unused-bucket",
        "FIRE_EXPOSURE_SITE_DISTRIBUTION_ID": "UNUSED",
        "FIRE_EXPOSURE_SITE_REGION": "ap-southeast-2",
        "SITE_AWS_ACCESS_KEY_ID": "not-a-real-key-id",
        "SITE_AWS_SECRET_ACCESS_KEY": "not-a-real-secret",
    }.items():
        monkeypatch.setenv(name, value)
    fake = FakeFirms(key_marker)
    return Orch(
        db_dsn,
        key_marker,
        dsn_marker,
        fake,
        {**definitions.RESOURCES, "opener": fake},
    )


@pytest.fixture
def orch(bare: Orch) -> Orch:
    with open(FIXTURE, newline="", encoding="utf-8") as handle:
        first = next(csv.DictReader(handle))
    lat, lon = float(first["latitude"]), float(first["longitude"])
    with psycopg.connect(bare.dsn, autocommit=True) as conn:
        row = conn.execute(
            "SELECT ST_X(g), ST_Y(g) FROM (SELECT ST_Transform("
            "ST_SetSRID(ST_MakePoint(%s, %s), 4326), 9473) AS g) AS s",
            (lon, lat),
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
    return bare


def _scalar(dsn: str, query: str, params: tuple[Any, ...] = ()) -> Any:
    with psycopg.connect(dsn, autocommit=True) as conn:
        row = conn.execute(query, params).fetchone()
    assert row is not None
    return row[0]


@pytest.mark.db
def test_materialize_partition_fills_hotspot_and_mart(orch: Orch) -> None:
    result, _ = _daily(orch)
    assert result.success
    with open(FIXTURE, newline="", encoding="utf-8") as handle:
        expected = len(list(csv.DictReader(handle)))
    assert expected == 20
    assert _scalar(orch.dsn, "SELECT count(*) FROM core.hotspot") == expected
    for radius in (5000, 10000):
        assert radius in eh.RADII
    exposed = _scalar(
        orch.dsn,
        "SELECT buildings_exposed FROM mart.exposure_daily "
        "WHERE utc_date = %s AND poa_code_2021 = '6258' AND radius_m = 1000",
        (date.fromisoformat(DAY),),
    )
    assert exposed == 1


@pytest.mark.db
def test_secret_markers_absent_from_run_config_and_event_log(orch: Orch) -> None:
    result, instance = _daily(orch)
    assert result.success
    markers = (orch.key_marker, orch.dsn_marker)
    texts = [json.dumps(result.dagster_run.run_config)]
    texts += [dg.serialize_value(e) for e in instance.all_logs(result.run_id)]
    texts.append(dg.serialize_value(instance.get_run_by_id(result.run_id)))
    for text in texts:
        for marker in markers:
            assert marker not in text
    assert orch.fake.key_seen
    count = _scalar(
        orch.dsn,
        "SELECT count(*) FROM meta.run WHERE counts->>'dagster_run_id' = %s",
        (result.run_id,),
    )
    assert count == 3


CHECKSUM_TABLES = (
    ("core", "hotspot"),
    ("core", "hotspot_slice"),
    ("mart", "exposure_daily"),
    ("mart", "exposure_computed"),
    ("mart", "exposure_history"),
    ("mart", "exposure_history_version"),
)


def _checksums(dsn: str) -> dict[str, tuple[int, str]]:
    out: dict[str, tuple[int, str]] = {}
    with psycopg.connect(dsn, autocommit=True) as conn:
        for schema, table in CHECKSUM_TABLES:
            query = sql.SQL(
                "SELECT count(*), md5(coalesce(string_agg(t::text, '|' "
                "ORDER BY t::text), '')) FROM {} AS t"
            ).format(sql.Identifier(schema, table))
            row = conn.execute(query).fetchone()
            assert row is not None
            out[f"{schema}.{table}"] = (row[0], row[1])
    return out


@pytest.mark.db
def test_rerun_same_partition_leaves_checksums_unchanged(orch: Orch) -> None:
    # meta.run and meta.fetch_log are excluded: every run appends a run row and a
    # fetch row by design, and the raw landing tree likewise gains a stamp
    # directory.
    first, _ = _daily(orch)
    assert first.success
    before = _checksums(orch.dsn)
    for name in (
        "core.hotspot",
        "mart.exposure_daily",
        "mart.exposure_history_version",
    ):
        assert before[name][0] > 0, name
    runs_before = _scalar(orch.dsn, "SELECT count(*) FROM meta.run")
    second, _ = _daily(orch)
    assert second.success
    assert _checksums(orch.dsn) == before
    assert _scalar(orch.dsn, "SELECT count(*) FROM meta.run") == runs_before + 3
    action = _scalar(
        orch.dsn,
        "SELECT counts->'loaded'->'VIIRS_NOAA20'->>'action' FROM meta.run "
        "WHERE counts ? 'loaded' ORDER BY started_at DESC LIMIT 1",
    )
    assert action == "unchanged"


@pytest.mark.db
def test_exposure_failure_marks_meta_run_failed(bare: Orch) -> None:
    result = dg.materialize(
        definitions.ALL_ASSETS,
        selection=[definitions.exposure_daily],
        partition_key=DAY,
        resources=bare.resources,
        instance=dg.DagsterInstance.ephemeral(),
        raise_on_error=False,
    )
    assert not result.success
    row = _scalar(
        bare.dsn,
        "SELECT count(*) FROM meta.run WHERE status = 'failed' "
        "AND failed_step = 'exposure'",
    )
    assert row == 1


@pytest.mark.db
def test_static_heat_source_materializes_mask_and_logs_run(bare: Orch) -> None:
    x, y = eh.X0 + 500, eh.Y0 + 500
    with psycopg.connect(bare.dsn, autocommit=True) as conn:
        days = [date(2026, m, d) for m in range(1, 5) for d in range(1, 6)]
        for day in days:
            eh.add_hotspot(conn, f"mask-{day}", x, y, day=day)
    result = dg.materialize(
        [definitions.static_heat_source],
        resources=bare.resources,
        instance=dg.DagsterInstance.ephemeral(),
    )
    assert result.success
    (event,) = result.get_asset_materialization_events()
    meta = event.materialization.metadata
    with psycopg.connect(bare.dsn, autocommit=True) as conn:
        checksum, count = heat_mask.mask_checksum(conn)
    assert meta["cells"].value == 1 == count
    assert meta["checksum"].value == checksum
    assert _scalar(bare.dsn, "SELECT count(*) FROM ref.static_heat_source") == 1
    row = _scalar(
        bare.dsn,
        "SELECT count(*) FROM meta.run WHERE kind = 'manual' "
        "AND partition_date IS NULL AND status = 'succeeded' AND run_id = %s",
        (meta["meta_run_id"].value,),
    )
    assert row == 1


def test_static_heat_source_failure_hides_dsn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    password = "pw" + uuid.uuid4().hex
    dsn = f"postgresql://nobody:{password}@localhost:1/nonexistent"
    monkeypatch.setenv("FIRE_EXPOSURE_DSN", dsn)
    monkeypatch.setenv("FIRMS_MAP_KEY", "unused")
    monkeypatch.setenv("FIRE_EXPOSURE_DATA_ROOT", str(tmp_path / "data"))
    monkeypatch.setenv("FIRE_EXPOSURE_LOG_ROOT", str(tmp_path / "logs"))
    instance = dg.DagsterInstance.ephemeral()
    result = dg.materialize(
        [definitions.static_heat_source],
        resources=definitions.RESOURCES,
        instance=instance,
        raise_on_error=False,
    )
    assert not result.success
    logs = [dg.serialize_value(e) for e in instance.all_logs(result.run_id)]
    assert logs
    assert all(password not in line and dsn not in line for line in logs)


def test_walkthrough_has_required_headings_in_order() -> None:
    path = (
        Path(__file__).resolve().parents[1] / "docs" / "walkthroughs" / "21-dagster.md"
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
    for dist in ("dagster", "dagster-postgres"):
        series = ".".join(importlib.metadata.version(dist).split(".")[:2])
        assert series in text
