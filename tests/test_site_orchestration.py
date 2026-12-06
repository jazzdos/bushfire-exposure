"""Tests for the site asset, its resource and the site_after_daily sensor.

Nothing here touches AWS: a fake ObjectStore stands in for S3 and CloudFront.
"""

import hashlib
import json
import tempfile
import uuid
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import dagster as dg
import pytest

import exposure_helpers as eh
from fire_exposure import s3
from fire_exposure.exposure import compute_exposure
from fire_exposure.orchestration import definitions, steps
from fire_exposure.orchestration.resources import Database, Site
from fire_exposure.publish import PublishResult
from test_publish import add_postal_areas

TICK = date(2026, 12, 6)
FINISHED = dg.DagsterRunStatus.SUCCESS
SECRET_ID = "not-a-real-key-id"
SECRET_KEY = "not-a-real-secret"


# --- fake store and run builders ---------------------------------------------


class FakeStore:
    """In-memory ObjectStore that records every call."""

    def __init__(self, fail_with: str | None = None) -> None:
        self.objects: dict[str, tuple[bytes, str, str]] = {}
        self.invalidations: list[tuple[str, tuple[str, ...], str]] = []
        self.deleted: list[str] = []
        self.fail_with = fail_with

    def list_etags(self, bucket: str) -> dict[str, str]:
        if self.fail_with:
            raise RuntimeError(self.fail_with)
        return {k: hashlib.md5(v[0]).hexdigest() for k, v in self.objects.items()}

    def put_object(
        self,
        bucket: str,
        key: str,
        body: bytes,
        *,
        content_type: str,
        cache_control: str,
    ) -> None:
        self.objects[key] = (body, content_type, cache_control)

    def delete_objects(self, bucket: str, keys: Sequence[str]) -> None:
        self.deleted.extend(keys)
        for key in keys:
            self.objects.pop(key, None)

    def create_invalidation(
        self, distribution_id: str, paths: Sequence[str], caller_reference: str
    ) -> None:
        self.invalidations.append((distribution_id, tuple(paths), caller_reference))


def add_run(
    instance: dg.DagsterInstance,
    tick: date | None,
    partition: str,
    status: dg.DagsterRunStatus = FINISHED,
    schedule: str = "daily_refresh",
) -> None:
    tags = {"dagster/schedule_name": schedule, "dagster/partition": partition}
    if tick is not None:
        tags["fire_exposure/tick_date"] = tick.isoformat()
    instance.run_storage.add_run(
        dg.DagsterRun(
            job_name="daily_assets",
            run_id=str(uuid.uuid4()),
            tags=tags,
            status=status,
        )
    )


def add_tick(
    instance: dg.DagsterInstance,
    tick: date,
    *,
    count: int = 5,
    statuses: Sequence[dg.DagsterRunStatus] = (),
) -> None:
    """Add `count` runs for a tick, one per previous date, with the given statuses."""
    for back in range(count):
        partition = (tick - timedelta(days=back + 1)).isoformat()
        status = statuses[back] if back < len(statuses) else FINISHED
        add_run(instance, tick, partition, status)


def evaluate(instance: dg.DagsterInstance, cursor: str | None = None) -> Any:
    context = dg.build_sensor_context(
        instance=instance,
        cursor=cursor,
        repository_def=definitions.defs.get_repository_def(),
    )
    return definitions.site_after_daily.evaluate_tick(context)


# --- sensor decisions --------------------------------------------------------


def test_complete_tick_yields_one_request_for_site_job() -> None:
    instance = dg.DagsterInstance.ephemeral()
    add_tick(
        instance,
        TICK,
        statuses=[FINISHED, FINISHED, dg.DagsterRunStatus.FAILURE, FINISHED, FINISHED],
    )
    data = evaluate(instance)
    (request,) = data.run_requests
    assert request.run_key == f"site:{TICK.isoformat()}"
    assert request.tags["fire_exposure/tick_date"] == TICK.isoformat()
    assert data.cursor == TICK.isoformat()
    assert definitions.site_after_daily.job_name == "site_job"


def test_canceled_run_counts_as_finished() -> None:
    instance = dg.DagsterInstance.ephemeral()
    add_tick(instance, TICK, statuses=[dg.DagsterRunStatus.CANCELED])
    assert len(list(evaluate(instance).run_requests)) == 1


