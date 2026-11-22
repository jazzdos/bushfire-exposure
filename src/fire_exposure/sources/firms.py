"""FIRMS area API client; NRT or SP routing; keys never logged."""

from __future__ import annotations

import csv
import functools
import importlib.resources
import io
import logging
import math
import os
import tempfile
import time
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal, NamedTuple

from fire_exposure.http import FetchError, fetch, redact
from fire_exposure.sources.firms_parse import SOURCES, parse_hotspots

logger = logging.getLogger(__name__)

Opener = Callable[..., Any]

_AREA_URL = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"
_BBOX_FIELDS = ("west", "south", "east", "north")
_SENSOR_KEYS = ("from", "until")
_AVAILABILITY_URL = "https://firms.modaps.eosdis.nasa.gov/api/data_availability/csv"
_AVAILABILITY_HEADER = ("data_id", "min_date", "max_date")
_MASK = "***"


class FirmsError(Exception):
    """Base class for FIRMS client failures."""


class FirmsAuthError(FirmsError):
    """FIRMS rejected the MAP_KEY."""


class FirmsRateLimited(FirmsError):
    """FIRMS reported the transaction limit was reached."""


class FirmsRequestError(FirmsError):
    """FIRMS rejected the request as invalid."""


class FirmsResponseError(FirmsError):
    """FIRMS returned a body that is not the expected CSV."""


class FirmsTruncatedError(FirmsError):
    """A FIRMS CSV body was cut short or has rows the parser dropped."""


class FirmsUnavailableError(FirmsError):
    """No FIRMS source covers the sensor on the requested day."""


def _classify_text(text: str) -> FirmsError | None:
    """Map a FIRMS plain-text error body to an exception, or None if unknown."""
    stripped = text.strip()
    lowered = stripped.lower()
    if stripped.startswith("Invalid MAP_KEY"):
        return FirmsAuthError(stripped)
    if "limit" in lowered or "exceed" in lowered:
        return FirmsRateLimited(stripped)
    if stripped.startswith("Invalid"):
        return FirmsRequestError(stripped)
    return None


class DateRange(NamedTuple):
    first: date
    last: date


Availability = Mapping[str, DateRange]


class Bbox(NamedTuple):
    west: float
    south: float
    east: float
    north: float


@dataclass(frozen=True, slots=True)
class SensorRange:
    """Inclusive UTC date range a sensor is requested for; None is open."""

    first: date | None
    last: date | None


@dataclass(frozen=True, slots=True)
class Area:
    key: str
    bbox: Bbox
    abs_state_code: str
    sensors: Mapping[str, SensorRange]


def _is_plain_date(value: object) -> bool:
    return isinstance(value, date) and not isinstance(value, datetime)


def _check_bbox(bbox: Bbox, where: str) -> None:
    if not bbox.west < bbox.east:
        raise ValueError(f"{where}: west must be less than east")
    if not bbox.south < bbox.north:
        raise ValueError(f"{where}: south must be less than north")


def _check_source(source: str) -> None:
    if source not in SOURCES:
        raise ValueError(f"unknown FIRMS source {source!r}; known: {list(SOURCES)}")


def _check_day_range(day_range: int) -> None:
    if type(day_range) is not int or not 1 <= day_range <= 5:
        raise ValueError("day_range must be an int from 1 to 5")


def _parse_sensor(area_key: str, name: str, table: object) -> SensorRange:
    where = f"areas.{area_key}.sensors.{name}"
    if f"{name}_NRT" not in SOURCES or f"{name}_SP" not in SOURCES:
        raise ValueError(
            f"{where}: unknown sensor {name!r}; both {name}_NRT and {name}_SP "
            "must be FIRMS sources"
        )
    if not isinstance(table, dict):
        raise ValueError(f"{where}: must be a table")
    unknown = sorted(set(table) - set(_SENSOR_KEYS))
    if unknown:
        raise ValueError(
            f"{where}: unknown keys {unknown}; allowed: {list(_SENSOR_KEYS)}"
        )
    for field in _SENSOR_KEYS:
        if field in table and not _is_plain_date(table[field]):
            raise ValueError(f"{where}: {field} must be a TOML date")
    first = table.get("from")
    last = table.get("until")
    if first is not None and last is not None and first > last:
        raise ValueError(f"{where}: from {first} is after until {last}")
    return SensorRange(first=first, last=last)


