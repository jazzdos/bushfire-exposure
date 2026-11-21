"""Buildings exposed to active fire per Postal Area and radius for one UTC date.

Radii and filter profiles come from profiles.toml, read by `load_config`.

`compute_exposure` follows these rules:

1. It runs in one transaction under the date's advisory lock, shared with the
   hotspot loader, so a load and a compute for the same date never interleave.
2. The date's rows for (profile, building version) are replaced; other
   profiles and versions are untouched.
3. Exposed buildings with no Postal Area are counted per radius in
   meta.run.counts under `unassigned_buildings_exposed`, not in the mart.
4. A row exists for a Postal Area with exposed buildings or exposed dwellings.
   abs_dwellings_exposed weights each mesh block's dwellings by the share of
   its area inside the union of the day's hotspot buffers, assuming dwellings
   are spread evenly within a mesh block. osm_buildings_per_dwelling is
   buildings_exposed over that figure, NULL when it is 0.
5. Rows carry no timestamps, so a rerun on the same inputs is byte-identical.
6. The result is appended to mart.exposure_history in the same transaction,
   only when its content hash differs from the latest version for the key.
   version_no starts at 1. An empty result is a version with zero rows, so a
   recompute that finds nothing is recorded.
"""

import logging
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final

import psycopg
from psycopg.pq import TransactionStatus

from fire_exposure import runlog
from fire_exposure.load.hotspots import date_lock_key

logger = logging.getLogger(__name__)

PROFILES_PATH: Final = Path(__file__).with_name("profiles.toml")
DEFAULT_PROFILE: Final = "default"
TRANSFORM_PATH: Final = (
    Path(__file__).parent / "sql" / "transforms" / "exposure_daily.sql"
)

_PROFILE_KEYS: Final = frozenset(
    {
        "viirs_confidence",
        "modis_min_confidence_pct",
        "sp_excluded_types",
        "apply_static_mask",
    }
)
_VIIRS_CLASSES: Final = frozenset({"l", "n", "h"})
_SP_TYPES: Final = range(4)


class ExposureConfigError(ValueError):
    """profiles.toml is malformed."""


@dataclass(frozen=True, slots=True)
class FilterProfile:
    """One named set of hotspot filters."""

    name: str
    viirs_confidence: tuple[str, ...]
    modis_min_confidence_pct: float
    sp_excluded_types: tuple[int, ...]
    apply_static_mask: bool


@dataclass(frozen=True, slots=True)
class ExposureConfig:
    """Radii in metres, ascending, and the filter profiles by name."""

    radii_m: tuple[int, ...]
    profiles: Mapping[str, FilterProfile]


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _parse_radii(raw: object) -> tuple[int, ...]:
    if not isinstance(raw, list) or not raw:
        raise ExposureConfigError("radii_m must be a non-empty list of integers")
    if not all(_is_int(r) and r > 0 for r in raw):
        raise ExposureConfigError("radii_m must hold integers greater than 0")
    if any(a >= b for a, b in zip(raw, raw[1:], strict=False)):
        raise ExposureConfigError("radii_m must be strictly ascending")
    return tuple(raw)


def _parse_profile(name: str, raw: object) -> FilterProfile:
    def fail(key: str, why: str) -> ExposureConfigError:
        return ExposureConfigError(f"profile {name!r}: {key} {why}")

    if not isinstance(raw, dict):
        raise ExposureConfigError(f"profile {name!r} must be a table")
    missing = sorted(_PROFILE_KEYS - raw.keys())
    unknown = sorted(raw.keys() - _PROFILE_KEYS)
    if missing:
        raise ExposureConfigError(f"profile {name!r}: missing keys {missing}")
    if unknown:
        raise ExposureConfigError(f"profile {name!r}: unknown keys {unknown}")

    viirs = raw["viirs_confidence"]
    if (
        not isinstance(viirs, list)
        or not viirs
        or not all(isinstance(v, str) for v in viirs)
    ):
        raise fail("viirs_confidence", "must be a non-empty list of strings")
    viirs = [v.lower() for v in viirs]
    if len(set(viirs)) != len(viirs) or not set(viirs) <= _VIIRS_CLASSES:
        raise fail("viirs_confidence", "must be distinct values from l, n, h")

    modis = raw["modis_min_confidence_pct"]
    if not (isinstance(modis, int | float) and not isinstance(modis, bool)):
        raise fail("modis_min_confidence_pct", "must be a number")
    if not 0 <= modis <= 100:
        raise fail("modis_min_confidence_pct", "must be between 0 and 100")

    types = raw["sp_excluded_types"]
    if not isinstance(types, list) or not all(_is_int(t) for t in types):
        raise fail("sp_excluded_types", "must be a list of integers")
    if len(set(types)) != len(types) or any(t not in _SP_TYPES for t in types):
        raise fail("sp_excluded_types", "must be distinct integers from 0 to 3")

    mask = raw["apply_static_mask"]
    if not isinstance(mask, bool):
        raise fail("apply_static_mask", "must be true or false")

    return FilterProfile(
        name=name,
        viirs_confidence=tuple(viirs),
        modis_min_confidence_pct=float(modis),
        sp_excluded_types=tuple(types),
        apply_static_mask=mask,
    )


