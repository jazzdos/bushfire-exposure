"""The `sp-catchup` command: replace NRT hotspot slices with SP once it exists.

FIRMS publishes standard processing (SP) data two to five months after the
near real time (NRT) data. For every date whose NRT slices SP now covers, the
command refetches and reloads just those sensors, then recomputes that date's
exposure in its own run. `--dry-run` only lists the due dates.
"""

import contextlib
import logging
from datetime import date
from typing import Annotated

import psycopg
import typer

from fire_exposure import catchup, runlog
from fire_exposure.cli import hotspots
from fire_exposure.config import Paths
from fire_exposure.db import connect
from fire_exposure.exposure import DEFAULT_PROFILE, compute_exposure
from fire_exposure.sources import firms

logger = logging.getLogger(__name__)


def _due_slices(
    dsn: str, availability: firms.Availability, area: str
) -> list[tuple[date, str]]:
    with contextlib.closing(connect(dsn)) as conn:
        return catchup.sp_due_slices(conn, availability, area)


def _group_by_date(slices: list[tuple[date, str]]) -> dict[date, list[str]]:
    grouped: dict[date, list[str]] = {}
    for day, sensor in slices:
        grouped.setdefault(day, []).append(sensor)
    return grouped


def _recompute_exposure(dsn: str, day: date, secrets: list[str]) -> str | None:
    """Compute the date's exposure in its own run; return a failure or None."""
    try:
        conn = connect(dsn)
    except psycopg.Error as err:
        return hotspots._scrub(err, secrets)
    with contextlib.closing(conn):
        try:
            run = runlog.start(conn, "manual", day)
        except psycopg.Error as err:
            return hotspots._scrub(err, secrets)
        try:
            with runlog.step(run, "exposure"):
                result = compute_exposure(conn, run, day, profile=DEFAULT_PROFILE)
            runlog.finish(conn, run)
        except Exception as err:
            with contextlib.suppress(Exception):
                runlog.fail(conn, run)
            return hotspots._scrub(err, secrets)
    typer.echo(
        f"exposure {day.isoformat()} building version "
        f"{result.building_version_id}: {result.rows_written} rows"
    )
    return None


def _run(*, dry_run: bool, area: str, dsn: str, key: str, paths: Paths) -> list[date]:
    """Do the catch-up; return the dates that failed."""
    secrets = [key]
    try:
        availability = firms.availability(key, hotspots.OPENER, paths.interim / "firms")
    except Exception as err:
        raise hotspots._fail_exit(hotspots._scrub(err, secrets)) from None
    try:
        slices = _due_slices(dsn, availability, area)
    except psycopg.Error as err:
        raise hotspots._fail_exit(hotspots._scrub(err, secrets)) from None
    grouped = _group_by_date(slices)
    for day in grouped:
        typer.echo(day.isoformat())
    typer.echo(f"{len(grouped)} dates due" if grouped else "no dates due")
    if dry_run:
        return []

    failed: list[date] = []
    for day, sensors in grouped.items():
        request = hotspots._validate(
            date_text=day.isoformat(),
            area_key=area,
            sensor_names=sensors,
            dsn=dsn,
            needs_key=True,
            allow_empty=False,
        )
        try:
            hotspots._execute(request, do_fetch=True, do_load=True)
        except typer.Exit:
            failed.append(day)
            continue
        problem = _recompute_exposure(dsn, day, secrets)
        if problem is not None:
            recovery = f"fire-exposure exposure --date {day.isoformat()}"
            logger.error(
                "SP catch-up: exposure recompute failed for %s after the SP reload; "
                "the slice is SP so it is no longer due. Recover with: %s",
                day.isoformat(),
                recovery,
            )
            typer.echo(problem, err=True)
            typer.echo(
                f"exposure recompute failed for {day.isoformat()}; the slice is "
                f"now SP and will not be retried. Run: {recovery}",
                err=True,
            )
            failed.append(day)

    attempted = set(slices)
    for day, sensor in _due_slices(dsn, availability, area):
        if (day, sensor) in attempted:
            logger.warning(
                "SP catch-up: %s %s still due after the run", day.isoformat(), sensor
            )
            typer.echo(f"still due: {day.isoformat()} {sensor}")
    return failed


def register(app: typer.Typer) -> None:
    @app.command("sp-catchup")
    def sp_catchup_command(
        dry_run: Annotated[
            bool,
            typer.Option(
                "--dry-run", help="List the due dates; fetch and write nothing."
            ),
        ] = False,
        area: hotspots.AreaOption = "wa",
        dsn: hotspots.DsnOption = None,
    ) -> None:
        """Replace NRT hotspot slices that SP now covers, then recompute exposure."""
        # Validate everything before any connection or log file.
        request = hotspots._validate(
            date_text=hotspots.NOW().date().isoformat(),
            area_key=area,
            sensor_names=None,
            dsn=dsn,
            needs_key=True,
            allow_empty=False,
        )
        assert request.key is not None  # needs_key=True
        paths = Paths.from_env()
        with contextlib.ExitStack() as stack:
            try:
                stack.enter_context(hotspots._log_to_file(paths, [request.key]))
            except OSError as err:
                raise hotspots._fail_exit(
                    f"cannot open the log file: {hotspots._scrub(err, [request.key])}"
                ) from None
            failed = _run(
                dry_run=dry_run,
                area=area,
                dsn=request.dsn,
                key=request.key,
                paths=paths,
            )
        if failed:
            raise typer.Exit(code=1)
