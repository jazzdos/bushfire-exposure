"""The `ref fetch-osm` command: resolve, estimate, then land the OSM buildings."""

from collections.abc import Callable
from typing import Annotated, Any

import typer

from fire_exposure import budget
from fire_exposure.cli import group
from fire_exposure.config import Paths
from fire_exposure.db import connect
from fire_exposure.http import FetchError
from fire_exposure.landing import LandingConflictError
from fire_exposure.sources import osm
from fire_exposure.sources.firms import load_areas

# None means real urllib; tests replace these.
HEAD_OPENER: Callable[..., Any] | None = None
GET_OPENER: Callable[..., Any] | None = None


def register(app: typer.Typer) -> None:
    @group(app, "ref").command("fetch-osm")
    def fetch_osm_command(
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
        area: Annotated[
            str,
            typer.Option(help="Area key from the area table to clip to."),
        ] = "wa",
    ) -> None:
        """Resolve the latest Australia extract, then land and log its buildings."""
        areas = load_areas()
        if area not in areas:
            known = ", ".join(sorted(areas))
            typer.echo(f"unknown area {area!r}; known areas: {known}", err=True)
            raise typer.Exit(code=2)
        try:
            resolution = osm.resolve_served(opener=HEAD_OPENER)
        except FetchError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(code=1) from exc
        extract = resolution.extract
        typer.echo(f"latest extract: {resolution.latest.name}")
        unserved = resolution.message()
        if unserved is not None:
            typer.echo(unserved)
        try:
            estimate = budget.estimate(
                [extract.url], head=lambda u: budget.head(u, opener=HEAD_OPENER)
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
        try:
            osm.require_osmium()
        except osm.OsmiumError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(code=2) from exc
        paths = Paths.from_env()
        conn = connect(dsn)
        try:
            reason = osm.skip_reason(conn, extract)
            if reason is not None:
                typer.echo(reason)
                return
            landed, version_id = osm.fetch_osm(
                conn,
                extract=extract,
                area=areas[area],
                paths=paths,
                get_opener=GET_OPENER,
            )
        except (
            FetchError,
            osm.ChecksumMismatchError,
            osm.OsmHeaderError,
            osm.OsmiumError,
            LandingConflictError,
        ) as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(code=1) from exc
        finally:
            conn.close()
        typer.echo(landed.relative_path)
        typer.echo(f"building version {version_id}")
