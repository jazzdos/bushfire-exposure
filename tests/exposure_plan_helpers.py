"""Helpers for the exposure plan tests: a hotspot-and-building fixture and plan checks.

The fixture puts buildings on a 100 m grid and hotspots on an 800 m grid around
(X0, Y0) in EPSG:9473, loads hotspot dates through `replace_slice`, and reads the
plan of the exposure transform with the parameters `compute_exposure` passes.
"""

import hashlib
import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from typing import Any, Final

import psycopg

import exposure_helpers as eh
from fire_exposure import exposure
from fire_exposure.load.hotspots import SliceMeta, replace_slice
from fire_exposure.sources.firms_parse import Hotspot, hotspot_id

SENSOR: Final = "VIIRS_NOAA20"
MAX_PLAN_CHARS: Final = 6_000
_INDEX_SCAN_TYPES: Final = frozenset(
    {"Index Scan", "Index Only Scan", "Bitmap Index Scan"}
)
_SORT_TYPES: Final = frozenset({"Sort", "Incremental Sort"})
# A bare geometry column such as m.geom or m_2.geom, or the dissolved buffer expression.
_GEOMETRY_OUTPUT: Final = re.compile(r"[a-z_0-9]+\.geom|\(st_unaryunion\(.*", re.S)
_PASSING_CTE: Final = re.compile(r"passing AS NOT MATERIALIZED \(.*?\n\),\n", re.S)


def meta(tag: str) -> SliceMeta:
    return SliceMeta(
        product="NRT",
        source="VIIRS_NOAA20_NRT",
        version="2.0NRT",
        sha256=hashlib.sha256(tag.encode()).hexdigest(),
    )


def make_rows(
    conn: psycopg.Connection[Any], day: date, count: int, seed_m: float
) -> list[Hotspot]:
    """Build `count` hotspots on `day`, on an 800 m grid over the buildings."""
    positions = conn.execute(
        "SELECT ST_X(g), ST_Y(g) FROM (SELECT ST_Transform(ST_SetSRID("
        "ST_MakePoint(%s + (i %% 50) * 800.0 + %s, %s + (i / 50) * 800.0), 9473), "
        "4326) g FROM generate_series(0, %s - 1) i) t",
        (eh.X0, seed_m, eh.Y0, count),
    ).fetchall()
    acquired_at = datetime(day.year, day.month, day.day, 5, 30, tzinfo=UTC)
    return [
        Hotspot(
            lon=lon,
            lat=lat,
            acquired_at=acquired_at,
            instrument="VIIRS",
            satellite="N",
            confidence_pct=50.0,
            confidence_raw="n",
            frp=10.0,
            scan=0.4,
            track=0.4,
            daynight="D",
            version="2.0NRT",
            type=None,
            bright_ti4=330.0,
            bright_ti5=300.0,
            brightness=None,
            bright_t31=None,
            hotspot_id=hotspot_id(
                lon=lon,
                lat=lat,
                acquired_at=acquired_at,
                instrument="VIIRS",
                satellite="N",
            ),
        )
        for lon, lat in positions
    ]


def load_day(
    conn: psycopg.Connection[Any], day: date, count: int, seed_m: float
) -> None:
    rows = make_rows(conn, day, count, seed_m)
    replace_slice(conn, SENSOR, day, meta(f"{day}:{count}:{seed_m}"), rows)


def add_grid_buildings(conn: psycopg.Connection[Any], count: int) -> int:
    """Load `count` point buildings on a 100 m grid as a new version; return its id."""
    version = eh.add_building_version(conn, date(2026, 11, 1))
    conn.execute(
        "INSERT INTO ref.building (version_id, osm_type, osm_id, building, geom, "
        "mb_code_2021) SELECT %s, 'n', i, 'yes', ST_SetSRID(ST_MakePoint("
        "%s + (i %% 400) * 100.0, %s + (i / 400) * 100.0), 9473), %s "
        "FROM generate_series(1, %s) i",
        (version, eh.X0, eh.Y0, eh.MB_6001, count),
    )
    eh.mark_loaded(conn, version)
    return version


def analyze_inputs(conn: psycopg.Connection[Any]) -> None:
    for table in (
        "core.hotspot",
        "ref.building",
        "ref.mesh_block",
        "ref.static_heat_source",
    ):
        conn.execute(f"ANALYZE {table}")  # type: ignore[arg-type]  # fixed table names


def transform_params(day: date, version: int) -> dict[str, Any]:
    """The parameters compute_exposure passes for the default profile."""
    config = exposure.load_config()
    profile = config.profiles[exposure.DEFAULT_PROFILE]
    return {
        "utc_date": day,
        "building_version_id": version,
        "radii": list(config.radii_m),
        "viirs_confidence": list(profile.viirs_confidence),
        "modis_min_confidence_pct": profile.modis_min_confidence_pct,
        "sp_excluded_types": list(profile.sp_excluded_types),
        "apply_static_mask": profile.apply_static_mask,
    }


