# 0004 Publish per-postcode aggregates only

Status: accepted, 2026-11-20.

## Context

The project publishes a daily static map and data files for portfolio use.
Building footprints come from OpenStreetMap, and building-level exposure
rows could identify individual properties. The swan-wetland-change
public-bucket reversal (its ADRs 0016 and 0017) showed that publishing
posture should be fixed early, before the first public upload.

OSM data is under ODbL, which is share-alike, so published data derived
from it must carry the same licence.

## Decision

Public outputs are per-postcode aggregates (CSV and GeoJSON), hotspots and
buffers, and a static MapLibre page, served from S3 behind CloudFront.
Building-level rows stay internal. Published data is licensed ODbL because
OSM is share-alike. The code is MIT.

## Consequences

- Published pages carry attribution to OpenStreetMap contributors, NASA
  FIRMS (LANCE/EOSDIS), ABS (CC BY 4.0) and DEA.
- No building-level file is written to the public bucket.
- Any building-level export needs a new ADR that supersedes this one.
