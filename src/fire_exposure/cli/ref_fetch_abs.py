"""The `ref fetch-abs` command: estimate, then download the ABS 2021 files."""

import datetime
from collections.abc import Callable
from typing import Annotated, Any

import typer

from fire_exposure import budget
from fire_exposure.cli import group
from fire_exposure.config import Paths
from fire_exposure.db import connect
from fire_exposure.http import FetchError
from fire_exposure.landing import LandingConflictError
from fire_exposure.sources.abs import DATASETS, fetch_abs

# None means real urllib; tests replace these.
HEAD_OPENER: Callable[..., Any] | None = None
GET_OPENER: Callable[..., Any] | None = None


def register(app: typer.Typer) -> None:
    @group(app, "ref").command("fetch-abs")
    def fetch_abs_command(
        yes: Annotated[
            bool,
            typer.Option("--yes", help="Allow a download above the size threshold."),
        ] = False,
        threshold_mb: Annotated[
            float,
            typer.Option(help="Refuse to download above this many MB (1 MB = 1e6 B)."),
        ] = budget.DEFAULT_THRESHOLD_MB,
        dsn: Annotated[
            str | None,
            typer.Option(
                envvar="FIRE_EXPOSURE_DSN",
                help="PostgreSQL DSN; defaults to the FIRE_EXPOSURE_DSN env var.",
            ),
        ] = None,
    ) -> None:
        """Estimate the ABS 2021 download size, then land and log the files."""
        urls = [d.url for d in DATASETS]
        try:
            estimate = budget.estimate(
                urls, head=lambda u: budget.head(u, opener=HEAD_OPENER)
            )
        except FetchError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(code=1) from exc
        typer.echo(estimate.report(threshold_mb))
        if estimate.over(int(threshold_mb * budget.MB)) and not yes:
            typer.echo(
                "refusing to download: over the threshold. "
                "Re-run with --yes to download.",
                err=True,
            )
            raise typer.Exit(code=1)
        if not dsn:
            typer.echo(
                "a database DSN is required: pass --dsn or set FIRE_EXPOSURE_DSN",
                err=True,
            )
            raise typer.Exit(code=2)
        as_of = datetime.datetime.now(datetime.UTC).replace(microsecond=0)
        paths = Paths.from_env()
        conn = connect(dsn)
        try:
            landed = fetch_abs(conn, as_of=as_of, paths=paths, get_opener=GET_OPENER)
        except (FetchError, LandingConflictError) as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(code=1) from exc
        finally:
            conn.close()
        for item in landed:
            typer.echo(item.relative_path)
