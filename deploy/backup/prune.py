"""Retention for nightly pg_dump files named YYYY-MM-DD.dump.

Keeps the newest `daily` dumps, plus the newest remaining dump of each of the
`weekly` newest ISO weeks. Each dump may have a YYYY-MM-DD.counts sidecar,
which is removed together with its dump.

Usage: python3 prune.py DIR [--dry-run]
Standard library only.
"""

import argparse
import re
import sys
from collections.abc import Iterable
from datetime import date
from pathlib import Path
from typing import NamedTuple

DUMP_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.dump$")


class PruneResult(NamedTuple):
    keep: list[str]
    delete: list[str]


def _dump_date(name: str) -> date | None:
    match = DUMP_RE.match(name)
    if match is None:
        return None
    try:
        return date.fromisoformat(match.group(1))
    except ValueError:
        return None


def prune(names: Iterable[str], daily: int = 14, weekly: int = 8) -> PruneResult:
    """Split dump names into keep and delete lists, both sorted ascending."""
    dated = {n: d for n in names if (d := _dump_date(n)) is not None}
    dumps = set(dated)
    ordered = sorted(dumps, reverse=True)  # ISO dates sort chronologically
    keep = set(ordered[:daily])
    newest_by_week: dict[tuple[int, int], str] = {}
    for name in ordered[daily:]:
        iso = dated[name].isocalendar()
        newest_by_week.setdefault((iso.year, iso.week), name)
    keep.update(sorted(newest_by_week.values(), reverse=True)[:weekly])
    return PruneResult(sorted(keep), sorted(dumps - keep))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prune old pg_dump backups.")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    if not args.directory.is_dir():
        print(f"not a directory: {args.directory}", file=sys.stderr)
        return 2
    result = prune(p.name for p in args.directory.iterdir())
    print(f"kept {len(result.keep)}, deleted {len(result.delete)}")
    for name in result.delete:
        if args.dry_run:
            print(name)
            continue
        (args.directory / name).unlink()
        (args.directory / name.replace(".dump", ".counts")).unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