def _explain(
    conn: psycopg.Connection[Any],
    query: str,
    params: Mapping[str, Any],
    *,
    verbose: bool = False,
) -> dict[str, Any]:
    options = "EXPLAIN (VERBOSE, FORMAT JSON) " if verbose else "EXPLAIN (FORMAT JSON) "
    row = conn.execute(
        options + query,  # type: ignore[arg-type]  # file text
        params,
    ).fetchone()
    assert row is not None
    plan: dict[str, Any] = row[0][0]["Plan"]
    return plan


def explain_exposure(
    conn: psycopg.Connection[Any], day: date, version: int, *, verbose: bool = False
) -> dict[str, Any]:
    """The root plan node of the exposure transform for `day`."""
    return _explain(
        conn,
        exposure.TRANSFORM_PATH.read_text(),
        transform_params(day, version),
        verbose=verbose,
    )


def estimated_passing_rows(
    conn: psycopg.Connection[Any], day: date, version: int
) -> float:
    """The planner's row estimate for the transform's own passing CTE."""
    found = _PASSING_CTE.search(exposure.TRANSFORM_PATH.read_text())
    assert found is not None
    query = "WITH " + found.group(0).rstrip(",\n") + "\nSELECT hotspot_id FROM passing"
    rows: float = _explain(conn, query, transform_params(day, version))["Plan Rows"]
    return rows


def estimated_date_rows(conn: psycopg.Connection[Any], day: date) -> float:
    """The planner's row estimate for the date's core.hotspot rows."""
    plan = _explain(
        conn,
        "SELECT hotspot_id FROM core.hotspot WHERE utc_date = %(utc_date)s::date",
        {"utc_date": day},
    )
    rows: float = plan["Plan Rows"]
    return rows


def building_gist_indexes(conn: psycopg.Connection[Any], version: int) -> set[str]:
    rows = conn.execute(
        "SELECT indexname FROM pg_indexes WHERE schemaname = 'ref' "
        "AND tablename = %s AND indexdef ILIKE %s",
        (f"building_v{version}", "%USING gist%"),
    ).fetchall()
    return {row[0] for row in rows}


def plan_nodes(node: Mapping[str, Any]) -> Iterator[Mapping[str, Any]]:
    yield node
    for child in node.get("Plans", []):
        yield from plan_nodes(child)


def sorts_keyed_on(plan: Mapping[str, Any], column: str) -> list[Mapping[str, Any]]:
    """Every Sort or Incremental Sort node whose Sort Key mentions `column`."""
    return [
        node
        for node in plan_nodes(plan)
        if node.get("Node Type") in _SORT_TYPES
        and any(column in str(key) for key in node.get("Sort Key", []))
    ]


def geometry_outputs(node: Mapping[str, Any]) -> list[str]:
    """The geometry columns and dissolved buffers a node outputs.

    Needs the plan from EXPLAIN VERBOSE, which lists each node's Output.
    """
    return [
        str(o) for o in node.get("Output", []) if _GEOMETRY_OUTPUT.fullmatch(str(o))
    ]


def probes_index(plan: Mapping[str, Any], index_names: set[str]) -> bool:
    return any(
        node.get("Node Type") in _INDEX_SCAN_TYPES
        and node.get("Index Name") in index_names
        for node in plan_nodes(plan)
    )


def unindexed_dwithin_joins(plan: Mapping[str, Any]) -> list[str]:
    """The Join Filter of each Nested Loop that evaluates st_dwithin per row pair."""
    return [
        str(node["Join Filter"])
        for node in plan_nodes(plan)
        if node.get("Node Type") == "Nested Loop"
        and "st_dwithin" in str(node.get("Join Filter", "")).lower()
    ]


def seq_scanned_relations(plan: Mapping[str, Any]) -> set[str]:
    return {
        str(node["Relation Name"])
        for node in plan_nodes(plan)
        if node.get("Node Type") == "Seq Scan"
    }


def cte_plan(plan: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    """The plan node of the materialized CTE `name`."""
    found = [
        node for node in plan_nodes(plan) if node.get("Subplan Name") == f"CTE {name}"
    ]
    assert len(found) == 1, plan_text(plan)
    return found[0]


def scanned_relations(plan: Mapping[str, Any]) -> set[str]:
    """Every relation any node of `plan` reads."""
    return {
        str(node["Relation Name"])
        for node in plan_nodes(plan)
        if "Relation Name" in node
    }


def plan_text(plan: Mapping[str, Any]) -> str:
    text = json.dumps(plan, indent=1)
    if len(text) > MAX_PLAN_CHARS:
        text = text[:MAX_PLAN_CHARS] + "\n... (truncated)"
    return text
