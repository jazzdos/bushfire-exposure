"""Parse NASA FIRMS area-API CSV bodies into typed hotspot rows.

Columns are read by header name, never by position, so a reordered or widened
header still parses. A missing required column raises FirmsSchemaError naming
every missing column; a bad value raises FirmsRowError naming the CSV line and
column.
"""

from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime

SOURCES: tuple[str, ...] = (
    "VIIRS_SNPP_NRT",
    "VIIRS_NOAA20_NRT",
    "VIIRS_NOAA21_NRT",
    "MODIS_NRT",
    "VIIRS_SNPP_SP",
    "VIIRS_NOAA20_SP",
    "VIIRS_NOAA21_SP",
    "MODIS_SP",
)

_COMMON_COLUMNS: tuple[str, ...] = (
    "latitude",
    "longitude",
    "scan",
    "track",
    "acq_date",
    "acq_time",
    "satellite",
    "instrument",
    "confidence",
    "version",
    "frp",
    "daynight",
)

# Adapted from ZZ. Archive/Bushfire/src/bushfire/detect/schema.py at a2ae14f
# The VIIRS 375 m product reports confidence as l/n/h; these are representative
# band centres, our convention (FIRMS defines the classes, not the numbers).
VIIRS_CONFIDENCE_PCT: dict[str, float] = {
    "l": 25.0,  # low
    "n": 50.0,  # nominal
    "h": 90.0,  # high
}

_ID_COORD_DP = 5
_ID_TIME_FMT = "%Y-%m-%dT%H:%M"


class FirmsSchemaError(ValueError):
    """The CSV header lacks required columns, or there is no header."""


class FirmsRowError(ValueError):
    """A CSV row holds a value that cannot be parsed or is out of range."""


@dataclass(frozen=True, slots=True)
class Hotspot:
    lon: float
    lat: float
    acquired_at: datetime
    instrument: str
    satellite: str
    confidence_pct: float
    confidence_raw: str
    frp: float
    scan: float
    track: float
    daynight: str
    version: str
    type: int | None
    bright_ti4: float | None
    bright_ti5: float | None
    brightness: float | None
    bright_t31: float | None
    hotspot_id: str


def _check_source(source: str) -> None:
    if source not in SOURCES:
        raise ValueError(f"unknown FIRMS source {source!r}; known: {list(SOURCES)}")


def _family(source: str) -> str:
    return "VIIRS" if source.startswith("VIIRS") else "MODIS"


def _is_sp(source: str) -> bool:
    return source.endswith("_SP")


def required_columns(source: str) -> tuple[str, ...]:
    """Columns the CSV for `source` must carry."""
    _check_source(source)
    if _family(source) == "VIIRS":
        cols = (*_COMMON_COLUMNS, "bright_ti4", "bright_ti5")
    else:
        cols = (*_COMMON_COLUMNS, "brightness", "bright_t31")
    return (*cols, "type") if _is_sp(source) else cols


# Adapted from ZZ. Archive/Bushfire/src/bushfire/detect/schema.py at a2ae14f
def hotspot_id(
    *,
    lon: float,
    lat: float,
    acquired_at: datetime,
    instrument: str,
    satellite: str,
) -> str:
    """Stable dedupe key: sha1 of rounded lon/lat, UTC minute, instrument, satellite."""
    parts = [
        f"{round(float(lon), _ID_COORD_DP):.5f}",
        f"{round(float(lat), _ID_COORD_DP):.5f}",
        acquired_at.astimezone(UTC).strftime(_ID_TIME_FMT),
        instrument.upper(),
        str(satellite),
    ]
    return hashlib.sha1("|".join(parts).encode()).hexdigest()


def _row_error(line: int, column: str, message: str) -> FirmsRowError:
    return FirmsRowError(f"line {line}, column {column!r}: {message}")


