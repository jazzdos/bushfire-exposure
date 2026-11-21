# Story refs: v1 board

The planning refs used in story text, mapped to the story ids filed on 2026-11-20 from the approved design (`docs/plans/2026-11-20-bushfire-exposure-design.md`). Human steps H1 to H7 are listed in the E0 epic.

| Ref | Story id | Title |
| --- | --- | --- |
| E0 | st-6c8f | Foundation (M0) |
| S01 | st-c012 | Add a local PostGIS test database with db-up |
| S02 | st-a950 | Add the root triad, LICENSE, ADRs and docs tree |
| S03 | st-18e2 | Add GitHub Actions CI with a PostGIS service container |
| S04 | st-3b45 | Add the migration runner and base schemas |
| S05 | st-3b60 | Prepare the standards patch registering the fire-exposure codename |
| E1 | st-dde4 | FIRMS hotspots (M1) |
| S06 | st-5d9c | Parse FIRMS area CSV into typed hotspot rows |
| S07 | st-c264 | Add HTTP fetch with retry and key redaction |
| S08 | st-c36a | Add raw landing, the fetch log and the source register |
| S09 | st-7f84 | Fetch FIRMS area CSV with NRT or SP routing |
| S10 | st-c3de | Replace hotspot slices in one transaction |
| S11 | st-f743 | Add fetch and load CLI commands with run records |
| S38 | st-e4bd | Keep FIRMS brightness temperatures on hotspot rows |
| E2 | st-e0b3 | Reference layers (M2) |
| S12 | st-d487 | Fetch ABS 2021 boundary and count files with a size estimate |
| S13a | st-c679 | Parse the ABS counts and allocation workbooks |
| S13b | st-aa35 | Load ABS mesh blocks and Postal Areas into the ref schema |
| S14 | st-4132 | Fetch the Geofabrik extract and filter WA buildings |
| S15 | st-5337 | Load OSM buildings into a versioned ref.building partition |
| E3 | st-bbd0 | Exposure mart (M3) |
| S16 | st-8d7b | Compute buildings exposed per postcode and radius |
| S17 | st-f5e9 | Add ABS dwellings and the OSM-per-dwelling ratio to the mart |
| S18 | st-c9f1 | Append exposure history only when content changes |
| S19 | st-47d3 | Add blocking and advisory data checks in SQL |
| S20 | st-694b | Compare EXISTS and dissolved-buffer exposure queries |
| E4 | st-06c6 | Orchestration and deployment (M4) |
| S21 | st-b2da | Define Dagster partitioned assets and the daily schedule |
| S22 | st-591e | Add Dagster asset checks, failure alerts and the heartbeat |
| S23 | st-445e | Build the code image with GDAL and osmium-tool |
| S24a | st-20e4 | Write the compose stack, Dagster config, unit and ship script |
| S24b | st-66d1 | Ship the stack to luminosity and run the first deploy |
| S25 | st-83f8 | Run the first full WA load on luminosity |
| S26 | st-0be7 | Add nightly pg_dump, log rotation and a restore test |
| S36 | st-2870 | Re-request dates whose NRT slices are now covered by SP |
| E5 | st-1380 | Backfill and heat mask (M5) |
| S27 | st-a4a6 | Backfill the 2020-21 WA season from FIRMS SP |
| S28 | st-06f9 | Build the static heat-source mask from detection history |
| S29 | st-dcd8 | Add the Wooroloo golden-run regression fixture |
| E6 | st-074d | Publishing and DEA check (M6) |
| S30 | st-f4a6 | Compare FIRMS with DEA Hotspots weekly |
| S31 | st-df13 | Write the static map page and per-postcode downloads |
| S32 | st-59bd | Provision the S3 bucket and CloudFront distribution with Terraform |
| S33 | st-bd54 | Publish the site to S3 after each daily run |
| S37 | st-6e43 | Copy dumps and raw FIRMS files off-site weekly |
| E7 | st-7a46 | Going public (M7) |
| S34 | st-536e | Add gitleaks pre-commit config and a history scan script |
| S35 | st-12b3 | Finish the README for the public repo |