def _parse_area(key: str, table: object) -> Area:
    where = f"areas.{key}"
    if not isinstance(table, dict):
        raise ValueError(f"{where}: must be a table")
    code = table.get("abs_state_code")
    if not isinstance(code, str):
        raise ValueError(f"{where}: abs_state_code must be a string")
    raw = table.get("bbox")
    if not isinstance(raw, dict):
        raise ValueError(f"{where}: bbox table is required")
    missing = [f for f in _BBOX_FIELDS if f not in raw]
    if missing:
        raise ValueError(f"{where}.bbox: missing keys {missing}")
    for field in _BBOX_FIELDS:
        value = raw[field]
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ValueError(f"{where}.bbox: {field} must be a number")
    bbox = Bbox(*(float(raw[f]) for f in _BBOX_FIELDS))
    _check_bbox(bbox, f"{where}.bbox")
    sensors = {
        name: _parse_sensor(key, name, sensor)
        for name, sensor in (table.get("sensors") or {}).items()
    }
    return Area(
        key=key,
        bbox=bbox,
        abs_state_code=code,
        sensors=MappingProxyType(sensors),
    )


def parse_areas(text: str) -> dict[str, Area]:
    """Parse and validate areas.toml text; raise ValueError on any problem."""
    data = tomllib.loads(text)
    areas = data.get("areas")
    if not isinstance(areas, dict) or not areas:
        raise ValueError("areas: at least one [areas.<key>] table is required")
    return {key: _parse_area(key, table) for key, table in areas.items()}


@functools.cache
def _load_areas() -> Mapping[str, Area]:
    text = (
        importlib.resources.files("fire_exposure")
        .joinpath("areas.toml")
        .read_text(encoding="utf-8")
    )
    return MappingProxyType(parse_areas(text))


def load_areas() -> Mapping[str, Area]:
    """The packaged areas, parsed once and read-only."""
    return _load_areas()


def sensors_for(area_key: str, day: date) -> tuple[str, ...]:
    """Sensors of the area whose inclusive range covers `day`, in file order."""
    areas = load_areas()
    if area_key not in areas:
        raise ValueError(f"unknown area {area_key!r}; known: {list(areas)}")
    return tuple(
        name
        for name, rng in areas[area_key].sensors.items()
        if (rng.first is None or rng.first <= day)
        and (rng.last is None or day <= rng.last)
    )


def _check_key(key: str) -> None:
    if not key or any(c in "/?#" or c.isspace() for c in key):
        raise ValueError("FIRMS key must be non-empty without '/', '?', '#' or space")


def _format_coord(value: float) -> str:
    """Shortest round-trip text for a coordinate; whole numbers lose the '.0'."""
    return repr(float(value)).removesuffix(".0")


def area_url(
    key: str,
    source: str,
    bbox: Bbox,
    day_range: int,
    start: date | None = None,
) -> str:
    """Build the FIRMS area CSV URL. Error messages never include `key`."""
    _check_key(key)
    _check_source(source)
    _check_day_range(day_range)
    _check_bbox(bbox, "bbox")
    if start is not None and not _is_plain_date(start):
        raise ValueError("start must be a plain date, not a datetime")
    coords = ",".join(_format_coord(v) for v in bbox)
    url = f"{_AREA_URL}/{key}/{source}/{coords}/{day_range}"
    if start is not None:
        url += f"/{start.isoformat()}"
    return url


def transaction_cost(source: str, bbox: Bbox, day_range: int) -> int:
    """FIRMS transactions one request uses: 60 degree tiles x weight x days."""
    _check_source(source)
    _check_day_range(day_range)
    _check_bbox(bbox, "bbox")
    tiles = math.ceil((bbox.east - bbox.west) / 60) * math.ceil(
        (bbox.north - bbox.south) / 60
    )
    weight = 2 if source.startswith("VIIRS") else 0.5
    return math.ceil(tiles * weight * day_range)


