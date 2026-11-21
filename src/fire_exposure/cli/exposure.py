"""The `exposure` command: compute one UTC day of building exposure.

It replaces the day's rows in `mart.exposure_daily` for a filter profile and the
newest loaded building version. Every invocation that passes validation records
one `meta.run` row of kind `manual`.
"""

import contextlib
from datetime import date
from typing import Annotated

import psycopg
import typer

from fire_exposure import runlog
from fire_exposure.db import connect
from fire_exposure.exposure import DEFAULT_PROFILE, compute_exposure, load_config


def _usage_error(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=2)


def _fail_exit(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=1)


def register(app: typer.Typer) -> None:
    @app.command("exposure")
    def exposure_command(
        date_text: Annotated[
            str, typer.Option("--date", help="UTC day to compute, as YYYY-MM-DD.")
        ],
        profile: Annotated[
            str, typer.Option("--profile", help="Filter profile name.")
        ] = DEFAULT_PROFILE,
        dsn: Annotated[
            str | None,
            typer.Option(
                "--dsn",
                envvar="FIRE_EXPOSURE_DSN",
                help="PostgreSQL DSN; defaults to the FIRE_EXPOSURE_DSN env var.",
            ),
        ] = None,
    ) -> None:
        """Compute one UTC day of exposure for a filter profile."""
        try:
            day = date.fromisoformat(date_text)
        except ValueError:
            raise _usage_error(
                f"invalid --date {date_text!r}; use YYYY-MM-DD"
            ) from None
        config = load_config()
        if profile not in config.profiles:
            known = ", ".join(sorted(config.profiles))
            raise _usage_error(f"unknown profile {profile!r}; known profiles: {known}")
        if not dsn:
            raise _usage_error(
                "a database DSN is required: pass --dsn or set FIRE_EXPOSURE_DSN"
            )
        failure: str | None = None
        with contextlib.ExitStack() as stack:
            try:
                conn = stack.enter_context(contextlib.closing(connect(dsn)))
                run = runlog.start(conn, "manual", day)
            except psycopg.Error as err:
                raise _fail_exit(str(err)) from None
            try:
                with runlog.step(run, "exposure"):
                    result = compute_exposure(conn, run, day, profile=profile)
                runlog.finish(conn, run)
            except Exception as err:
                failure = str(err) or type(err).__name__
                with contextlib.suppress(Exception):
                    runlog.fail(conn, run)
        if failure is not None:
            raise _fail_exit(failure)
        unassigned = ", ".join(
            f"{radius} m {result.unassigned_buildings_exposed[str(radius)]}"
            for radius in config.radii_m
        )
        typer.echo(
            f"exposure {day.isoformat()} profile {result.filter_profile} "
            f"building version {result.building_version_id}: "
            f"{result.rows_written} rows"
        )
        typer.echo(f"unassigned buildings exposed: {unassigned}")