def _parse_acquired_at(line: int, date_raw: str, time_raw: str) -> datetime:
    if not (time_raw.isascii() and time_raw.isdigit() and len(time_raw) <= 4):
        raise _row_error(line, "acq_time", f"expected 1 to 4 digits, got {time_raw!r}")
    padded = time_raw.zfill(4)
    hour, minute = int(padded[:2]), int(padded[2:])
    if hour > 23 or minute > 59:
        raise _row_error(line, "acq_time", f"not a valid HHMM time: {time_raw!r}")
    try:
        day = datetime.strptime(date_raw, "%Y-%m-%d")
    except ValueError:
        raise _row_error(
            line, "acq_date", f"expected YYYY-MM-DD, got {date_raw!r}"
        ) from None
    return day.replace(hour=hour, minute=minute, tzinfo=UTC)


def _parse_float(line: int, column: str, raw: str) -> float:
    try:
        return float(raw)
    except ValueError:
        raise _row_error(line, column, f"expected a number, got {raw!r}") from None


def _parse_confidence(line: int, family: str, raw: str) -> float:
    if family == "VIIRS":
        try:
            return VIIRS_CONFIDENCE_PCT[raw.strip().lower()]
        except KeyError:
            raise _row_error(
                line, "confidence", f"unknown VIIRS category {raw!r}"
            ) from None
    pct = _parse_float(line, "confidence", raw)
    if not 0 <= pct <= 100:
        raise _row_error(line, "confidence", f"outside 0..100: {raw!r}")
    return pct


def parse_hotspots(source: str, text: str) -> list[Hotspot]:
    """Parse a FIRMS area-API CSV body for `source` into hotspot rows."""
    required = required_columns(source)
    family = _family(source)
    reader = csv.DictReader(text.splitlines())
    header = reader.fieldnames
    if header is None:
        raise FirmsSchemaError(f"{source}: CSV has no header")
    missing = sorted(set(required) - set(header))
    if missing:
        raise FirmsSchemaError(f"{source}: missing columns: {', '.join(missing)}")

    hotspots: list[Hotspot] = []
    for row in reader:
        line = reader.line_num

        def get(column: str, row: dict[str, str] = row, line: int = line) -> str:
            value = row.get(column)
            if value is None:
                raise _row_error(line, column, "value missing from row")
            return value

        instrument = get("instrument")
        if instrument.upper() != family:
            raise _row_error(
                line,
                "instrument",
                f"expected {family} for {source}, got {instrument!r}",
            )
        acquired_at = _parse_acquired_at(line, get("acq_date"), get("acq_time"))
        lon = _parse_float(line, "longitude", get("longitude"))
        lat = _parse_float(line, "latitude", get("latitude"))
        satellite = get("satellite")
        type_: int | None = None
        if _is_sp(source):
            try:
                type_ = int(get("type"))
            except ValueError:
                raise _row_error(
                    line, "type", f"expected an integer, got {get('type')!r}"
                ) from None
        viirs = family == "VIIRS"
        bright_ti4 = (
            _parse_float(line, "bright_ti4", get("bright_ti4")) if viirs else None
        )
        bright_ti5 = (
            _parse_float(line, "bright_ti5", get("bright_ti5")) if viirs else None
        )
        brightness = (
            None if viirs else _parse_float(line, "brightness", get("brightness"))
        )
        bright_t31 = (
            None if viirs else _parse_float(line, "bright_t31", get("bright_t31"))
        )
        confidence_raw = get("confidence")
        hotspots.append(
            Hotspot(
                lon=lon,
                lat=lat,
                acquired_at=acquired_at,
                instrument=instrument,
                satellite=satellite,
                confidence_pct=_parse_confidence(line, family, confidence_raw),
                confidence_raw=confidence_raw,
                frp=_parse_float(line, "frp", get("frp")),
                scan=_parse_float(line, "scan", get("scan")),
                track=_parse_float(line, "track", get("track")),
                daynight=get("daynight"),
                version=get("version"),
                type=type_,
                bright_ti4=bright_ti4,
                bright_ti5=bright_ti5,
                brightness=brightness,
                bright_t31=bright_t31,
                hotspot_id=hotspot_id(
                    lon=lon,
                    lat=lat,
                    acquired_at=acquired_at,
                    instrument=instrument,
                    satellite=satellite,
                ),
            )
        )
    return hotspots