def utc_today() -> date:
    return datetime.now(UTC).date()


def parse_availability(text: str) -> Availability:
    """Parse the data_availability CSV into per-source date ranges."""
    reader = csv.DictReader(io.StringIO(text))
    if not set(_AVAILABILITY_HEADER) <= set(reader.fieldnames or ()):
        raise FirmsResponseError(
            f"data availability header must contain {list(_AVAILABILITY_HEADER)}"
        )
    table: dict[str, DateRange] = {}
    for row in reader:
        data_id = (row["data_id"] or "").strip()
        try:
            first = date.fromisoformat((row["min_date"] or "").strip())
            last = date.fromisoformat((row["max_date"] or "").strip())
        except ValueError:
            if data_id in SOURCES:
                raise FirmsResponseError(
                    f"data availability row {data_id} has an invalid date"
                ) from None
            continue
        if data_id in SOURCES:
            table[data_id] = DateRange(first, last)
    return MappingProxyType(table)


def _read_cached(path: Path) -> Availability | None:
    try:
        return parse_availability(path.read_text(encoding="utf-8"))
    except (FirmsResponseError, UnicodeDecodeError, OSError) as exc:
        logger.warning(
            "ignoring unusable availability cache %s: %s", path.name, type(exc).__name__
        )
        return None


def _write_atomic(path: Path, text: str) -> None:
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


_EXCERPT_CHARS = 200


def _is_csv_header(line: str) -> bool:
    return {"latitude", "longitude"} <= set(line.split(","))


def _is_csv_text(text: str) -> bool:
    lines = text.splitlines()
    return bool(lines) and _is_csv_header(lines[0])


def _is_availability_text(text: str) -> bool:
    lines = text.splitlines()
    return bool(lines) and lines[0] == ",".join(_AVAILABILITY_HEADER)


def _get_text(
    url: str,
    key: str,
    opener: Opener | None,
    sleep: Callable[[float], None],
    *,
    is_expected: Callable[[str], bool],
    unexpected: str,
) -> str:
    """GET `url` as text, mapping FIRMS failures to FirmsError subclasses.

    Decodes leniently and strips a BOM. A 200 body that `is_expected` rejects is
    classified as a FIRMS plain-text error, else raised as FirmsResponseError
    with a short excerpt. The key is masked before the excerpt is cut, so a key
    straddling the cut cannot leak a prefix.
    """
    safe_url = redact(url)
    try:
        raw = fetch(url, opener=opener, sleep=sleep)
    except FetchError as exc:
        classified = _classify_text(exc.body_head.replace(key, _MASK))
        if classified is not None:
            raise classified from None
        if exc.status == 429:
            raise FirmsRateLimited(str(exc)) from None
        # An HTTP 401 or 403 is an auth rejection even with an empty or
        # unrecognised body.
        if exc.status in (401, 403):
            raise FirmsAuthError(str(exc).replace(key, _MASK)) from None
        raise
    text = raw.decode("utf-8", errors="replace").removeprefix("\ufeff")
    if not is_expected(text):
        excerpt = text.replace(key, _MASK)[:_EXCERPT_CHARS]
        classified = _classify_text(excerpt)
        if classified is not None:
            raise classified
        raise FirmsResponseError(
            f"GET {safe_url}: {unexpected}; body starts {excerpt!r}"
        )
    return text


def availability(
    key: str,
    opener: Opener | None,
    cache_dir: Path,
    *,
    clock: Callable[[], date] = utc_today,
    sleep: Callable[[float], None] = time.sleep,
) -> Availability:
    """Fetch the data availability table, cached once per UTC day.

    An opener of None means the real urlopen.
    """
    _check_key(key)
    url = f"{_AVAILABILITY_URL}/{key}/ALL"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"data_availability_{clock().isoformat()}.csv"
    if cache_file.exists():
        cached = _read_cached(cache_file)
        if cached is not None:
            return cached
    logger.info("GET %s", redact(url))
    text = _get_text(
        url,
        key,
        opener,
        sleep,
        is_expected=_is_availability_text,
        unexpected="unexpected data availability response",
    )
    table = parse_availability(text)
    _write_atomic(cache_file, text)
    return table


