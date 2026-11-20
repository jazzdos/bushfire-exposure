"""The `migrate` command: apply pending SQL migrations."""

from typing import Annotated

import typer

from fire_exposure.db import (
    DEFAULT_MIGRATIONS_DIR,
    MigrationChecksumError,
    connect,
    discover_migrations,
    migrate,
)


def register(app: typer.Typer) -> None:
    @app.command("migrate")
    def migrate_command(
        dsn: Annotated[
            str,
            typer.Option(
                envvar="FIRE_EXPOSURE_DSN",
                help="PostgreSQL DSN; defaults to the FIRE_EXPOSURE_DSN env var.",
            ),
        ],
    ) -> None:
        """Apply every unapplied SQL migration to the database."""
        conn = connect(dsn)
        try:
            versions = migrate(conn)
        except MigrationChecksumError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(code=1) from exc
        finally:
            conn.close()
        if not versions:
            typer.echo("no migrations to apply")
        names = {v: name for v, name, _ in discover_migrations(DEFAULT_MIGRATIONS_DIR)}
        for version in versions:
            typer.echo(f"applied {version:04d} {names[version]}")
