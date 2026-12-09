"""Build the published files in memory and write them to a directory."""

import os
import re
import shutil
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Final

import psycopg

from fire_exposure.exposure import load_config
from fire_exposure.publish import render
from fire_exposure.publish.queries import read_snapshot

LAYOUT_FILES: Final = (
    "index.html",
    "status.json",
    "status.html",
    "data/exposure_latest.csv",
    "data/exposure_latest.geojson",
    "data/buffers_latest.geojson",
    "data/postal_areas.geojson",
)
HISTORY_PATTERN: Final = r"^data/history/\d{4}-\d{2}-\d{2}\.csv$"


_HISTORY_RE: Final = re.compile(HISTORY_PATTERN)
_ALLOWED_DIRS: Final = frozenset({"data", "data/history"})
_ALLOWED_FILES: Final = frozenset(LAYOUT_FILES)
_DIR_MODE: Final = 0o755
_FILE_MODE: Final = 0o644


class PublishTargetError(Exception):
    """The output path holds something that is not a previous publish."""


@dataclass(frozen=True)
class PublishResult:
    files: tuple[str, ...]
    latest_date: date | None


def _absolute(out: Path) -> Path:
    """Make `out` absolute without resolving symlinks; refuse the filesystem root."""
    absolute = Path(os.path.abspath(out))
    if not absolute.name:
        raise PublishTargetError(f"{absolute} has no directory name; refusing it")
    return absolute


def check_target(out: Path) -> None:
    """Refuse an output path that is a file, a symlink or holds foreign entries."""
    out = _absolute(out)
    if out.is_symlink():
        raise PublishTargetError(f"{out} is a symlink; refusing to publish to it")
    if not out.exists():
        return
    if not out.is_dir():
        raise PublishTargetError(f"{out} is not a directory")
    for path in sorted(out.rglob("*")):
        rel = path.relative_to(out).as_posix()
        if path.is_symlink():
            raise PublishTargetError(f"{out} holds a foreign path: {rel}")
        if path.is_dir():
            known = rel in _ALLOWED_DIRS
        else:
            known = rel in _ALLOWED_FILES or bool(_HISTORY_RE.match(rel))
        if not known:
            raise PublishTargetError(f"{out} holds a foreign path: {rel}")


def write_site(files: Mapping[str, bytes], out: Path) -> None:
    """Write `files` under `out` through a staging directory and one rename."""
    out = _absolute(out)
    check_target(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(dir=out.parent, prefix=f".{out.name}.staging-"))
    try:
        staging.chmod(_DIR_MODE)
        for rel, data in files.items():
            target = staging / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            for folder in target.parent.relative_to(staging).parents:
                (staging / folder).chmod(_DIR_MODE)
            target.parent.chmod(_DIR_MODE)
            target.write_bytes(data)
            target.chmod(_FILE_MODE)
        if out.exists():
            shutil.rmtree(out)
        os.replace(staging, out)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def publish(conn: psycopg.Connection[Any], out: Path) -> PublishResult:
    """Check the target, read the mart and write the site to `out`."""
    out = _absolute(out)
    check_target(out)
    files, latest = build_site(conn)
    write_site(files, out)
    return PublishResult(files=tuple(sorted(files)), latest_date=latest)


def build_files(conn: psycopg.Connection[Any]) -> dict[str, bytes]:
    """Return every published file as a relative posix path and its bytes."""
    return build_site(conn)[0]


def build_site(
    conn: psycopg.Connection[Any],
) -> tuple[dict[str, bytes], date | None]:
    """Return the published files and the latest exposure date."""
    snapshot = read_snapshot(conn, load_config())
    latest_rows = [r for r in snapshot.rows if r[0] == snapshot.latest_date]
    files: dict[str, bytes] = {
        "index.html": render.index_html(snapshot).encode("utf-8"),
        "status.json": render.status_json(snapshot),
        "status.html": render.status_html(snapshot).encode("utf-8"),
        "data/exposure_latest.csv": render.exposure_csv(latest_rows),
        "data/exposure_latest.geojson": render.exposure_geojson(snapshot),
        "data/buffers_latest.geojson": render.buffers_geojson(snapshot),
        "data/postal_areas.geojson": render.postal_areas_geojson(snapshot),
    }
    for day in sorted({r[0] for r in snapshot.rows}):
        day_rows = [r for r in snapshot.rows if r[0] == day]
        files[f"data/history/{day.isoformat()}.csv"] = render.exposure_csv(day_rows)
    return files, snapshot.latest_date
