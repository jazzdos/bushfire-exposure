"""The `publish` command: write the public site files to a local directory.

Nothing is uploaded; a later story copies the directory to S3. The target must
be empty, missing or a previous publish, so a foreign file is never deleted.

Exit codes: 0 on success, 1 on a database error and 2 on a usage error,
including a target directory that holds foreign files.
"""

import contextlib
from pathlib import Path
from typing import Annotated

import psycopg
import typer
from psycopg.conninfo import conninfo_to_dict

from fire_exposure.cli import hotspots
from fire_exposure.cli.hotspots import DsnOption
from fire_exposure.db import connect
from fire_exposure.publish import PublishTargetError, publish
from fire_exposure.publish.site import check_target


def _usage_error(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=2)


def _fail_exit(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=1)


def _secrets(dsn: str) -> list[str]:
    """The DSN itself plus its password, when one can be parsed out."""
    found = [dsn]
    try:
        password = conninfo_to_dict(dsn).get("password")
    except psycopg.ProgrammingError:
        return found
    if password:
        found.append(str(password))
    return found


def register(app: typer.Typer) -> None:
    @app.command("publish")
    def publish_command(
        out: Annotated[
            Path,
            typer.Option(
                "--out",
                help="Directory to write the site to; replaced on each run.",
            ),
        ],
        dsn: DsnOption = None,
    ) -> None:
        """Write the public site files from the exposure mart to a directory."""
        if not dsn:
            raise _usage_error(
                "a database DSN is required: pass --dsn or set FIRE_EXPOSURE_DSN"
            )
        try:
            check_target(out)
        except PublishTargetError as err:
            raise _usage_error(str(err)) from None
        secrets = _secrets(dsn)
        try:
            with contextlib.closing(connect(dsn)) as conn:
                result = publish(conn, out)
        except PublishTargetError as err:
            raise _usage_error(str(err)) from None
        except psycopg.Error as err:
            raise _fail_exit(hotspots._scrub(err, secrets)) from None
        typer.echo(f"published {len(result.files)} files to {out}")
        latest = result.latest_date.isoformat() if result.latest_date else "none"
        typer.echo(f"latest date: {latest}")
