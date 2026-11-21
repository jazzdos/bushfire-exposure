"""The `verify-dea` command: compare FIRMS VIIRS detections with DEA for a window.

The window is the seven UTC days ending on the most recent Monday on or before
`--date`; missed windows from the previous eight weeks are checked again. Each
(window, sensor) pair writes one `meta.verify` row.

Exit codes: 0 when every row written by this run passes, 4 when any row is
advisory or missed, 1 on a database or config error and 2 on a usage error. The
code 4 matches `check`, so the Dagster layer and an operator read advisory
outcomes the same way. No FIRMS key is needed.
"""

import contextlib
import time
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from typing import Any

import psycopg
import typer
from psycopg.conninfo import conninfo_to_dict

from fire_exposure import verify
from fire_exposure.cli import hotspots
from fire_exposure.cli.hotspots import DsnOption
from fire_exposure.config import Paths
from fire_exposure.db import connect

OPENER: Callable[..., Any] | None = None  # test hook; None selects the real opener
NOW: Callable[[], datetime] = lambda: datetime.now(UTC)  # noqa: E731  # test hook
SLEEP: Callable[[float], None] = time.sleep  # test hook, so retries need no waiting

HEADER = (
    "window_start",
    "window_end",
    "sensor",
    "firms",
    "dea",
    "matched",
    "rate",
    "outcome",
)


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


def _cell(value: int | None) -> str:
    return "-" if value is None else str(value)


def _table(rows: Sequence[verify.VerifyRow]) -> list[str]:
    body = [
        (
            str(r.window_start),
            str(r.window_end),
            r.sensor,
            _cell(r.firms_count),
            _cell(r.dea_count),
            _cell(r.matched),
            "-" if r.match_rate is None else f"{r.match_rate:.3f}",
            r.outcome,
        )
        for r in rows
    ]
    widths = [max(len(row[i]) for row in [HEADER, *body]) for i in range(len(HEADER))]
    return [
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True))
        for row in [HEADER, *body]
    ]


def register(app: typer.Typer) -> None:
    @app.command("verify-dea")
    def verify_dea_command(
        date_text: str | None = typer.Option(
            None,
            "--date",
            help="UTC run date as YYYY-MM-DD; defaults to today (UTC).",
        ),
        dsn: DsnOption = None,
    ) -> None:
        """Verify FIRMS VIIRS detections against Digital Earth Australia."""
        if date_text is None:
            day = NOW().astimezone(UTC).date()
        else:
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
        secrets = _secrets(dsn)
        paths = Paths.from_env()
        with contextlib.ExitStack() as stack:
            try:
                stack.enter_context(hotspots._log_to_file(paths, []))
            except OSError as err:
                raise _fail_exit(
                    f"cannot open the log file: {hotspots._scrub(err, secrets)}"
                ) from None
            try:
                conn = stack.enter_context(contextlib.closing(connect(dsn)))
                result = verify.run_verify(
                    conn, day, paths=paths, opener=OPENER, now=NOW, sleep=SLEEP
                )
            except (psycopg.Error, verify.VerifyConfigError) as err:
                raise _fail_exit(hotspots._scrub(err, secrets)) from None
        for line in _table(result.rows):
            typer.echo(line)
        counts = {
            name: sum(r.outcome == name for r in result.rows)
            for name in (
                verify.OUTCOME_PASS,
                verify.OUTCOME_ADVISORY,
                verify.OUTCOME_MISSED,
            )
        }
        typer.echo("")
        typer.echo(
            f"verify-dea {day.isoformat()}: {counts[verify.OUTCOME_PASS]} pass, "
            f"{counts[verify.OUTCOME_ADVISORY]} advisory, "
            f"{counts[verify.OUTCOME_MISSED]} missed"
        )
        if result.exit_code != 0:
            raise typer.Exit(code=result.exit_code)
