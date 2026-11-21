-- ref.building holds the OSM buildings, one list partition per
-- ref.building_version row. The loader (story S15) names each partition
-- ref.building_v<version_id> and attaches it when it loads that version.
--
-- Old partitions are kept, so earlier versions stay queryable. The parent has
-- no index: the loader creates each partition's GiST index on geom after its
-- bulk insert, which is faster than indexing while loading.
--
-- osm_type is n, w or r (node, way, relation). geom is the building outline
-- (a polygon, or a point for a building mapped as a node) in EPSG:9473.
-- mb_code_2021 is the mesh block the building's representative point falls
-- in, NULL when it is outside every mesh block.

CREATE TABLE ref.building (
    version_id integer NOT NULL REFERENCES ref.building_version (version_id),
    osm_type char(1) NOT NULL CHECK (osm_type IN ('n', 'w', 'r')),
    osm_id bigint NOT NULL,
    building text NOT NULL,
    geom geometry(Geometry, 9473) NOT NULL,
    mb_code_2021 text,
    PRIMARY KEY (version_id, osm_type, osm_id)
) PARTITION BY LIST (version_id);

-- The buildings of the newest version that has finished loading (row_count is
-- set in the loader's last step, so a half-loaded version is never current).
CREATE VIEW ref.building_current AS
SELECT b.version_id, b.osm_type, b.osm_id, b.building, b.geom, b.mb_code_2021
FROM ref.building b
WHERE b.version_id = (
    SELECT v.version_id
    FROM ref.building_version v
    WHERE v.row_count IS NOT NULL
    ORDER BY v.extract_date DESC, v.version_id DESC
    LIMIT 1
);
