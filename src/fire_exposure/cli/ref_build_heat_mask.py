"""The `ref build-heat-mask` command: rebuild `ref.static_heat_source`.

Every invocation that gets a connection records one `meta.run` row of kind
`manual`. The thresholds come only from `profiles.toml`.
"""

import contextlib
from typing import Annotated

import psycopg
import typer

from fire_exposure import runlog
from fire_exposure.cli import group
from fire_exposure.db import connect
from fire_exposure.heat_mask import build_heat_mask


def _fail(message: str, code: int) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=code)


def register(app: typer.Typer) -> None:
    @group(app, "ref").command("build-heat-mask")
    def build_heat_mask_command(
        dsn: Annotated[
            str | None,
            typer.Option(
                "--dsn",
                envvar="FIRE_EXPOSURE_DSN",
                help="PostgreSQL DSN; defaults to the FIRE_EXPOSURE_DSN env var.",
            ),
        ] = None,
    ) -> None:
        """Rebuild ref.static_heat_source from detection history in core.hotspot."""
        if not dsn:
            raise _fail(
                "a database DSN is required: pass --dsn or set FIRE_EXPOSURE_DSN", 2
            )
        failure: str | None = None
        with contextlib.ExitStack() as stack:
            try:
                conn = stack.enter_context(contextlib.closing(connect(dsn)))
                run = runlog.start(conn, "manual", None)
            except psycopg.Error as err:
                raise _fail(str(err), 1) from None
            try:
                with runlog.step(run, "heat_mask"):
                    result = build_heat_mask(conn, run)
                runlog.finish(conn, run)
            except Exception as err:
                failure = str(err) or type(err).__name__
                with contextlib.suppress(Exception):
                    runlog.fail(conn, run)
        if failure is not None:
            raise _fail(failure, 1)
        typer.echo(
            f"static heat source: {result.cells} cells "
            f"(min_days {result.min_days}, min_months {result.min_months})"
        )
        typer.echo(f"checksum: {result.checksum}")
