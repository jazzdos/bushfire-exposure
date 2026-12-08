# Secret references for `op run --env-file .env.tpl`. Every value is a 1Password
# secret reference; no secret is ever written to this file.
#
# Step H2 creates one item, fire-exposure, in the luminosity vault. It has eight
# fields, one per variable below, named exactly like the variable. The SITE pair
# is the site uploader key and the BACKUP pair is the off-site uploader key.
FIRMS_MAP_KEY=op://luminosity/fire-exposure/FIRMS_MAP_KEY
POSTGRES_PASSWORD=op://luminosity/fire-exposure/POSTGRES_PASSWORD
DISCORD_WEBHOOK_URL=op://luminosity/fire-exposure/DISCORD_WEBHOOK_URL
FIRE_EXPOSURE_BIND_ADDR=op://luminosity/fire-exposure/FIRE_EXPOSURE_BIND_ADDR
SITE_AWS_ACCESS_KEY_ID=op://luminosity/fire-exposure/SITE_AWS_ACCESS_KEY_ID
SITE_AWS_SECRET_ACCESS_KEY=op://luminosity/fire-exposure/SITE_AWS_SECRET_ACCESS_KEY
BACKUP_AWS_ACCESS_KEY_ID=op://luminosity/fire-exposure/BACKUP_AWS_ACCESS_KEY_ID
BACKUP_AWS_SECRET_ACCESS_KEY=op://luminosity/fire-exposure/BACKUP_AWS_SECRET_ACCESS_KEY
