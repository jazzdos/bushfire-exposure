"""Raw landing store and fetch log.

`store_raw` writes one downloaded file under
`<data_root>/raw/<dataset>/<as_of>/<name>` with a `<name>.sha256` sidecar in
sha256sum format. A landed file is never overwritten: storing the same bytes
again is a no-op and storing different bytes raises `LandingConflictError`.
`record_fetch` logs a landed file in `meta.fetch_log` with the URL redacted.
"""

# Adapted from accu-tracker/src/accu_tracker/ingest.py (store_snapshot) at e4ab580
# Adapted from accu-tracker/src/accu_tracker/fetchlog.py at e4ab580
# Adapted from geospatial-framework/src/geoframe/data.py (store_snapshot) at f241e1b

import contextlib
import datetime
import hashlib
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg

from fire_exposure.config import Paths
from fire_exposure.http import redact

SIDECAR_SUFFIX = ".sha256"
AS_OF_FORMAT = "%Y%m%dT%H%M%SZ"

_INSERT_FETCH_LOG = """
INSERT INTO meta.fetch_log
    (dataset, as_of, url_redacted, path, sha256, bytes, fetched_at, run_id)
VALUES (%s, %s, %s, %s, %s, %s, COALESCE(%s, now()), %s)
RETURNING id
"""


class LandingConflictError(Exception):
    """Different bytes, or a mismatching sidecar, for an already landed file."""


@dataclass(frozen=True, slots=True)
class LandedFile:
    """A file in the raw landing tree.

    Args:
        path: The landed file.
        sidecar: The sha256sum-format checksum file beside it.
        relative_path: POSIX path of the file relative to the data root.
        dataset: Dataset directory name.
        as_of: Rendered UTC fetch stamp, the directory name under the dataset.
        sha256: Hex digest of the file bytes.
        size: File size in bytes.
        created: True when this call wrote the file, False when it already existed.
    """

    path: Path
    sidecar: Path
    relative_path: str
    dataset: str
    as_of: str
    sha256: str
    size: int
    created: bool


def format_as_of(dt: datetime.datetime) -> str:
    """Render a timezone-aware datetime as a UTC stamp, seconds precision."""
    return dt.astimezone(datetime.UTC).strftime(AS_OF_FORMAT)


def _check_component(label: str, value: str) -> None:
    if (
        not value
        or value in {".", ".."}
        or any(char in value for char in ("/", "\\", "\0"))
    ):
        raise ValueError(f"invalid {label} {value!r}")


def _write_atomic(target: Path, data: bytes) -> None:
    """Write `data` to `target` through a temp file in the same directory."""
    descriptor, temp_name = tempfile.mkstemp(
        dir=target.parent, prefix=".", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, target)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp_name)
        raise


def _sidecar_digest(sidecar: Path) -> str | None:
    """Digest recorded in a sidecar, or None when the sidecar is absent."""
    try:
        text = sidecar.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    return text.split(maxsplit=1)[0] if text.strip() else ""


def store_raw(
    dataset: str,
    as_of: datetime.datetime,
    name: str,
    data: bytes,
    *,
    paths: Paths | None = None,
) -> LandedFile:
    """Land `data` as `raw/<dataset>/<as_of>/<name>` with a checksum sidecar.

    Args:
        dataset: Dataset directory name.
        as_of: Timezone-aware fetch time, rendered by `format_as_of`.
        name: File name, without directory parts.
        data: File bytes.
        paths: Roots to write under, default `Paths.from_env()`.

    Returns:
        The landed file, with `created` False when identical bytes were already
        there.

    Raises:
        ValueError: `dataset` or `name` is empty, a dot name, holds a path
            separator or NUL, or `name` ends in `.sha256`.
        TypeError: `as_of` is not a timezone-aware datetime.
        LandingConflictError: Different bytes, or a sidecar with a different
            digest, already exist for this file.
    """
    _check_component("dataset", dataset)
    _check_component("name", name)
    if name.endswith(SIDECAR_SUFFIX):
        raise ValueError(f"name {name!r} collides with the {SIDECAR_SUFFIX} sidecar")
    if not isinstance(as_of, datetime.datetime) or as_of.utcoffset() is None:
        raise TypeError(f"as_of must be a timezone-aware datetime, got {as_of!r}")

    roots = Paths.from_env() if paths is None else paths
    stamp = format_as_of(as_of)
    target = roots.raw / dataset / stamp / name
    sidecar = target.with_name(name + SIDECAR_SUFFIX)
    digest = hashlib.sha256(data).hexdigest()
    sidecar_text = f"{digest}  {name}\n".encode()

    created = False
    if target.exists():
        if target.read_bytes() != data:
            raise LandingConflictError(
                f"{target} already holds different bytes, refusing to overwrite"
            )
        recorded = _sidecar_digest(sidecar)
        if recorded is not None and recorded != digest:
            raise LandingConflictError(
                f"{sidecar} records digest {recorded!r}, file digest is {digest}"
            )
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        _write_atomic(target, data)
        created = True
    if created or not sidecar.exists():
        _write_atomic(sidecar, sidecar_text)

    return LandedFile(
        path=target,
        sidecar=sidecar,
        relative_path=target.relative_to(roots.data_root).as_posix(),
        dataset=dataset,
        as_of=stamp,
        sha256=digest,
        size=len(data),
        created=created,
    )


def record_fetch(
    conn: psycopg.Connection[Any],
    *,
    url: str,
    landed: LandedFile,
    fetched_at: datetime.datetime | None = None,
    run_id: str | None = None,
) -> int:
    """Insert one `meta.fetch_log` row for `landed` and return its id.

    Only the redacted URL is stored. When `fetched_at` is None the column
    default applies.
    """
    row = conn.execute(
        _INSERT_FETCH_LOG,
        (
            landed.dataset,
            landed.as_of,
            redact(url),
            landed.relative_path,
            landed.sha256,
            landed.size,
            fetched_at,
            run_id,
        ),
    ).fetchone()
    assert row is not None  # RETURNING always yields a row
    return int(row[0])
