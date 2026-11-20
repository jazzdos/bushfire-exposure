# Data sources

| dataset | URL (key removed) | licence | attribution | crs | retrieved | sha256 | redistribute_public |
| --- | --- | --- | --- | --- | --- | --- | --- |
| NASA FIRMS hotspots (area API: VIIRS S-NPP, NOAA-20, NOAA-21, MODIS; NRT and SP) | `https://firms.modaps.eosdis.nasa.gov/api/area/csv/<MAP_KEY>/<SOURCE>/<west,south,east,north>/<DAY_RANGE>/<YYYY-MM-DD>` | NASA open data (no restriction on reuse) | NASA FIRMS (LANCE/EOSDIS) | EPSG:4326 | per request; recorded per slice in core.hotspot_slice | per slice in core.hotspot_slice | yes |
| NASA FIRMS data availability (metadata) | `https://firms.modaps.eosdis.nasa.gov/api/data_availability/csv/<MAP_KEY>/ALL` | NASA open data (no restriction on reuse) | NASA FIRMS (LANCE/EOSDIS) | n/a | once per UTC day | n/a | no (metadata only) |

A row is added here before a source is first used. The FIRMS MAP_KEY must never appear in the URL column.
