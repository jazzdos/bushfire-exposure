"""Cross-checks of the exposure computation against independent oracles.

AC9: a shapely STRtree oracle on random data must give the same mart rows and
unassigned counts as compute_exposure.
AC10: ST_DWithin in EPSG:9473 must agree with geography on the spheroid
outside a tolerance band around the radius.
"""

import math
import random
from collections import defaultdict
from typing import Final, NamedTuple

import pyproj
import pytest
import shapely
import shapely.affinity

import exposure_helpers as eh
from fire_exposure.exposure import compute_exposure

HALF_BOX_M: Final = 50_000.0
TIE_TOLERANCE_M: Final = 1e-6
PLANAR_TOLERANCE: Final = 0.015

# Mesh block code to Postal Area code.
POSTAL_AREA_BY_MESH_BLOCK: Final = {
    "50000000011": "6011",
    "50000000012": "6011",
    "50000000013": "6012",
    "50000000014": "6013",
    "50000000015": "6013",
    "50000000016": "6014",
}


class PostalAreaCounts(NamedTuple):
    buildings: int
    hotspots: int


class OracleResult(NamedTuple):
    by_postal_area: dict[str, PostalAreaCounts]
    unassigned_buildings: int


# Adapted from accu-tracker/src/accu_tracker/offsets.py at e4ab580
def strtree_oracle(
    building_geometries: list[shapely.Geometry],
    hotspot_points: list[shapely.Point],
    building_postal_areas: list[str | None],
    radius_m: int,
) -> OracleResult:
    """Count exposed buildings and hit hotspots per Postal Area with an STRtree."""
    tree = shapely.STRtree(hotspot_points)
    building_positions, hotspot_positions = tree.query(
        building_geometries, predicate="dwithin", distance=radius_m
    )
    exposed_buildings: dict[str | None, set[int]] = defaultdict(set)
    hit_hotspots: dict[str | None, set[int]] = defaultdict(set)
    for building, hotspot in zip(
        building_positions.tolist(), hotspot_positions.tolist(), strict=True
    ):
        exposed_buildings[building_postal_areas[building]].add(building)
        hit_hotspots[building_postal_areas[building]].add(hotspot)
    by_postal_area = {
        postal_area: PostalAreaCounts(len(buildings), len(hit_hotspots[postal_area]))
        for postal_area, buildings in exposed_buildings.items()
        if postal_area is not None
    }
    return OracleResult(by_postal_area, len(exposed_buildings.get(None, set())))


@pytest.mark.db
def test_counts_match_strtree_oracle(db_dsn: str) -> None:
    conn = eh.migrated(db_dsn)
    rng = random.Random(16)

    def random_point_in_box() -> tuple[float, float]:
        return (
            rng.uniform(eh.X0 - HALF_BOX_M, eh.X0 + HALF_BOX_M),
            rng.uniform(eh.Y0 - HALF_BOX_M, eh.Y0 + HALF_BOX_M),
        )

    hotspot_coordinates = [random_point_in_box() for _ in range(30)]
    hotspot_points = [shapely.Point(x, y) for x, y in hotspot_coordinates]

    building_geometries: list[shapely.Geometry] = []
    building_mesh_blocks: list[str | None] = []
    mesh_block_codes = list(POSTAL_AREA_BY_MESH_BLOCK)
    for index in range(300):
        geometry: shapely.Geometry
        if index == 0:
            # Forced: an unassigned building 200 m east of hotspot 0, so the
            # unassigned count is non-zero at every radius.
            hotspot_x, hotspot_y = hotspot_coordinates[0]
            geometry = shapely.Point(hotspot_x + 200, hotspot_y)
            mesh_block = None
        else:
            if index % 2 == 0:
                hotspot_x, hotspot_y = rng.choice(hotspot_coordinates)
                offset_m = rng.uniform(0, 12000)
                bearing = rng.uniform(0, 2 * math.pi)
                centre_x = hotspot_x + offset_m * math.cos(bearing)
                centre_y = hotspot_y + offset_m * math.sin(bearing)
            else:
                centre_x, centre_y = random_point_in_box()
            if index % 3 == 0:
                geometry = shapely.Point(centre_x, centre_y)
            else:
                width, height = rng.uniform(5, 60), rng.uniform(5, 60)
                footprint = shapely.box(
                    centre_x - width / 2,
                    centre_y - height / 2,
                    centre_x + width / 2,
                    centre_y + height / 2,
                )
                geometry = shapely.affinity.rotate(
                    footprint, rng.uniform(0, 360), origin="center"
                )
            mesh_block = None if rng.random() < 0.08 else rng.choice(mesh_block_codes)
        building_geometries.append(geometry)
        building_mesh_blocks.append(mesh_block)
    building_postal_areas = [
        None if mesh_block is None else POSTAL_AREA_BY_MESH_BLOCK[mesh_block]
        for mesh_block in building_mesh_blocks
    ]

    # A floating tie between a distance and a radius would make the comparison flaky.
    for geometry in building_geometries:
        for hotspot_point in hotspot_points:
            distance = shapely.distance(geometry, hotspot_point)
            for radius_m in eh.RADII:
                assert abs(distance - radius_m) > TIE_TOLERANCE_M

    for mesh_block, postal_area in POSTAL_AREA_BY_MESH_BLOCK.items():
        eh.add_mesh_block(conn, mesh_block, postal_area)
    version_id = eh.add_building_version(conn, eh.DAY)
    for index, (geometry, mesh_block) in enumerate(
        zip(building_geometries, building_mesh_blocks, strict=True)
    ):
        osm_type = "n" if isinstance(geometry, shapely.Point) else "w"
        eh.add_building(
            conn,
            version_id,
            index + 1,
            shapely.to_wkb(geometry),
            mesh_block,
            osm_type=osm_type,
        )
    eh.mark_loaded(conn, version_id)
    for index, (x, y) in enumerate(hotspot_coordinates):
        eh.add_hotspot(conn, f"oracle-h{index}", x, y)

    expected_rows: list[tuple[str, int, int, int]] = []
    expected_unassigned: dict[str, int] = {}
    for radius_m in eh.RADII:
        oracle = strtree_oracle(
            building_geometries, hotspot_points, building_postal_areas, radius_m
        )
        expected_rows.extend(
            (postal_area, radius_m, counts.buildings, counts.hotspots)
            for postal_area, counts in oracle.by_postal_area.items()
        )
        expected_unassigned[str(radius_m)] = oracle.unassigned_buildings
    expected_rows.sort()

    run = eh.start_run(conn)
    result = compute_exposure(conn, run, eh.DAY)

    assert eh.mart_rows(conn) == expected_rows
    assert result.unassigned_buildings_exposed == expected_unassigned
    stored = eh.stored_counts(conn, run.run_id)
    assert stored["unassigned_buildings_exposed"] == expected_unassigned

    # Guard against a vacuous comparison.
    for radius_m in eh.RADII:
        assert any(row[1] == radius_m for row in expected_rows)
    assert any(row[3] >= 2 for row in expected_rows)
    assert expected_unassigned["1000"] >= 1


