-- FIRMS brightness temperatures on core.hotspot, in kelvin as FIRMS gives them.
--
-- VIIRS detections carry the pair bright_ti4 / bright_ti5 (I-4 and I-5 bands);
-- MODIS detections carry the pair brightness / bright_t31 (channels 21/22 and
-- 31). All four columns are nullable because a row only carries its own
-- family's pair; the check constraint refuses a row that carries both.

ALTER TABLE core.hotspot
    ADD COLUMN bright_ti4 double precision,
    ADD COLUMN bright_ti5 double precision,
    ADD COLUMN brightness double precision,
    ADD COLUMN bright_t31 double precision;

ALTER TABLE core.hotspot
    ADD CONSTRAINT hotspot_brightness_family_check
    CHECK (NOT (
        (bright_ti4 IS NOT NULL OR bright_ti5 IS NOT NULL)
        AND (brightness IS NOT NULL OR bright_t31 IS NOT NULL)
    ));
