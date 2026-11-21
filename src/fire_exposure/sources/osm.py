"""Fetch the Geofabrik Australia extract and land a filtered buildings PBF.

The steps, in order:

1. Resolve `australia-latest.osm.pbf` to the dated file name with a HEAD that
   does not follow redirects, so the dated name (and not the moving `-latest`
   alias) is what gets downloaded, checksummed and logged.
2. Download the dated file to the interim tree and verify its md5 against the
   `.md5` file published beside it.
3. Read the extract date from the PBF header option
   `osmosis_replication_timestamp`.
4. Clip to the area bbox and keep only buildings with `osmium`.
5. Land the filtered PBF in the raw tree, logged in `meta.fetch_log`.
6. Record a `ref.building_version` row for the source and filtered digests.

The download is not retried: a 1 GB transfer that fails is simply re-run, and
nothing reaches the raw tree until the md5 check has passed.
"""

import contextlib
import datetime
import hashlib
import http.client
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import psycopg

from fire_exposure.config import Paths
from fire_exposure.http import FetchError, fetch, redact
from fire_exposure.landing import LandedFile, record_fetch, store_raw
from fire_exposure.sources.firms import Area, Bbox

GEOFABRIK_DIR: Final = "https://download.geofabrik.de/australia-oceania/australia/"
LATEST_URL: Final = GEOFABRIK_DIR + "australia-latest.osm.pbf"
DATASET: Final = "osm_buildings"

_GEOFABRIK_HOST: Final = "download.geofabrik.de"
_DATED_NAME = re.compile(r"^australia-\d{6}\.osm\.pbf$")
_REDIRECT_CODES: Final = frozenset({301, 302, 303, 307, 308})
_MAX_HOPS: Final = 3
_CHUNK: Final = 1 << 20
_STDERR_HEAD: Final = 200
_MD5_HEX = re.compile(r"[0-9a-fA-F]{32}")
_HEADER_OPTION: Final = "header.option.osmosis_replication_timestamp"
_BUILDING_FILTER: Final = "nwr/building!=no"
_CLIPPED_NAME: Final = "clipped.osm.pbf"


class OsmError(Exception):
    """Base class for OSM fetch failures."""


class OsmHeaderError(OsmError):
    """The PBF header has no usable osmosis_replication_timestamp option."""


class ChecksumMismatchError(OsmError):
    """The downloaded file does not match its published md5."""


class OsmiumError(OsmError):
    """osmium is missing or one of its commands failed."""


@dataclass(frozen=True, slots=True)
class Extract:
    """A dated Geofabrik extract: its URL, md5 file URL and file name."""

    url: str
    md5_url: str
    name: str


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Surface a 3xx as urllib.error.HTTPError instead of following it."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> None:
        return None


def _default_head_opener() -> Callable[..., Any]:
    return urllib.request.build_opener(_NoRedirect).open


def _location_of(
    url: str, opener: Callable[..., Any], timeout: float
) -> tuple[int, str | None]:
    """HEAD `url` and return (status, Location header or None)."""
    request = urllib.request.Request(url, method="HEAD")
    try:
        with opener(request, timeout=timeout) as response:
            status = int(response.status)
            location = response.headers.get("Location")
    except urllib.error.HTTPError as err:
        status = err.code
        location = err.headers.get("Location") if err.headers is not None else None
    except (OSError, http.client.HTTPException) as err:
        raise FetchError(f"HEAD {redact(url)} failed: {type(err).__name__}") from None
    return status, location


