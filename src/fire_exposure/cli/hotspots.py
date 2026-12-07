"""The `fetch`, `load` and `hotspots` commands for one UTC day of FIRMS hotspots.

`fetch` lands each sensor's body as a new raw file and logs it; `load` replaces
the sensor-day slice from the newest landed body; `hotspots` does both under one
run. Every invocation records one `meta.run` row.
"""

import contextlib
import hashlib
import logging
import os
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Any

import psycopg
import typer

from fire_exposure import landing, runlog
from fire_exposure.config import Paths
from fire_exposure.db import connect
from fire_exposure.http import SecretFilter
from fire_exposure.load.hotspots import SliceMeta, replace_slice
from fire_exposure.sources import firms
from fire_exposure.sources.firms_parse import SOURCES, parse_hotspots

logger = logging.getLogger(__name__)

KEY_ENV = "FIRMS_MAP_KEY"
LOG_NAME = "fire-exposure.log"
MASK = "***"

# None means real urllib; tests replace these.
OPENER: Callable[..., Any] | None = None
NOW: Callable[[], datetime] = lambda: datetime.now(UTC)  # noqa: E731  # test hook


class HotspotCommandError(Exception):
    """A fetch or load step failed for a reason the operator can act on."""


@dataclass(frozen=True, slots=True)
class Request:
    """A validated invocation."""

    day: date
    area: firms.Area
    sensors: tuple[str, ...]
    dsn: str
    key: str | None
    allow_empty: bool
    explicit_sensors: bool = False


def _usage_error(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=2)


def _validate(
    *,
    date_text: str,
    area_key: str,
    sensor_names: Sequence[str] | None,
    dsn: str | None,
    needs_key: bool,
    allow_empty: bool,
) -> Request:
    """Check every input before a run starts; exit 2 on the first problem."""
    try:
        day = date.fromisoformat(date_text)
    except ValueError:
        raise _usage_error(f"invalid --date {date_text!r}; use YYYY-MM-DD") from None
    areas = firms.load_areas()
    if area_key not in areas:
        known = ", ".join(sorted(areas))
        raise _usage_error(f"unknown area {area_key!r}; known areas: {known}")
    area = areas[area_key]
    if sensor_names:
        unknown = [name for name in sensor_names if name not in area.sensors]
        if unknown:
            known = ", ".join(area.sensors)
            raise _usage_error(
                f"unknown sensor {unknown[0]!r} for area {area_key!r}; "
                f"known sensors: {known}"
            )
        sensors = tuple(dict.fromkeys(sensor_names))
    else:
        sensors = firms.sensors_for(area_key, day)
    if not dsn:
        raise _usage_error(
            "a database DSN is required: pass --dsn or set FIRE_EXPOSURE_DSN"
        )
    key = os.environ.get(KEY_ENV) or None
    if needs_key and key is None:
        raise _usage_error(f"the FIRMS key is required: set {KEY_ENV}")
    return Request(day, area, sensors, dsn, key, allow_empty, bool(sensor_names))


@contextlib.contextmanager
def _log_to_file(paths: Paths, secrets: Sequence[str]) -> Iterator[None]:
    """Log `fire_exposure` records to the log file with secrets masked."""
    paths.log_root.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(paths.log_root / LOG_NAME, encoding="utf-8")
    handler.addFilter(SecretFilter(secrets))
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    package_logger = logging.getLogger("fire_exposure")
    previous_level = package_logger.level
    package_logger.setLevel(logging.INFO)
    package_logger.addHandler(handler)
    try:
        yield
    finally:
        package_logger.removeHandler(handler)
        package_logger.setLevel(previous_level)
        handler.close()


def _fetch(
    conn: psycopg.Connection[Any],
    run: runlog.Run,
    request: Request,
    paths: Paths,
) -> None:
    assert request.key is not None  # validated before the run starts
    key = request.key
    availability: firms.Availability | None = None
    for sensor in request.sensors:
        with runlog.step(run, f"fetch:{sensor}"):
            if availability is None:
                availability = firms.availability(key, OPENER, paths.interim / "firms")
            source = firms.route(sensor, request.day, availability)
            if source is None:
                dates = run.counts.setdefault("unavailable", {}).setdefault(sensor, [])
                dates.append(request.day.isoformat())
                logger.info("%s unavailable on %s", sensor, request.day.isoformat())
                typer.echo(f"{sensor}: not available on {request.day.isoformat()}")
                continue
            body = firms.fetch_source_day(
                key, source, request.day, request.area.bbox, OPENER
            )
            stamp = NOW()
            landed = landing.store_raw(
                "firms_" + source.lower(),
                stamp,
                f"{source}_{request.day.isoformat()}.csv",
                body.body,
                paths=paths,
            )
            landing.record_fetch(
                conn,
                url=body.url_redacted,
                landed=landed,
                fetched_at=stamp,
                run_id=run.run_id,
            )
            run.counts.setdefault("fetched", {})[sensor] = {
                "source": source,
                "sha256": landed.sha256,
                "bytes": landed.size,
            }
            typer.echo(f"{sensor}: landed {landed.relative_path}")


