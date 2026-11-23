"""The `demo` command: run the committed Wooroloo fixture through the pipeline.

It recreates one database on a PostgreSQL server, migrates it, loads the
fixture and prints the exposed Postal Areas. It makes no network call and does
not read the FIRMS key.
"""

from pathlib import Path
from typing import Annotated

import psycopg
import typer
from psycopg.conninfo import conninfo_to_dict

from fire_exposure import demo


def _fail(message: str, code: int) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=code)


def register(app: typer.Typer) -> None:
    @app.command("demo")
    def demo_command(
        dsn: Annotated[
            str,
            typer.Option(
                "--dsn",
                help="PostgreSQL server DSN, usually the scripts/db-up one.",
            ),
        ] = demo.DEFAULT_SERVER_DSN,
        database: Annotated[
            str, typer.Option("--database", help="Database to (re)create.")
        ] = "demo",
        fixture: Annotated[
            Path, typer.Option("--fixture", help="Fixture directory to load.")
        ] = demo.FIXTURE_DIR,
    ) -> None:
        """Recreate a database from the Wooroloo fixture and show the exposure."""
        if not demo.DATABASE_NAME.match(database):
            raise _fail(
                f"invalid --database {database!r}; use lower-case letters, "
                "digits and underscores, starting with a letter or underscore",
                2,
            )
        try:
            if not fixture.is_dir():
                raise demo.FixtureError(f"fixture directory not found: {fixture}")
            new_dsn = demo.build_database(dsn, database, fixture)
            demo.run_pipeline(new_dsn, fixture)
            rows = demo.exposed_rows(new_dsn)
        except (demo.FixtureError, psycopg.Error, ValueError) as err:
            raise _fail(str(err) or type(err).__name__, 1) from None
        info = conninfo_to_dict(new_dsn)
        host = info.get("host") or "localhost"
        port = info.get("port") or "5432"
        typer.echo("date        postal area  radius  buildings exposed  hotspots")
        for day, poa, radius, buildings, count in rows:
            typer.echo(
                f"{day.isoformat()}  {poa:<6}  {radius:>5} m  "
                f"{buildings:>3} buildings  {count:>3} hotspots"
            )
        typer.echo(f"database {database} on {host}:{port}")