def resolve_latest(
    *, opener: Callable[..., Any] | None = None, timeout: float = 60
) -> Extract:
    """Resolve the `-latest` URL to the dated extract with HEAD requests only.

    Args:
        opener: Callable taking (request, timeout=...) and returning a context
            manager response. Defaults to an opener that never follows
            redirects, so each 3xx surfaces as an HTTPError.
        timeout: Per-request timeout in seconds.

    Raises:
        FetchError: The answer is not a redirect, has no Location, leaves
            https on download.geofabrik.de, or no dated name appears within
            three hops.
    """
    open_url = opener if opener is not None else _default_head_opener()
    url = LATEST_URL
    for _ in range(_MAX_HOPS):
        status, location = _location_of(url, open_url, timeout)
        if status not in _REDIRECT_CODES or not location:
            raise FetchError(f"HEAD {redact(url)} gave no redirect: HTTP {status}")
        target = urllib.parse.urljoin(url, location)
        parts = urllib.parse.urlsplit(target)
        if parts.scheme != "https" or parts.hostname != _GEOFABRIK_HOST:
            raise FetchError(f"HEAD {redact(url)} redirected off Geofabrik")
        name = parts.path.rsplit("/", 1)[-1]
        if _DATED_NAME.fullmatch(name):
            return Extract(url=target, md5_url=target + ".md5", name=name)
        url = target
    raise FetchError(f"HEAD {redact(LATEST_URL)} found no dated file in 3 hops")


def require_osmium() -> str:
    """Return the osmium path or raise OsmiumError when it is not installed."""
    path = shutil.which("osmium")
    if path is None:
        raise OsmiumError(
            "osmium-tool not found; install it (brew install osmium-tool)"
        )
    return path


def parse_md5_file(text: str) -> str:
    """Return the lowercase md5 hex from a `md5sum`-format file."""
    tokens = text.split()
    if not tokens or not _MD5_HEX.fullmatch(tokens[0]):
        raise ChecksumMismatchError("malformed md5 file")
    return tokens[0].lower()


def download_file(
    url: str,
    dest: Path,
    *,
    opener: Callable[..., Any] | None = None,
    timeout: float = 60,
) -> tuple[str, str]:
    """Stream `url` to `dest` and return (sha256 hex, md5 hex) of the bytes.

    The bytes go to `<dest>.part` and are renamed to `dest` only after a full
    read and an fsync. The `.part` file is removed on any failure. There is no
    retry: a failed 1 GB download is simply re-run.

    Raises:
        FetchError: On an HTTP error (with its status) or a network or disk
            error (with only the exception type name).
    """
    open_url = opener if opener is not None else urllib.request.urlopen
    part = dest.with_name(dest.name + ".part")
    sha256 = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open_url(url, timeout=timeout) as response, part.open("wb") as out:
            while chunk := response.read(_CHUNK):
                sha256.update(chunk)
                md5.update(chunk)
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        os.replace(part, dest)
    except urllib.error.HTTPError as err:
        raise FetchError(
            f"GET {redact(url)} failed: HTTP {err.code}", status=err.code
        ) from None
    except (OSError, http.client.HTTPException) as err:
        raise FetchError(f"GET {redact(url)} failed: {type(err).__name__}") from None
    finally:
        with contextlib.suppress(FileNotFoundError):
            part.unlink()
    return sha256.hexdigest(), md5.hexdigest()


def _run_osmium(args: list[str]) -> str:
    """Run `osmium <args>` and return stdout, raising OsmiumError on failure."""
    command = f"osmium {args[0]}"
    try:
        result = subprocess.run(
            ["osmium", *args], capture_output=True, text=True, check=False
        )
    except FileNotFoundError:
        raise OsmiumError(
            "osmium-tool not found; install it (brew install osmium-tool)"
        ) from None
    if result.returncode != 0:
        head = result.stderr.strip()[:_STDERR_HEAD]
        raise OsmiumError(f"{command} exited with status {result.returncode}: {head}")
    return result.stdout


def read_extract_date(pbf: Path) -> datetime.datetime:
    """Return the PBF header's osmosis_replication_timestamp as UTC.

    Raises:
        OsmiumError: osmium is missing or fails on the file.
        OsmHeaderError: The option is absent or not an ISO timestamp.
    """
    stdout = _run_osmium(["fileinfo", "-g", _HEADER_OPTION, str(pbf)]).strip()
    if not stdout:
        raise OsmHeaderError(
            f"{pbf.name} has no osmosis_replication_timestamp header option"
        )
    try:
        stamp = datetime.datetime.fromisoformat(stdout)
    except ValueError:
        raise OsmHeaderError(
            f"{pbf.name} has an unparsable osmosis_replication_timestamp"
        ) from None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=datetime.UTC)
    return stamp.astimezone(datetime.UTC)


