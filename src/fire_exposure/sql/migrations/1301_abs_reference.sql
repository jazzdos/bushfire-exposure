-- ABS reference tables: one ASGS edition of mesh blocks, postal areas and the
-- dwelling and person counts joined to them.
--
-- Each table holds one edition at a time; the loader replaces all four whole
-- rather than updating rows in place. ref.abs_edition records which edition is
-- loaded and the checksums of the four source files it came from.

CREATE TABLE ref.abs_edition (
    edition text PRIMARY KEY CHECK (edition <> ''),
    state_code text NOT NULL CHECK (state_code <> ''),
    mb_sha256 text NOT NULL CHECK (mb_sha256 ~ '^[0-9a-f]{64}$'),
    poa_sha256 text NOT NULL CHECK (poa_sha256 ~ '^[0-9a-f]{64}$'),
    counts_sha256 text NOT NULL CHECK (counts_sha256 ~ '^[0-9a-f]{64}$'),
    allocation_sha256 text NOT NULL CHECK (allocation_sha256 ~ '^[0-9a-f]{64}$'),
    loaded_at timestamptz NOT NULL DEFAULT now()
);

-- One row per mesh block with its dwelling and person counts and the postal
-- area it is allocated to. A mesh block with no shape in the boundary file
-- keeps a NULL geom. poa_code_2021 may be a non-spatial code such as 9797 that
-- has no row in ref.postal_area, so there is no foreign key.
CREATE TABLE ref.mesh_block (
    mb_code_2021 text PRIMARY KEY CHECK (mb_code_2021 ~ '^[0-9A-Za-z]{11}$'),
    mb_category text NOT NULL,
    state_code text NOT NULL,
    dwellings integer NOT NULL CHECK (dwellings >= 0),
    persons integer NOT NULL CHECK (persons >= 0),
    poa_code_2021 text NOT NULL,
    geom geometry(MultiPolygon, 9473)
);

CREATE INDEX mesh_block_geom_idx ON ref.mesh_block USING gist (geom);
CREATE INDEX mesh_block_poa_code_2021_idx ON ref.mesh_block (poa_code_2021);

-- One row per postal area (POA) that has a boundary.
CREATE TABLE ref.postal_area (
    poa_code_2021 text PRIMARY KEY,
    geom geometry(MultiPolygon, 9473) NOT NULL
);

CREATE INDEX postal_area_geom_idx ON ref.postal_area USING gist (geom);

-- One row per boundary the loader had to repair, with the reason.
CREATE TABLE ref.geometry_repair (
    layer text NOT NULL CHECK (layer IN ('mesh_block', 'postal_area')),
    key text NOT NULL,
    reason text NOT NULL,
    repaired_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (layer, key)
);
