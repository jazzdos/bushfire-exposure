# Secret references for `op run --env-file .env.tpl`. Every value is an op://
# reference; no secret is ever written to this file.
#
# Step H2 creates one item, fire-exposure, in the luminosity vault, with one
# field per variable named exactly like the variable.
FIRMS_MAP_KEY=op://luminosity/fire-exposure/FIRMS_MAP_KEY
POSTGRES_PASSWORD=op://luminosity/fire-exposure/POSTGRES_PASSWORD
DISCORD_WEBHOOK_URL=op://luminosity/fire-exposure/DISCORD_WEBHOOK_URL
KUMA_PUSH_URL=op://luminosity/fire-exposure/KUMA_PUSH_URL
FIRE_EXPOSURE_BIND_ADDR=op://luminosity/fire-exposure/FIRE_EXPOSURE_BIND_ADDR