def _find_landed(
    conn: psycopg.Connection[Any], sensor: str, day: date
) -> tuple[str, str, str] | None:
    """Return (dataset, path, sha256) of the newest landed body, or None."""
    lower = sensor.lower()
    names = {
        f"firms_{lower}_sp": f"/{sensor}_SP_{day.isoformat()}.csv",
        f"firms_{lower}_nrt": f"/{sensor}_NRT_{day.isoformat()}.csv",
    }
    (sp_dataset, sp_name), (nrt_dataset, nrt_name) = names.items()
    row = conn.execute(
        "SELECT dataset, path, sha256 FROM meta.fetch_log "
        "WHERE (dataset = %s AND right(path, length(%s)) = %s) "
        "OR (dataset = %s AND right(path, length(%s)) = %s) "
        "ORDER BY as_of DESC, fetched_at DESC, id DESC LIMIT 1",
        (sp_dataset, sp_name, sp_name, nrt_dataset, nrt_name, nrt_name),
    ).fetchone()
    if row is None:
        return None
    return str(row[0]), str(row[1]), str(row[2])


def _newest_landed(
    conn: psycopg.Connection[Any], sensor: str, day: date
) -> tuple[str, str, str]:
    """Like `_find_landed`, but a missing body is an error."""
    found = _find_landed(conn, sensor, day)
    if found is None:
        raise HotspotCommandError(
            f"no landed FIRMS body for {sensor} on {day.isoformat()}; run `fetch` first"
        )
    return found


def _read_landed(paths: Paths, relative_path: str, expected_sha256: str) -> str:
    target = (paths.data_root / relative_path).resolve()
    if not target.is_relative_to(paths.data_root.resolve()):
        raise HotspotCommandError(
            f"landed path {relative_path!r} is outside the data root"
        )
    try:
        data = target.read_bytes()
    except OSError as err:
        raise HotspotCommandError(f"cannot read landed file {relative_path}") from err
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise HotspotCommandError(
            f"landed file {relative_path} does not match its logged sha256"
        )
    return data.decode("utf-8")


def _load(
    conn: psycopg.Connection[Any],
    run: runlog.Run,
    request: Request,
    paths: Paths,
) -> None:
    skipped = run.counts.get("unavailable", {})
    for sensor in request.sensors:
        if sensor in skipped:
            continue
        if (
            not request.explicit_sensors
            and _find_landed(conn, sensor, request.day) is None
        ):
            # A default sensor list may include sensors the fetch found
            # unavailable; with no body landed there is nothing to load.
            run.counts.setdefault("unlanded", {}).setdefault(sensor, []).append(
                request.day.isoformat()
            )
            logger.info("%s has no landed body for %s", sensor, request.day.isoformat())
            typer.echo(f"{sensor}: nothing landed for {request.day.isoformat()}")
            continue
        with runlog.step(run, f"load:{sensor}"):
            _, relative_path, digest = _newest_landed(conn, sensor, request.day)
            text = _read_landed(paths, relative_path, digest)
            stem = Path(relative_path).name.removesuffix(
                f"_{request.day.isoformat()}.csv"
            )
            if stem not in SOURCES:
                raise HotspotCommandError(
                    f"landed file {relative_path} names unknown source {stem!r}"
                )
            rows = parse_hotspots(stem, text)
            versions = sorted({row.version for row in rows})
            meta = SliceMeta(
                product="SP" if stem.endswith("_SP") else "NRT",
                source=stem,
                version=",".join(versions) or "none",
                sha256=digest,
                run_id=run.run_id,
            )
            result = replace_slice(
                conn,
                sensor,
                request.day,
                meta,
                rows,
                allow_empty=request.allow_empty,
            )
            run.counts.setdefault("loaded", {})[sensor] = {
                "action": result.action,
                "row_count": result.row_count,
                "duplicates_collapsed": result.duplicates_collapsed,
                "conflicts_resolved": result.conflicts_resolved,
            }
            typer.echo(
                f"{sensor}: {result.action} {result.row_count} rows from {stem} "
                f"({result.duplicates_collapsed} duplicates collapsed, "
                f"{result.conflicts_resolved} conflicts resolved)"
            )