def test_unfinished_run_blocks_the_tick() -> None:
    instance = dg.DagsterInstance.ephemeral()
    add_tick(instance, TICK, statuses=[FINISHED] * 4 + [dg.DagsterRunStatus.STARTED])
    data = evaluate(instance)
    assert list(data.run_requests) == []
    assert data.skip_message


def test_tick_is_not_requested_twice() -> None:
    instance = dg.DagsterInstance.ephemeral()
    add_tick(instance, TICK)
    first = evaluate(instance)
    assert len(list(first.run_requests)) == 1
    again = evaluate(instance, cursor=first.cursor)
    assert list(again.run_requests) == []


def test_later_complete_tick_after_cursor_is_requested() -> None:
    instance = dg.DagsterInstance.ephemeral()
    add_tick(instance, TICK)
    first = evaluate(instance)
    later = TICK + timedelta(days=1)
    add_tick(instance, later)
    data = evaluate(instance, cursor=first.cursor)
    (request,) = data.run_requests
    assert request.run_key == f"site:{later.isoformat()}"
    assert data.cursor == later.isoformat()


def test_newest_complete_tick_wins_and_only_one_is_requested() -> None:
    instance = dg.DagsterInstance.ephemeral()
    later = TICK + timedelta(days=1)
    add_tick(instance, TICK)
    add_tick(instance, later)
    data = evaluate(instance)
    (request,) = data.run_requests
    assert request.run_key == f"site:{later.isoformat()}"
    assert data.cursor == later.isoformat()


def test_runs_of_another_tick_do_not_count() -> None:
    instance = dg.DagsterInstance.ephemeral()
    other = TICK + timedelta(days=1)
    add_tick(instance, TICK, count=3)
    for back in range(3, 5):
        add_run(instance, other, (other - timedelta(days=back + 1)).isoformat())
    assert list(evaluate(instance).run_requests) == []


def test_four_distinct_partitions_is_not_a_complete_tick() -> None:
    instance = dg.DagsterInstance.ephemeral()
    add_tick(instance, TICK, count=4)
    add_run(instance, TICK, (TICK - timedelta(days=1)).isoformat())
    assert list(evaluate(instance).run_requests) == []


def test_runs_of_other_schedules_or_without_tick_tag_are_ignored() -> None:
    instance = dg.DagsterInstance.ephemeral()
    for back in range(5):
        partition = (TICK - timedelta(days=back + 1)).isoformat()
        add_run(instance, TICK, partition, schedule="sp_catchup")
        add_run(instance, None, partition)
    assert list(evaluate(instance).run_requests) == []


def test_complete_tick_function_honours_the_cursor() -> None:
    instance = dg.DagsterInstance.ephemeral()
    add_tick(instance, TICK)
    runs = instance.get_runs()
    assert definitions.complete_tick(runs, None) == TICK.isoformat()
    assert definitions.complete_tick(runs, TICK.isoformat()) is None


# --- definitions -------------------------------------------------------------


def test_site_resource_fields_are_the_named_env_vars() -> None:
    site = definitions.RESOURCES["site"]
    assert isinstance(site, Site)
    expected = {
        "bucket": "FIRE_EXPOSURE_SITE_BUCKET",
        "distribution_id": "FIRE_EXPOSURE_SITE_DISTRIBUTION_ID",
        "region": "FIRE_EXPOSURE_SITE_REGION",
        "access_key_id": "SITE_AWS_ACCESS_KEY_ID",
        "secret_access_key": "SITE_AWS_SECRET_ACCESS_KEY",
    }
    for field, name in expected.items():
        value = getattr(site, field)
        assert isinstance(value, dg.EnvVar), field
        assert value.env_var_name == name
    assert "site_store" in definitions.RESOURCES


def test_site_resource_secrets_skip_empty_values() -> None:
    full = Site(
        bucket="b",
        distribution_id="d",
        region="r",
        access_key_id=SECRET_ID,
        secret_access_key=SECRET_KEY,
    )
    assert full.secrets() == [SECRET_ID, SECRET_KEY]
    empty = Site(
        bucket="b",
        distribution_id="d",
        region="r",
        access_key_id="",
        secret_access_key="",
    )
    assert empty.secrets() == []