def load_config(path: Path = PROFILES_PATH) -> ExposureConfig:
    """Read and validate the radii and filter profiles at `path`."""
    with path.open("rb") as handle:
        data: dict[str, Any] = tomllib.load(handle)
    radii = _parse_radii(data.get("radii_m"))
    raw_profiles = data.get("profiles")
    if not isinstance(raw_profiles, dict) or not raw_profiles:
        raise ExposureConfigError("profiles must be a non-empty table")
    if DEFAULT_PROFILE not in raw_profiles:
        raise ExposureConfigError(f"profiles must include {DEFAULT_PROFILE!r}")
    profiles = {name: _parse_profile(name, raw) for name, raw in raw_profiles.items()}
    return ExposureConfig(radii_m=radii, profiles=MappingProxyType(profiles))


class ExposureError(Exception):
    """Inputs to the exposure compute are missing or invalid."""


@dataclass(frozen=True, slots=True)
class ExposureResult:
    """What `compute_exposure` wrote and the buildings it could not assign."""

    utc_date: date
    filter_profile: str
    building_version_id: int
    rows_written: int
    unassigned_buildings_exposed: dict[str, int]
    history_version_no: int | None = None


_HISTORY_HASH_SQL: Final = (
    "SELECT encode(sha256(convert_to(coalesce(string_agg("
    "(poa_code_2021, radius_m, buildings_exposed, hotspots, "
    "abs_dwellings_exposed, osm_buildings_per_dwelling)::text, '|' "
    "ORDER BY poa_code_2021, radius_m), ''), 'UTF8')), 'hex'), count(*) "
    "FROM mart.exposure_daily WHERE utc_date = %s AND filter_profile = %s "
    "AND building_version_id = %s"
)


def append_history(
    conn: psycopg.Connection[Any],
    run_id: str,
    utc_date: date,
    profile: str,
    version: int,
) -> int | None:
    """Append the key's current mart rows to the history when they changed.

    Returns the new version_no, or None when the latest version has the same
    content hash. Call it inside the transaction that replaced the mart rows.
    """
    key = (utc_date, profile, version)
    hashed = conn.execute(_HISTORY_HASH_SQL, key).fetchone()
    assert hashed is not None
    digest, row_count = hashed
    latest = conn.execute(
        "SELECT version_no, content_sha256 FROM mart.exposure_history_version "
        "WHERE utc_date = %s AND filter_profile = %s AND building_version_id = %s "
        "ORDER BY version_no DESC LIMIT 1",
        key,
    ).fetchone()
    if latest is not None and latest[1] == digest:
        return None
    version_no = 1 if latest is None else int(latest[0]) + 1
    conn.execute(
        "INSERT INTO mart.exposure_history_version (utc_date, filter_profile, "
        "building_version_id, version_no, run_id, computed_at, content_sha256, "
        "row_count) VALUES (%s, %s, %s, %s, %s::uuid, now(), %s, %s)",
        (*key, version_no, run_id, digest, row_count),
    )
    conn.execute(
        "INSERT INTO mart.exposure_history (utc_date, poa_code_2021, radius_m, "
        "building_version_id, filter_profile, buildings_exposed, hotspots, "
        "abs_dwellings_exposed, osm_buildings_per_dwelling, run_id, computed_at, "
        "version_no, content_sha256) "
        "SELECT utc_date, poa_code_2021, radius_m, building_version_id, "
        "filter_profile, buildings_exposed, hotspots, abs_dwellings_exposed, "
        "osm_buildings_per_dwelling, %s::uuid, now(), %s, %s "
        "FROM mart.exposure_daily WHERE utc_date = %s AND filter_profile = %s "
        "AND building_version_id = %s",
        (run_id, version_no, digest, *key),
    )
    return version_no