@pytest.mark.db
def test_epsg_9473_dwithin_agrees_with_geography(db_dsn: str) -> None:
    conn = eh.migrated(db_dsn)
    rng = random.Random(9473)
    geod = pyproj.Geod(ellps="WGS84")

    start_longitudes: list[float] = []
    start_latitudes: list[float] = []
    end_longitudes: list[float] = []
    end_latitudes: list[float] = []
    radii_m: list[int] = []
    for index in range(1000):
        radius_m = eh.RADII[index % 3]
        longitude = rng.uniform(113.5, 128.5)
        latitude = rng.uniform(-34.5, -14.0)
        azimuth = rng.uniform(0, 360)
        distance_m = radius_m * rng.uniform(0.8, 1.2)
        end_longitude, end_latitude, _ = geod.fwd(
            longitude, latitude, azimuth, distance_m
        )
        start_longitudes.append(longitude)
        start_latitudes.append(latitude)
        end_longitudes.append(end_longitude)
        end_latitudes.append(end_latitude)
        radii_m.append(radius_m)

    rows = conn.execute(
        "SELECT ST_Distance(p.a::geography, p.b::geography), "
        "ST_DWithin(p.a::geography, p.b::geography, t.radius), "
        "ST_DWithin(ST_Transform(p.a, 9473), ST_Transform(p.b, 9473), t.radius), "
        "ST_Distance(ST_Transform(p.a, 9473), ST_Transform(p.b, 9473)) "
        "FROM unnest(%s::float8[], %s::float8[], %s::float8[], %s::float8[], "
        "%s::integer[]) WITH ORDINALITY AS t(lon1, lat1, lon2, lat2, radius, ord), "
        "LATERAL (SELECT ST_SetSRID(ST_MakePoint(t.lon1, t.lat1), 4326) AS a, "
        "ST_SetSRID(ST_MakePoint(t.lon2, t.lat2), 4326) AS b) p "
        "ORDER BY t.ord",
        (start_longitudes, start_latitudes, end_longitudes, end_latitudes, radii_m),
    ).fetchall()
    assert len(rows) == len(radii_m)

    outside_band = within_count = beyond_count = 0
    for (geodesic_m, geography_within, planar_within, planar_m), radius_m in zip(
        rows, radii_m, strict=True
    ):
        # Design section 6 tolerance; pyproj gave a 1.40% worst case at 13.5 S.
        assert abs(planar_m / geodesic_m - 1) < PLANAR_TOLERANCE
        if abs(geodesic_m - radius_m) > PLANAR_TOLERANCE * radius_m:
            outside_band += 1
            assert geography_within == planar_within
            if geography_within:
                within_count += 1
            else:
                beyond_count += 1
    assert outside_band >= 850
    assert within_count >= 300
    assert beyond_count >= 300
