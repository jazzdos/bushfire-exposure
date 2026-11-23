# Golden Wooroloo fixture: sources and licences

This directory holds a small extract of the live pipeline data around the
Wooroloo fire of February 2021. It is a derived database. The sources below
apply to the files here, and the licences they carry apply to this fixture.

## OpenStreetMap buildings

Building footprints are (c) OpenStreetMap contributors, licensed under the
Open Database Licence (ODbL) 1.0. See https://www.openstreetmap.org/copyright.
The extract comes from Geofabrik Australia. It is building_version id 1 on
luminosity, with extract_date 2026-11-21; the source_sha256 and filtered_sha256
values are recorded in manifest.json. Only these columns are carried: osm_type,
osm_id, building class, the derived mb_code_2021, and the footprint geometry.
This fixture is a derived database and stays under the ODbL.

## ABS ASGS Edition 3 (2021)

Mesh Blocks, Mesh Block counts (dwellings and persons) and Postal Areas (POA)
are (c) Australian Bureau of Statistics, licensed under CC BY 4.0. Attribute
the Australian Bureau of Statistics. The geometries in the fixture are the
loaded EPSG:9473 geometries, not the ABS originals.

## NASA FIRMS

Hotspots are NASA FIRMS standard processing (SP) detections from VIIRS S-NPP,
VIIRS NOAA-20 and MODIS. Acknowledgement: We acknowledge the use of data and/or
imagery from NASA's Fire Information for Resource Management System (FIRMS)
(https://earthdata.nasa.gov/firms), part of NASA's Earth Science Data and
Information System (ESDIS). The repository's own attribution form is
"NASA FIRMS (LANCE/EOSDIS)".

## The clip

The bounding box is west 116.20, east 116.45, south -31.90, north -31.70, in
EPSG:4326. It is the requested box and was not shrunk. The dates run from
2021-01-31 to 2021-02-06 inclusive. Hotspots are selected by longitude and
latitude inside the box. Buildings, Mesh Blocks, Postal Areas and heat cells
are selected by intersection with the box and kept whole, so geometries that
cross the edge are not cut. Only dates with at least one hotspot in the box
have a FIRMS file.

Hotspots outside the box are not carried. For Postal Area 6558 on 2021-02-01
this changes nothing at 1 km or 5 km. At 10 km, 11 hotspots just west of the
box (longitude 116.194 to 116.200) fall within range of its buildings, so a
10 km figure from the fixture is lower than the live one.

## The heat mask

The golden run uses the default profile with apply_static_mask true. The
fixture carries the ref.static_heat_source rows that intersect the clip. There
are none, so ref_static_heat_source.csv.gz holds a header only, and the golden
output matches the post-mask pipeline.

## Regenerating

Run `uv run python scripts/make_golden_fixture.py` on lux. It reads
luminosity only, through a read-only session, and the output is deterministic:
a second run produces byte-identical files. `--check` regenerates into a
temporary directory and compares sha256 of every file against this directory.
