# FIRMS hotspot fixtures

Small CSV samples for the FIRMS hotspot parser tests. Each file is one
product shape as returned by the FIRMS area API (or, for the NRT file,
converted to that shape), cut down to a single UTC date.

| File | Source name | Source | Rows | acq_date (UTC) |
| --- | --- | --- | --- | --- |
| viirs_noaa20_sp.csv | VIIRS_NOAA20_SP | `ZZ. Archive/Bushfire/data/raw/firms/chunks/VIIRS_NOAA20_SP_2019-10-01.csv` | 20 | 2019-10-01 |
| viirs_noaa20_nrt.csv | VIIRS_NOAA20_NRT | `https://firms.modaps.eosdis.nasa.gov/data/active_fire/noaa-20-viirs-c2/csv/J1_VIIRS_C2_Australia_NewZealand_24h.csv` (retrieved 2026-11-20) | 20 | 2026-11-18 |
| modis_sp.csv | MODIS_SP | `ZZ. Archive/Bushfire/data/reference/firms_waroona_2016.csv` | 9 | 2016-01-07 |

Error-body and metadata fixtures:

| File | Content | Status |
| --- | --- | --- |
| invalid_map_key.txt | `Invalid MAP_KEY.` | Observed 2026-11-20 with a dummy key |
| invalid_source.txt | `Invalid source.` | Observed 2026-11-20 with a dummy key |
| invalid_day_range.txt | `Invalid day range. Expects [1..5].` | Observed 2026-11-20 with a dummy key |
| rate_limit.txt | `Exceeded the transaction limit for this MAP_KEY. Try again later.` | UNOBSERVED |
| data_availability.csv | `data_id,min_date,max_date` plus 10 rows | SYNTHETIC |

- The three `invalid_*.txt` bodies are the texts observed on 2026-11-20
  with a dummy key.
- `rate_limit.txt` is UNOBSERVED. FIRMS's real rate-limit body has not been
  seen; the text is a guess, and the client classifies by the words `limit`
  or `exceed`.
- `data_availability.csv` is SYNTHETIC, modelled on the documented columns
  and the sensor ranges in the design, not an observed pull. It has no
  `VIIRS_NOAA21_SP` row on purpose. The `GOES_NRT`, `BA_MODIS` and
  `BA_VIIRS` rows are undocumented ids.
- Each of these files ends in a single trailing newline. The CSV one is
  NASA FIRMS data, attribution "NASA FIRMS (LANCE/EOSDIS)".

## Notes

- `viirs_noaa20_sp.csv` has the 15-column area-API header including `type`
  (values 0, 2 and 3 are all present). Rows are verbatim from the source
  chunk, in source order, filtered to the single date.
- `viirs_noaa20_nrt.csv` is derived from the public 13-column 24h CSV so
  that it matches the 14-column area-API NRT header (no `type` column).
  Instrument `VIIRS` was inserted after `satellite`, confidence words
  low/nominal/high were mapped to l/n/h, and the zero padding was stripped
  from `acq_time` (0153 becomes 153). Rows are restricted to a Western
  Australia box (112.9 <= lon <= 129.0, -35.2 <= lat <= -13.5). Satellite
  `N20` and version `2.0NRT` are as in the source.
- `modis_sp.csv` keeps only the MODIS columns (`brightness`, `bright_t31`);
  the VIIRS columns and `_product` were dropped. MODIS satellite values are
  spelled `Terra` and `Aqua` in the source, so parsers must not validate
  satellite spelling. The date has no Aqua night rows; the only night rows
  are Terra.
- The archive's synthetic `firms_waroona_sample.csv` was deliberately not
  used.
- These rows are NASA FIRMS (LANCE/EOSDIS) data. Attribution: "NASA FIRMS
  (LANCE/EOSDIS)".
- Each fixture is a single UTC date so later stories can serve it as one
  partition body.
- Live area-API bodies have no trailing newline, so the tests strip it from these fixtures to cover that case.
