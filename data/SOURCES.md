# Data sources

| dataset | URL (key removed) | licence | attribution | crs | retrieved | sha256 | redistribute_public |
| --- | --- | --- | --- | --- | --- | --- | --- |
| NASA FIRMS hotspots (area API: VIIRS S-NPP, NOAA-20, NOAA-21, MODIS; NRT and SP) | `https://firms.modaps.eosdis.nasa.gov/api/area/csv/<MAP_KEY>/<SOURCE>/<west,south,east,north>/<DAY_RANGE>/<YYYY-MM-DD>` | NASA open data (no restriction on reuse) | NASA FIRMS (LANCE/EOSDIS) | EPSG:4326 | per request; recorded per slice in core.hotspot_slice | per slice in core.hotspot_slice | yes |
| NASA FIRMS data availability (metadata) | `https://firms.modaps.eosdis.nasa.gov/api/data_availability/csv/<MAP_KEY>/ALL` | NASA open data (no restriction on reuse) | NASA FIRMS (LANCE/EOSDIS) | n/a | once per UTC day | n/a | no (metadata only) |
| abs_mb_2021 | `https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads/digital-boundary-files/MB_2021_AUST_SHP_GDA2020.zip` | CC BY 4.0 | Australian Bureau of Statistics, ASGS Edition 3, Mesh Blocks 2021 | EPSG:7844 |  |  | yes (with attribution) |
| abs_poa_2021 | `https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads/digital-boundary-files/POA_2021_AUST_GDA2020_SHP.zip` | CC BY 4.0 | Australian Bureau of Statistics, ASGS Edition 3, Postal Areas 2021 | EPSG:7844 |  |  | yes (with attribution) |
| abs_mb_counts_2021 | `https://www.abs.gov.au/census/guide-census-data/mesh-block-counts/2021/Mesh%20Block%20Counts%2C%202021.xlsx` | CC BY 4.0 | Australian Bureau of Statistics, Census of Population and Housing 2021, Mesh Block Counts | n/a |  |  | yes (with attribution) |
| abs_mb_poa_2021 | `https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads/allocation-files/POA_2021_AUST.xlsx` | CC BY 4.0 | Australian Bureau of Statistics, ASGS Edition 3, Mesh Blocks to Postal Areas allocation 2021 | n/a |  |  | yes (with attribution) |
| osm_buildings | `https://download.geofabrik.de/australia-oceania/australia/australia-latest.osm.pbf` (redirects to a dated file, australia-YYMMDD.osm.pbf) | ODbL | © OpenStreetMap contributors | EPSG:4326 |  |  | yes (per-postcode aggregates only, ODbL; building rows stay internal) |

A row is added here before a source is first used. The FIRMS MAP_KEY must never appear in the URL column.
