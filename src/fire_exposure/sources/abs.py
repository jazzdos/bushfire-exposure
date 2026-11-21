"""Fetch the ABS 2021 boundary and count files.

The boundary and allocation files are pinned to ASGS Edition 3 (July 2021 to
June 2026) and the mesh block counts to the /2021/ counts path, so a later
release never replaces a file silently. Each download is landed under the raw
store and logged in `meta.fetch_log` straight after it lands.
"""

import datetime
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

import psycopg

from fire_exposure.config import Paths
from fire_exposure.http import fetch
from fire_exposure.landing import LandedFile, record_fetch, store_raw

_BASE: Final = (
    "https://www.abs.gov.au/statistics/standards/"
    "australian-statistical-geography-standard-asgs/"
    "edition-3-july-2021-june-2026/access-and-downloads"
)
_COUNTS_URL: Final = (
    "https://www.abs.gov.au/census/guide-census-data/mesh-block-counts/2021/"
    "Mesh%20Block%20Counts%2C%202021.xlsx"
)


@dataclass(frozen=True, slots=True)
class AbsDataset:
    """One ABS download: dataset directory name, source URL and landed file name."""

    dataset: str
    url: str
    filename: str


def _dataset(dataset: str, url: str) -> AbsDataset:
    filename = urllib.parse.unquote(url.rsplit("/", 1)[-1])
    return AbsDataset(dataset=dataset, url=url, filename=filename)


DATASETS: Final[tuple[AbsDataset, ...]] = (
    _dataset(
        "abs_mb_2021", f"{_BASE}/digital-boundary-files/MB_2021_AUST_SHP_GDA2020.zip"
    ),
    _dataset(
        "abs_poa_2021", f"{_BASE}/digital-boundary-files/POA_2021_AUST_GDA2020_SHP.zip"
    ),
    _dataset("abs_mb_counts_2021", _COUNTS_URL),
    _dataset("abs_mb_poa_2021", f"{_BASE}/allocation-files/POA_2021_AUST.xlsx"),
)


def fetch_abs(
    conn: psycopg.Connection[Any],
    *,
    as_of: datetime.datetime,
    paths: Paths,
    get_opener: Callable[..., Any] | None,
    run_id: str | None = None,
) -> list[LandedFile]:
    """Download, land and log every ABS dataset, one file at a time.

    Args:
        conn: Connection holding `meta.fetch_log`.
        as_of: Timezone-aware fetch time shared by every landed file.
        paths: Roots to land under.
        get_opener: Opener for the GET helper, None for real urllib.
        run_id: Optional run identifier recorded in the fetch log.

    Raises:
        FetchError: A download failed.
        LandingConflictError: A landed file already holds different bytes.
    """
    landed_files: list[LandedFile] = []
    for d in DATASETS:
        body = fetch(d.url, opener=get_opener)
        landed = store_raw(d.dataset, as_of, d.filename, body, paths=paths)
        record_fetch(conn, url=d.url, landed=landed, run_id=run_id)
        landed_files.append(landed)
    return landed_files