def current_building_version(conn: psycopg.Connection[Any]) -> int | None:
    """Return the newest loaded building version id, or None when none is loaded."""
    row = conn.execute(
        "SELECT version_id FROM ref.building_version WHERE row_count IS NOT NULL "
        "ORDER BY extract_date DESC, version_id DESC LIMIT 1"
    ).fetchone()
    return None if row is None else int(row[0])


def compute_exposure(
    conn: psycopg.Connection[Any],
    run: runlog.Run,
    utc_date: date,
    *,
    profile: str = DEFAULT_PROFILE,
    building_version_id: int | None = None,
    config: ExposureConfig | None = None,
) -> ExposureResult:
    """Replace the date's exposure rows for a profile and building version.

    `conn` must be an autocommit connection, as returned by `connect()`. The
    version defaults to the newest loaded one. `run.counts` changes only after
    the transaction commits.
    """
    if isinstance(utc_date, datetime) or not isinstance(utc_date, date):
        raise TypeError("utc_date must be a date, not a datetime")
    if not conn.autocommit:
        raise RuntimeError(
            "compute_exposure() needs an autocommit connection (use connect()); "
            "otherwise the compute would not commit as one transaction"
        )
    if conn.info.transaction_status != TransactionStatus.IDLE:
        raise RuntimeError(
            "compute_exposure() needs a connection that is not in a transaction"
        )
    cfg = config or load_config()
    if profile not in cfg.profiles:
        raise ExposureError(
            f"unknown filter profile {profile!r}; known: {sorted(cfg.profiles)}"
        )
    prof = cfg.profiles[profile]
    transform = TRANSFORM_PATH.read_text()

    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s, %s)", date_lock_key(utc_date))
        version = building_version_id
        if version is None:
            version = current_building_version(conn)
            if version is None:
                raise ExposureError(
                    "no loaded building version; run `ref load-osm` first"
                )
        else:
            loaded = conn.execute(
                "SELECT row_count IS NOT NULL FROM ref.building_version "
                "WHERE version_id = %s",
                (version,),
            ).fetchone()
            if loaded is None or not loaded[0]:
                raise ExposureError(f"building version {version} is not loaded")
        rows = conn.execute(
            transform,
            {
                "utc_date": utc_date,
                "building_version_id": version,
                "radii": list(cfg.radii_m),
                "viirs_confidence": list(prof.viirs_confidence),
                "modis_min_confidence_pct": prof.modis_min_confidence_pct,
                "sp_excluded_types": list(prof.sp_excluded_types),
                "apply_static_mask": prof.apply_static_mask,
            },
        ).fetchall()
        key = (utc_date, profile, version)
        conn.execute(
            "DELETE FROM mart.exposure_daily WHERE utc_date = %s "
            "AND filter_profile = %s AND building_version_id = %s",
            key,
        )
        conn.execute(
            "INSERT INTO mart.exposure_computed (utc_date, filter_profile, "
            "building_version_id) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            key,
        )
        assigned = [row for row in rows if row[0] is not None]
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO mart.exposure_daily (utc_date, poa_code_2021, "
                "radius_m, building_version_id, filter_profile, "
                "buildings_exposed, hotspots, abs_dwellings_exposed, "
                "osm_buildings_per_dwelling) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [
                    (utc_date, poa, radius, version, profile, n, h, dw, ratio)
                    for poa, radius, n, h, dw, ratio in assigned
                ],
            )
        unassigned = {str(r): 0 for r in cfg.radii_m}
        for poa, radius, n, *_ in rows:
            if poa is None:
                unassigned[str(radius)] = n
        runlog.merge_counts(
            conn, run.run_id, {"unassigned_buildings_exposed": unassigned}
        )
        history_version_no = append_history(
            conn, run.run_id, utc_date, profile, version
        )

    run.counts["unassigned_buildings_exposed"] = unassigned
    logger.info(
        "exposure %s profile=%s version=%d rows=%d history=%s unassigned=%s",
        utc_date,
        profile,
        version,
        len(assigned),
        history_version_no,
        unassigned,
    )
    return ExposureResult(
        utc_date=utc_date,
        filter_profile=profile,
        building_version_id=version,
        rows_written=len(assigned),
        unassigned_buildings_exposed=unassigned,
        history_version_no=history_version_no,
    )
