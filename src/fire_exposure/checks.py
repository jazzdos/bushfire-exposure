"""SQL data checks for the exposure pipeline.

Each check is a SQL file in `sql/checks/` that returns the violating rows for
one UTC date. No rows means the check passes. `checks.toml` declares each check:

    [checks.<name>]
    severity = "blocking"   # or "advisory"
    description = "one sentence"
    [checks.<name>.params]  # optional, numeric thresholds only
    some_threshold = 0.3

The file stem of `sql/checks/<name>.sql` is the toml key. Every query receives
the named parameter `%(utc_date)s` plus its own params. psycopg parses the whole
text, so a literal percent sign may appear only inside a `%(name)s` placeholder,
comments included.

Exit codes of `exit_code`: 0 when every check is clean, 3 when a blocking check
returned rows, 4 when only advisory checks returned rows. This scheme differs on
purpose from swan-wetland-change, where 4 means nothing was scored. Here 4 lets
a person or script running `fire-exposure check` tell advisory-only runs from
clean ones. Dagster evaluates the same checks through
`orchestration/asset_checks.py` rather than reading exit codes.

Checks are read-only.
"""

import re
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final

import psycopg

CHECKS_PATH: Final = Path(__file__).with_name("checks.toml")
CHECKS_DIR: Final = Path(__file__).parent / "sql" / "checks"

BLOCKING: Final = "blocking"
ADVISORY: Final = "advisory"

EXIT_OK: Final = 0
EXIT_BLOCKING: Final = 3
EXIT_ADVISORY: Final = 4

_SEVERITIES: Final = frozenset({BLOCKING, ADVISORY})
_CHECK_KEYS: Final = frozenset({"severity", "description", "params"})
_PLACEHOLDER: Final = re.compile(r"%\((\w+)\)s")
_DATE_PARAM: Final = "utc_date"


class ChecksConfigError(ValueError):
    """checks.toml or the check SQL files are malformed."""


@dataclass(frozen=True, slots=True)
class Check:
    """One check: its declaration from checks.toml and its SQL text."""

    name: str
    severity: str
    description: str
    params: Mapping[str, float]
    sql: str


@dataclass(frozen=True, slots=True)
class CheckResult:
    """The violating rows one check returned, with their column names."""

    check: Check
    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]

    @property
    def failed(self) -> bool:
        return bool(self.rows)


def _parse_params(name: str, raw: object) -> Mapping[str, float]:
    if not isinstance(raw, dict):
        raise ChecksConfigError(f"check {name!r}: params must be a table")
    params: dict[str, float] = {}
    for key, value in raw.items():
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ChecksConfigError(
                f"check {name!r}: param {key!r} must be an int or float"
            )
        params[key] = value
    return MappingProxyType(params)


def _validate_sql(name: str, text: str, params: Mapping[str, float]) -> None:
    allowed = {_DATE_PARAM, *params}
    undeclared = sorted(set(_PLACEHOLDER.findall(text)) - allowed)
    if undeclared:
        raise ChecksConfigError(
            f"check {name!r}: SQL uses undeclared params {undeclared}"
        )
    if "%" in _PLACEHOLDER.sub("", text):
        raise ChecksConfigError(
            f"check {name!r}: SQL has a percent sign outside a %(name)s placeholder"
        )


def _parse_check(name: str, raw: object, sql_dir: Path) -> Check:
    if not isinstance(raw, dict):
        raise ChecksConfigError(f"check {name!r} must be a table")
    missing = sorted({"severity", "description"} - raw.keys())
    unknown = sorted(raw.keys() - _CHECK_KEYS)
    if missing:
        raise ChecksConfigError(f"check {name!r}: missing keys {missing}")
    if unknown:
        raise ChecksConfigError(f"check {name!r}: unknown keys {unknown}")
    severity = raw["severity"]
    if severity not in _SEVERITIES:
        raise ChecksConfigError(
            f"check {name!r}: severity must be one of {sorted(_SEVERITIES)}"
        )
    description = raw["description"]
    if not isinstance(description, str) or not description.strip():
        raise ChecksConfigError(
            f"check {name!r}: description must be a non-empty string"
        )
    params = _parse_params(name, raw.get("params", {}))
    sql_path = sql_dir / f"{name}.sql"
    try:
        text = sql_path.read_text()
    except OSError as err:
        raise ChecksConfigError(
            f"check {name!r}: cannot read its SQL file {sql_path}"
        ) from err
    _validate_sql(name, text, params)
    return Check(
        name=name,
        severity=severity,
        description=description,
        params=params,
        sql=text,
    )


def load_checks(
    path: Path = CHECKS_PATH, sql_dir: Path = CHECKS_DIR
) -> tuple[Check, ...]:
    """Read and validate the checks declared at `path`, in toml order."""
    with path.open("rb") as handle:
        data: dict[str, Any] = tomllib.load(handle)
    declared = data.get("checks")
    if not isinstance(declared, dict) or not declared:
        raise ChecksConfigError("checks.toml must have a non-empty [checks] table")
    orphans = sorted(
        stem for stem in (p.stem for p in sql_dir.glob("*.sql")) if stem not in declared
    )
    if orphans:
        raise ChecksConfigError(f"SQL files without a checks.toml entry: {orphans}")
    return tuple(_parse_check(name, raw, sql_dir) for name, raw in declared.items())


def run_check(
    conn: psycopg.Connection[Any], check: Check, utc_date: date
) -> CheckResult:
    """Run one check for `utc_date` and return its violating rows."""
    if isinstance(utc_date, datetime) or not isinstance(utc_date, date):
        raise TypeError("utc_date must be a date, not a datetime")
    cursor = conn.execute(check.sql, {_DATE_PARAM: utc_date, **check.params})
    columns = tuple(column.name for column in cursor.description or ())
    rows = tuple(tuple(row) for row in cursor.fetchall())
    return CheckResult(check=check, columns=columns, rows=rows)


def run_checks(
    conn: psycopg.Connection[Any],
    utc_date: date,
    checks: Sequence[Check] | None = None,
) -> list[CheckResult]:
    """Run `checks` (all declared checks by default) for `utc_date`."""
    selected = load_checks() if checks is None else checks
    return [run_check(conn, check, utc_date) for check in selected]


def exit_code(results: Sequence[CheckResult]) -> int:
    """Return 3 if a blocking check failed, else 4 if an advisory one did, else 0."""
    failed = [result.check.severity for result in results if result.failed]
    if BLOCKING in failed:
        return EXIT_BLOCKING
    if failed:
        return EXIT_ADVISORY
    return EXIT_OK
