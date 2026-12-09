"""The `check` command: run the SQL data checks for one UTC date.

Exit codes: 0 when every check passes, 3 when a blocking check returned rows,
4 when only advisory checks returned rows, 1 on a database or config error and
2 on a usage error. The code 4 differs on purpose from swan-wetland-change,
where 4 means nothing was scored and advisories never change the exit code. Here
4 lets a person or script running `fire-exposure check` tell advisory-only runs
from clean ones. Dagster does not run this command or read its exit codes. It
evaluates the same checks through the asset checks built in
`fire_exposure/orchestration/asset_checks.py` (ERROR severity for blocking
checks, WARN for advisory ones).

Checks are read-only, so the command records no `meta.run` row.
"""

import contextlib
from datetime import date
from typing import Annotated

import psycopg
import typer

from fire_exposure.checks import (
    BLOCKING,
    CheckResult,
    ChecksConfigError,
    exit_code,
    load_checks,
    run_checks,
)
from fire_exposure.db import connect

MAX_ROWS = 10
HEADER = ("check", "severity", "status", "violations")


def _usage_error(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=2)


def _fail_exit(message: str) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code=1)


def _table(results: list[CheckResult]) -> list[str]:
    body = [
        (
            r.check.name,
            r.check.severity,
            "FAIL" if r.failed else "pass",
            str(len(r.rows)),
        )
        for r in results
    ]
    widths = [max(len(row[i]) for row in [HEADER, *body]) for i in range(len(HEADER))]
    return [
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True))
        for row in [HEADER, *body]
    ]


def _violations(result: CheckResult) -> list[str]:
    lines = [f"{result.check.name} violations:"]
    for row in result.rows[:MAX_ROWS]:
        cells = zip(result.columns, row, strict=True)
        lines.append("  " + ", ".join(f"{col}={value}" for col, value in cells))
    if len(result.rows) > MAX_ROWS:
        lines.append(f"  ... {len(result.rows) - MAX_ROWS} more")
    return lines


def register(app: typer.Typer) -> None:
    @app.command("check")
    def check_command(
        date_text: Annotated[
            str, typer.Option("--date", help="UTC day to check, as YYYY-MM-DD.")
        ],
        dsn: Annotated[
            str | None,
            typer.Option(
                "--dsn",
                envvar="FIRE_EXPOSURE_DSN",
                help="PostgreSQL DSN; defaults to the FIRE_EXPOSURE_DSN env var.",
            ),
        ] = None,
    ) -> None:
        """Run the data checks for one UTC date."""
        try:
            day = date.fromisoformat(date_text)
        except ValueError:
            raise _usage_error(
                f"invalid --date {date_text!r}; use YYYY-MM-DD"
            ) from None
        if not dsn:
            raise _usage_error(
                "a database DSN is required: pass --dsn or set FIRE_EXPOSURE_DSN"
            )
        try:
            checks = load_checks()
            with contextlib.closing(connect(dsn)) as conn:
                results = run_checks(conn, day, checks)
        except ChecksConfigError as err:
            raise _fail_exit(str(err)) from None
        except psycopg.Error as err:
            raise _fail_exit(str(err)) from None
        for line in _table(results):
            typer.echo(line)
        for result in results:
            if result.failed:
                typer.echo("")
                for line in _violations(result):
                    typer.echo(line)
        blocking = sum(r.failed and r.check.severity == BLOCKING for r in results)
        advisory = sum(r.failed for r in results) - blocking
        typer.echo("")
        typer.echo(
            f"check {day.isoformat()}: {blocking} blocking and {advisory} advisory "
            "failed"
        )
        code = exit_code(results)
        if code != 0:
            raise typer.Exit(code=code)