def test_site_asset_is_unpartitioned_without_deps() -> None:
    assert definitions.site in definitions.ALL_ASSETS
    spec = definitions.site.specs_by_key[dg.AssetKey("site")]
    assert definitions.site.partitions_def is None
    assert list(spec.deps) == []


def test_site_job_selects_only_the_site_asset() -> None:
    assert definitions.site_job in definitions.defs.jobs
    job = definitions.defs.resolve_job_def("site_job")
    assert {k.to_user_string() for k in job.asset_layer.executable_asset_keys} == {
        "site"
    }


def test_definition_counts() -> None:
    assert len(definitions.ALL_ASSETS) == 7
    assert len(definitions.defs.jobs or []) == 6
    assert len(definitions.defs.schedules or []) == 4
    assert len(definitions.defs.sensors or []) == 2


# --- the asset, without a database -------------------------------------------


def _site_resources(store: Any) -> dict[str, Any]:
    return {
        "database": Database(dsn="host=unused"),
        "site": Site(
            bucket="test-bucket",
            distribution_id="TESTDIST",
            region="ap-southeast-2",
            access_key_id=SECRET_ID,
            secret_access_key=SECRET_KEY,
        ),
        "site_store": store,
    }


def test_site_asset_reports_counts_and_uses_run_id_as_caller_reference(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    def fake_publish(dsn: str, **kwargs: Any) -> steps.SiteResult:
        seen.update(kwargs)
        return steps.SiteResult(3, 2, 1, date(2026, 12, 5))

    monkeypatch.setattr(steps, "publish_site", fake_publish)
    store = FakeStore()
    result = dg.materialize(
        [definitions.site],
        resources=_site_resources(store),
        instance=dg.DagsterInstance.ephemeral(),
    )
    assert result.success
    (event,) = result.get_asset_materialization_events()
    metadata = {k: v.value for k, v in event.materialization.metadata.items()}
    assert metadata == {
        "uploaded": 3,
        "unchanged": 2,
        "deleted": 1,
        "latest_date": "2026-12-05",
    }
    assert seen["bucket"] == "test-bucket"
    assert seen["distribution_id"] == "TESTDIST"
    assert seen["store"] is store
    assert seen["caller_reference"] == result.run_id


class _DummyConnection:
    def __enter__(self) -> "_DummyConnection":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


def test_publish_site_syncs_invalidates_and_removes_the_temp_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(steps.db, "connect", lambda dsn: _DummyConnection())

    def write_site(conn: Any, out: Path) -> PublishResult:
        (out / "data").mkdir(parents=True)
        (out / "index.html").write_text("<html></html>")
        (out / "status.json").write_text("{}")
        (out / "data" / "exposure_latest.csv").write_text("a\n")
        return PublishResult(files=(), latest_date=date(2026, 12, 5))

    monkeypatch.setattr(steps.publish, "publish", write_site)
    store = FakeStore()
    store.objects["old.html"] = (b"old", "text/html", "x")
    result = steps.publish_site(
        "host=unused",
        bucket="b",
        distribution_id="DIST",
        store=store,
        caller_reference="ref-1",
    )
    assert result == steps.SiteResult(3, 0, 1, date(2026, 12, 5))
    assert store.invalidations == [("DIST", s3.INVALIDATION_PATHS, "ref-1")]
    assert list(tmp_path.iterdir()) == []


def test_publish_site_does_not_invalidate_when_the_sync_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(steps.db, "connect", lambda dsn: _DummyConnection())
    monkeypatch.setattr(
        steps.publish,
        "publish",
        lambda conn, out: PublishResult(files=(), latest_date=None),
    )
    store = FakeStore()
    with pytest.raises(s3.SyncError):
        steps.publish_site(
            "host=unused",
            bucket="b",
            distribution_id="DIST",
            store=store,
            caller_reference="ref-1",
        )
    assert store.invalidations == []
    assert list(tmp_path.iterdir()) == []


def test_site_asset_failure_masks_the_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def leaky(dsn: str, **kwargs: Any) -> steps.SiteResult:
        raise RuntimeError(f"denied for {SECRET_ID} with {SECRET_KEY}")

    monkeypatch.setattr(steps, "publish_site", leaky)
    instance = dg.DagsterInstance.ephemeral()
    result = dg.materialize(
        [definitions.site],
        resources=_site_resources(FakeStore()),
        instance=instance,
        raise_on_error=False,
    )
    assert not result.success
    logs = " ".join(dg.serialize_value(e) for e in instance.all_logs(result.run_id))
    assert SECRET_ID not in logs
    assert SECRET_KEY not in logs
    assert "***" in logs


# --- the asset against a database --------------------------------------------


@pytest.fixture
def mart_env(db_dsn: str, monkeypatch: pytest.MonkeyPatch) -> str:
    """A migrated database with a computed mart and the site env vars set."""
    conn = eh.migrated(db_dsn)
    try:
        add_postal_areas(conn)
        fixture = eh.seed_hand_fixture(conn)
        compute_exposure(
            conn, eh.start_run(conn), eh.DAY, building_version_id=fixture.version_id
        )
    finally:
        conn.close()
    monkeypatch.setenv("FIRE_EXPOSURE_DSN", db_dsn)
    monkeypatch.setenv("FIRE_EXPOSURE_SITE_BUCKET", "test-bucket")
    monkeypatch.setenv("FIRE_EXPOSURE_SITE_DISTRIBUTION_ID", "TESTDIST")
    monkeypatch.setenv("FIRE_EXPOSURE_SITE_REGION", "ap-southeast-2")
    monkeypatch.setenv("SITE_AWS_ACCESS_KEY_ID", SECRET_ID)
    monkeypatch.setenv("SITE_AWS_SECRET_ACCESS_KEY", SECRET_KEY)
    return db_dsn


@pytest.mark.db
def test_site_asset_publishes_syncs_and_invalidates(
    mart_env: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    store = FakeStore()
    store.objects["stale/old.html"] = (b"old", "text/html", "x")
    instance = dg.DagsterInstance.ephemeral()
    result = dg.materialize(
        [definitions.site],
        resources={**definitions.RESOURCES, "site_store": store},
        instance=instance,
    )
    assert result.success
    assert {"index.html", "status.json", "status.html"} <= set(store.objects)
    assert "data/exposure_latest.csv" in store.objects
    assert store.objects["index.html"][2] == s3.SHORT_CACHE
    assert store.objects["status.json"][2] == s3.SHORT_CACHE
    assert store.objects["data/exposure_latest.csv"][2] == s3.SHORT_CACHE
    assert store.objects["index.html"][1] == "text/html; charset=utf-8"
    assert store.deleted == ["stale/old.html"]
    assert "stale/old.html" not in store.objects
    ((distribution, paths, reference),) = store.invalidations
    assert distribution == "TESTDIST"
    assert paths == s3.INVALIDATION_PATHS
    assert len(paths) == 3
    assert reference == result.run_id
    (event,) = result.get_asset_materialization_events()
    metadata = {k: v.value for k, v in event.materialization.metadata.items()}
    assert metadata["deleted"] == 1
    assert metadata["uploaded"] == len(store.objects)
    assert metadata["latest_date"] == eh.DAY.isoformat()
    # Dagster keeps its own temp dir for the ephemeral instance; the site's is gone.
    assert not list(tmp_path.glob("**/index.html"))

    texts = [json.dumps(result.dagster_run.run_config)]
    texts += [dg.serialize_value(e) for e in instance.all_logs(result.run_id)]
    texts.append(dg.serialize_value(instance.get_run_by_id(result.run_id)))
    for text in texts:
        assert SECRET_ID not in text
        assert SECRET_KEY not in text


@pytest.mark.db
def test_site_asset_store_failure_is_masked(mart_env: str) -> None:
    store = FakeStore(fail_with=f"AccessDenied {SECRET_ID} {SECRET_KEY}")
    instance = dg.DagsterInstance.ephemeral()
    result = dg.materialize(
        [definitions.site],
        resources={**definitions.RESOURCES, "site_store": store},
        instance=instance,
        raise_on_error=False,
    )
    assert not result.success
    logs = " ".join(dg.serialize_value(e) for e in instance.all_logs(result.run_id))
    assert "AccessDenied" in logs
    assert SECRET_ID not in logs
    assert SECRET_KEY not in logs
    assert "***" in logs
    assert store.invalidations == []