def clip_and_filter(
    source: Path, filtered: Path, *, bbox: Bbox, work_dir: Path
) -> None:
    """Clip `source` to `bbox` and keep buildings, writing `filtered`.

    The smart strategy completes the member ways of multipolygon relations.
    The filter also keeps the nodes and member ways its matches reference. The
    clipped intermediate in `work_dir` is removed afterwards.
    """
    clipped = work_dir / _CLIPPED_NAME
    box = f"{bbox.west!r},{bbox.south!r},{bbox.east!r},{bbox.north!r}"
    try:
        _run_osmium(
            [
                "extract",
                f"--bbox={box}",
                "--strategy=smart",
                "--overwrite",
                "-o",
                str(clipped),
                str(source),
            ]
        )
        _run_osmium(
            [
                "tags-filter",
                "--overwrite",
                "-o",
                str(filtered),
                str(clipped),
                _BUILDING_FILTER,
            ]
        )
    finally:
        with contextlib.suppress(FileNotFoundError):
            clipped.unlink()


def insert_building_version(
    conn: psycopg.Connection[Any],
    *,
    extract_date: datetime.date,
    source_sha256: str,
    filtered_sha256: str,
) -> int:
    """Insert a `ref.building_version` row and return its id.

    A rerun with the same digests inserts nothing and returns the existing id.
    """
    conn.execute(
        "INSERT INTO ref.building_version"
        " (extract_date, source_sha256, filtered_sha256)"
        " VALUES (%s, %s, %s)"
        " ON CONFLICT (source_sha256, filtered_sha256) DO NOTHING",
        (extract_date, source_sha256, filtered_sha256),
    )
    row = conn.execute(
        "SELECT version_id FROM ref.building_version"
        " WHERE source_sha256 = %s AND filtered_sha256 = %s",
        (source_sha256, filtered_sha256),
    ).fetchone()
    assert row is not None  # the insert or an earlier run left the row
    return int(row[0])


def fetch_osm(
    conn: psycopg.Connection[Any],
    *,
    extract: Extract,
    area: Area,
    paths: Paths,
    get_opener: Callable[..., Any] | None,
    run_id: str | None = None,
) -> tuple[LandedFile, int]:
    """Download, verify, filter, land and register one dated extract.

    Nothing is written under the raw tree until the md5 has matched and
    osmium has produced the filtered file. The downloaded source stays in the
    interim tree (scratch) after a successful run.

    Returns:
        The landed filtered PBF and its `ref.building_version` id.

    Raises:
        OsmiumError: osmium is missing or a command failed.
        FetchError: A download failed.
        ChecksumMismatchError: The md5 file is malformed or does not match.
        OsmHeaderError: The PBF header has no usable timestamp.
        LandingConflictError: The landed path already holds different bytes.
    """
    require_osmium()
    md5_text = fetch(extract.md5_url, opener=get_opener).decode(
        "utf-8", errors="replace"
    )
    expected = parse_md5_file(md5_text)

    scratch = paths.interim / DATASET
    source = scratch / extract.name
    source_sha256, actual = download_file(extract.url, source, opener=get_opener)
    if actual != expected:
        source.unlink(missing_ok=True)
        raise ChecksumMismatchError(
            f"md5 of {extract.name} does not match its .md5 file"
        )

    extract_date = read_extract_date(source)
    stem = extract.name.removesuffix(".osm.pbf")
    filtered_name = f"{stem}.{area.key}-buildings.osm.pbf"
    work_dir = scratch / f"{stem}.{area.key}-work"
    work_dir.mkdir(parents=True, exist_ok=True)
    filtered = scratch / filtered_name
    clip_and_filter(source, filtered, bbox=area.bbox, work_dir=work_dir)

    landed = store_raw(
        DATASET, extract_date, filtered_name, filtered.read_bytes(), paths=paths
    )
    record_fetch(conn, url=extract.url, landed=landed, run_id=run_id)
    version_id = insert_building_version(
        conn,
        extract_date=extract_date.date(),
        source_sha256=source_sha256,
        filtered_sha256=landed.sha256,
    )
    return landed, version_id