def load_landed(
    conn: psycopg.Connection[Any],
    run: runlog.Run,
    request: Request,
    paths: Paths,
) -> None:
    """Load the newest landed FIRMS body for each requested sensor."""
    _load(conn, run, request, paths)


def _scrub(err: BaseException, secrets: Sequence[str]) -> str:
    text = str(err) or type(err).__name__
    for secret in secrets:
        text = text.replace(secret, MASK)
    return text


def _fail_exit(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=1)


def _execute(request: Request, *, do_fetch: bool, do_load: bool) -> None:
    paths = Paths.from_env()
    secrets = [request.key] if request.key else []
    failure: str | None = None
    with contextlib.ExitStack() as stack:
        try:
            stack.enter_context(_log_to_file(paths, secrets))
        except OSError as err:
            raise _fail_exit(
                f"cannot open the log file: {_scrub(err, secrets)}"
            ) from None
        try:
            conn = stack.enter_context(contextlib.closing(connect(request.dsn)))
            run = runlog.start(conn, "manual", request.day)
        except psycopg.Error as err:
            raise _fail_exit(_scrub(err, secrets)) from None
        try:
            logger.info(
                "run %s start: day=%s sensors=%s",
                run.run_id,
                request.day.isoformat(),
                ",".join(request.sensors),
            )
            if do_fetch:
                _fetch(conn, run, request, paths)
            if do_load:
                _load(conn, run, request, paths)
            runlog.finish(conn, run)
        except Exception as err:
            failure = _scrub(err, secrets)
            logger.error(
                "run %s failed at %s: %s", run.run_id, run.failed_step, failure
            )
            try:
                runlog.fail(conn, run)
            except Exception as fail_err:
                logger.error(
                    "run %s could not be marked failed: %s",
                    run.run_id,
                    _scrub(fail_err, secrets),
                )
    if failure is not None:
        raise _fail_exit(failure)


DateOption = Annotated[
    str, typer.Option("--date", help="UTC day to process, as YYYY-MM-DD.")
]
SensorOption = Annotated[
    list[str] | None,
    typer.Option(
        "--sensor", help="Sensor to process; repeatable. Default: the area's sensors."
    ),
]
AreaOption = Annotated[
    str, typer.Option("--area", help="Area key from the area table.")
]
DsnOption = Annotated[
    str | None,
    typer.Option(
        "--dsn",
        envvar="FIRE_EXPOSURE_DSN",
        help="PostgreSQL DSN; defaults to the FIRE_EXPOSURE_DSN env var.",
    ),
]
AllowEmptyOption = Annotated[
    bool,
    typer.Option("--allow-empty", help="Let an empty body replace a non-empty slice."),
]


def register(app: typer.Typer) -> None:
    @app.command("fetch")
    def fetch_command(
        date_text: DateOption,
        sensor: SensorOption = None,
        area: AreaOption = "wa",
        dsn: DsnOption = None,
    ) -> None:
        """Fetch one UTC day of FIRMS hotspots and land each body as a new file."""
        request = _validate(
            date_text=date_text,
            area_key=area,
            sensor_names=sensor,
            dsn=dsn,
            needs_key=True,
            allow_empty=False,
        )
        _execute(request, do_fetch=True, do_load=False)

    @app.command("load")
    def load_command(
        date_text: DateOption,
        sensor: SensorOption = None,
        area: AreaOption = "wa",
        allow_empty: AllowEmptyOption = False,
        dsn: DsnOption = None,
    ) -> None:
        """Load the newest landed body of each sensor into its hotspot slice."""
        request = _validate(
            date_text=date_text,
            area_key=area,
            sensor_names=sensor,
            dsn=dsn,
            needs_key=False,
            allow_empty=allow_empty,
        )
        _execute(request, do_fetch=False, do_load=True)

    @app.command("hotspots")
    def hotspots_command(
        date_text: DateOption,
        sensor: SensorOption = None,
        area: AreaOption = "wa",
        allow_empty: AllowEmptyOption = False,
        dsn: DsnOption = None,
    ) -> None:
        """Fetch then load one UTC day of FIRMS hotspots under one run."""
        request = _validate(
            date_text=date_text,
            area_key=area,
            sensor_names=sensor,
            dsn=dsn,
            needs_key=True,
            allow_empty=allow_empty,
        )
        _execute(request, do_fetch=True, do_load=True)
