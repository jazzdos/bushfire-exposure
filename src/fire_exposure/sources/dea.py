"""Digital Earth Australia (DEA) Hotspots WFS client for VIIRS verification.

Fetches AFIMG (VIIRS 375 m) detections for NOAA 20 and NOAA 21 so they can be
compared with the FIRMS detections in core.hotspot. DEA needs no key. This
module holds no SQL; callers catch both DeaError and fire_exposure.http.FetchError.
"""

# Adapted from Bushfire/src/bushfire/io/dea_hotspots.py at a2ae14f

from __future__ import annotations

import json
import logging
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

from fire_exposure import http
from fire_exposure.sources.firms import Bbox, _format_coord

logger = logging.getLogger(__name__)

DEA_WFS_URL: Final = "https://hotspots.dea.ga.gov.au/geoserver/public/wfs"
DEA_TYPENAME: Final = "public:hotspots"
# VIIRS 375 m. DEA also serves AFMOD, LANDGATE VIIRS and Himawari BRIGHT AHI;
# none are used.
PRODUCT: Final = "AFIMG"
# FIRMS sensor name to DEA satellite name (FIRMS satellite codes are N20 and N21).
SENSOR_SATELLITES: Final = {"VIIRS_NOAA20": "NOAA 20", "VIIRS_NOAA21": "NOAA 21"}
DEFAULT_PAGE_SIZE: Final = 1000
MAX_PAGES: Final = 500
USER_AGENT: Final = "fire-exposure-pipeline/0.1 (DEA Hotspots verification)"

Opener = Callable[..., Any]


class DeaError(Exception):
    """Base class for DEA client failures."""


class DeaResponseError(DeaError):
    """DEA returned a body that is not the expected GeoJSON FeatureCollection."""


class DeaPageLimitError(DeaError):
    """A query needed more than MAX_PAGES pages."""


@dataclass(frozen=True, slots=True)
class Detection:
    """One DEA detection; acquired_at is timezone-aware UTC."""

    satellite: str
    acquired_at: datetime
    longitude: float
    latitude: float


@dataclass(frozen=True, slots=True)
class DeaPage:
    """One raw WFS response; index is the 0-based page number."""

    url: str
    body: bytes
    index: int


def _iso_z(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_cql(bbox: Bbox, start: datetime, end: datetime) -> str:
    """CQL filter for the half-open window [start, end) over the bbox.

    The trailing CRS in BBOX is required: without it the same query returned
    0 rows on 2026-11-20.
    """
    west, south, east, north = (_format_coord(v) for v in bbox)
    satellites = ",".join(f"'{name}'" for name in SENSOR_SATELLITES.values())
    clauses = (
        f"BBOX(geometry,{west},{south},{east},{north},'EPSG:4326')",
        f"datetime >= '{_iso_z(start)}'",
        f"datetime < '{_iso_z(end)}'",
        f"product = '{PRODUCT}'",
        f"satellite IN ({satellites})",
    )
    return " AND ".join(clauses)


def page_url(cql: str, count: int, start_index: int) -> str:
    """WFS 2.0.0 GetFeature URL.

    GeoServer refuses to page a CQL query without sortBy.
    """
    query = urllib.parse.urlencode(
        {
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": DEA_TYPENAME,
            "outputFormat": "application/json",
            "srsName": "EPSG:4326",
            "count": count,
            "startIndex": start_index,
            "cql_filter": cql,
            "sortBy": "id",
        }
    )
    return f"{DEA_WFS_URL}?{query}"


def default_opener(url: str, timeout: float = 60) -> Any:
    """urlopen with the client User-Agent; used when no opener is injected."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(request, timeout=timeout)


def _bad(message: str) -> DeaResponseError:
    return DeaResponseError(message)


def _parse_feature(feature: object, position: int) -> Detection:
    if not isinstance(feature, dict):
        raise _bad(f"feature {position} is not an object")
    geometry = feature.get("geometry")
    if not isinstance(geometry, dict) or geometry.get("type") != "Point":
        raise _bad(f"feature {position} has no Point geometry")
    coords = geometry.get("coordinates")
    if (
        not isinstance(coords, list)
        or len(coords) < 2
        or not all(
            isinstance(c, int | float) and not isinstance(c, bool) for c in coords[:2]
        )
    ):
        raise _bad(f"feature {position} has bad Point coordinates")
    props = feature.get("properties")
    if not isinstance(props, dict):
        raise _bad(f"feature {position} has no properties")
    raw_time = props.get("datetime")
    if not isinstance(raw_time, str):
        raise _bad(f"feature {position} has no datetime")
    try:
        acquired = datetime.fromisoformat(raw_time)
    except ValueError:
        raise _bad(f"feature {position} has an unparseable datetime") from None
    acquired = acquired.replace(tzinfo=UTC) if acquired.tzinfo is None else acquired
    satellite = props.get("satellite")
    if not isinstance(satellite, str) or not satellite:
        raise _bad(f"feature {position} has no satellite")
    return Detection(
        satellite=satellite,
        acquired_at=acquired.astimezone(UTC),
        longitude=float(coords[0]),
        latitude=float(coords[1]),
    )


def parse_page(body: bytes) -> list[Detection]:
    """Parse one GeoJSON FeatureCollection page into detections.

    Raises:
        DeaResponseError: On a body that is not a FeatureCollection (including an
            XML exception report) or a feature missing its geometry, datetime or
            satellite.
    """
    try:
        doc = json.loads(body)
    except ValueError:
        head = body[:60].decode("utf-8", errors="replace")
        raise _bad(f"body is not JSON, starts with {head!r}") from None
    if not isinstance(doc, dict) or doc.get("type") != "FeatureCollection":
        raise _bad("body is not a GeoJSON FeatureCollection")
    features = doc.get("features")
    if not isinstance(features, list):
        raise _bad("FeatureCollection has no features list")
    return [_parse_feature(f, i) for i, f in enumerate(features)]


def fetch_pages(
    bbox: Bbox,
    start: datetime,
    end: datetime,
    opener: Opener | None,
    *,
    page_size: int = DEFAULT_PAGE_SIZE,
    max_pages: int = MAX_PAGES,
    sleep: Callable[[float], None] = time.sleep,
) -> list[DeaPage]:
    """Fetch every page for the window, stopping at the first short page.

    A full last page costs one extra empty request.

    Raises:
        DeaResponseError: A page is not a valid FeatureCollection.
        DeaPageLimitError: The query needs more than max_pages pages.
        fire_exposure.http.FetchError: A GET failed for good (not wrapped).
    """
    cql = build_cql(bbox, start, end)
    pages: list[DeaPage] = []
    for index in range(max_pages):
        url = page_url(cql, page_size, index * page_size)
        body = http.fetch(url, opener=opener or default_opener, sleep=sleep)
        count = len(parse_page(body))
        logger.info("GET %s returned %d features", url, count)
        pages.append(DeaPage(url=url, body=body, index=index))
        if count < page_size:
            return pages
    raise DeaPageLimitError(f"more than {max_pages} pages of {page_size} features")
