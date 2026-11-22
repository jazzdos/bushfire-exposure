#!/usr/bin/env bash
# Post MESSAGE to the Discord webhook held in 1Password.
# Adapted from deploy/systemd/fire-exposure-alert@.service
#
# Needs CREDENTIALS_DIRECTORY (systemd LoadCredential of op-service-account-token)
# and runs from the current release, where .env.tpl lives. The webhook URL is
# passed to curl on stdin and is never echoed or logged.
set -euo pipefail

if [ "$#" -ne 1 ]; then
    echo "usage: discord-post.sh MESSAGE" >&2
    exit 2
fi

token_file="${CREDENTIALS_DIRECTORY:?CREDENTIALS_DIRECTORY is not set}/op-service-account-token"
cd "$HOME/projects/fire-exposure/current"

OP_SERVICE_ACCOUNT_TOKEN="$(cat "$token_file")"
export OP_SERVICE_ACCOUNT_TOKEN
url="$(op run --no-masking --env-file .env.tpl -- printenv DISCORD_WEBHOOK_URL)"
echo "url = $url" | curl -fsS -m 10 -o /dev/null -K - --form-string "content=$1"
