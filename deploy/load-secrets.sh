#!/bin/bash
# The app's secrets, from Parameter Store into an env file only root can read (ADR 0054).
# thermocline.service runs it before each start, so a changed parameter takes effect on the
# next restart. Each SecureString under SECRETS_PATH (written at first boot, /thermocline/app)
# becomes one line: /thermocline/app/AISSTREAM_API_KEY -> AISSTREAM_API_KEY=<value>. The values
# never reach a log; .env stays the source on the Mac.
#
# THERMOCLINE_HOST_ROOT prefixes every host path (tests only).
set -euo pipefail

root="${THERMOCLINE_HOST_ROOT:-}"
# shellcheck source=/dev/null
. "$root/etc/thermocline/infra.env" # AWS_REGION, SECRETS_PATH
out="$root/run/thermocline"
install -d -m 700 "$out"
tmp="$(mktemp "$out/env.XXXXXX")"
trap 'rm -f "$tmp"' EXIT

aws ssm get-parameters-by-path --region "$AWS_REGION" --path "$SECRETS_PATH" --with-decryption \
  --output json |
  python3 -c '
# Python 3.9 on the host (Amazon Linux 2023): no newer syntax here.
import json, re, sys
for p in json.load(sys.stdin)["Parameters"]:
    name = p["Name"].rsplit("/", 1)[1]
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", name) or "\n" in p["Value"]:
        sys.exit("load-secrets: parameter " + p["Name"] + " cannot be an environment variable")
    print(name + "=" + p["Value"])
' >"$tmp"
chmod 600 "$tmp"
mv "$tmp" "$out/env"
trap - EXIT
echo "load-secrets: $(wc -l <"$out/env" | tr -d ' ') value(s) from $SECRETS_PATH"