def route(sensor: str, day: date, availability: Availability) -> str | None:
    """SP source when it covers `day`, else NRT when it does, else None."""
    nrt = f"{sensor}_NRT"
    if nrt not in SOURCES:
        raise ValueError(f"unknown FIRMS sensor {sensor!r}")
    for source in (f"{sensor}_SP", nrt):
        rng = availability.get(source)
        if rng is not None and rng.first <= day <= rng.last:
            return source
    return None


@dataclass(frozen=True, slots=True)
class FirmsBody:
    """One validated FIRMS response: UTF-8 CSV bytes (BOM stripped) and provenance."""

    body: bytes
    source: str
    product: Literal["NRT", "SP"]
    url_redacted: str
    transactions: int


def _check_last_row_whole(safe_url: str, lines: list[str]) -> None:
    """Raise FirmsTruncatedError when an unterminated body's last row is cut.

    The live area endpoint sends no trailing newline, so a complete body and one
    cut inside its last row both lack one. The last row is whole when it has the
    header's field count and a non-empty last field.
    """
    header = next(csv.reader([lines[0]]))
    last = next(csv.reader([lines[-1]]))
    if len(last) != len(header):
        reason = f"{len(last)} fields, header has {len(header)}"
    elif not last[-1]:
        reason = "last field is empty"
    else:
        return
    raise FirmsTruncatedError(
        f"GET {safe_url}: body has no trailing newline and its last row is "
        f"incomplete ({reason})"
    )


def fetch_source_day(
    key: str,
    source: str,
    day: date,
    bbox: Bbox,
    opener: Opener | None,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> FirmsBody:
    """Fetch one UTC day of one FIRMS source and check the CSV is whole.

    An opener of None means the real urlopen. A body without a trailing newline
    is accepted when its last row is whole (the live endpoint sends none).

    Raises:
        FirmsAuthError, FirmsRequestError, FirmsRateLimited: FIRMS rejected the
            request, in an HTTP error or a 200 plain-text body. FirmsAuthError
            also covers any HTTP 401 or 403 with an empty or unrecognised body.
        FirmsResponseError: The body is not a CSV (including an empty body).
        FirmsTruncatedError: The body is cut short or a row did not parse.
        FirmsSchemaError, FirmsRowError: The CSV does not match the source.
        FetchError: Any other HTTP or network failure.
    """
    url = area_url(key, source, bbox, 1, day)
    safe_url = redact(url)
    text = _get_text(
        url,
        key,
        opener,
        sleep,
        is_expected=_is_csv_text,
        unexpected="response is not a FIRMS CSV",
    )
    lines = text.splitlines()
    if not text.endswith("\n"):
        _check_last_row_whole(safe_url, lines)
    rows = parse_hotspots(source, text)
    if len(rows) != len(lines) - 1:
        raise FirmsTruncatedError(
            f"GET {safe_url}: parsed {len(rows)} rows from {len(lines) - 1} data lines"
        )
    logger.info("GET %s source=%s rows=%d", safe_url, source, len(rows))
    return FirmsBody(
        body=text.encode("utf-8"),
        source=source,
        product="SP" if source.endswith("_SP") else "NRT",
        url_redacted=safe_url,
        transactions=transaction_cost(source, bbox, 1),
    )


def fetch_day(
    key: str,
    sensor: str,
    day: date,
    bbox: Bbox,
    opener: Opener | None,
    *,
    availability: Availability,
    sleep: Callable[[float], None] = time.sleep,
) -> FirmsBody:
    """Route `sensor` for `day` to SP or NRT and fetch that source.

    Unavailable is different from empty: when no source covers the day this
    raises FirmsUnavailableError and makes no request, while a covered day with
    no hotspots returns a header-only body. `availability` is a keyword because
    routing needs it (the story signature omitted it).
    """
    source = route(sensor, day, availability)
    if source is None:
        raise FirmsUnavailableError(
            f"no FIRMS source covers sensor {sensor} on {day.isoformat()}"
        )
    return fetch_source_day(key, source, day, bbox, opener, sleep=sleep)
