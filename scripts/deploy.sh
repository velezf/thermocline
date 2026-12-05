#!/usr/bin/env bash
# Deploys an image to thermocline's instance and waits for the result (ADR 0054):
#
#   scripts/deploy.sh sha256:<64 hex digits>
#
# The deploy job in .github/workflows/ci.yml runs it as the GitHub deploy role, after Frank
# approves the production environment. It finds the one running instance of the thermocline-app
# stack, sends it the deploy document with the digest, follows the command until it ends, and
# prints the instance's output. Exit 0 only if the deploy succeeded there (deploy/install.sh,
# which rolls back on its own when the new image is unhealthy).
set -euo pipefail

REGION="us-east-1"                 # infra/thermocline_infra/names.py REGION
STACK="thermocline-app"            # APP_STACK
DOCUMENT="thermocline-deploy"      # DEPLOY_DOCUMENT
WAIT_S="${THERMOCLINE_DEPLOY_WAIT_S:-1500}" # the document's own timeout is 1200 s

digest="${1:-}"
if [[ ! "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]; then
  echo "deploy.sh: not an image digest: '$digest' (sha256:<64 hex digits>)" >&2
  exit 2
fi

ids="$(aws ec2 describe-instances --region "$REGION" \
  --filters "Name=tag:aws:cloudformation:stack-name,Values=$STACK" \
  "Name=instance-state-name,Values=running" \
  --query 'Reservations[].Instances[].InstanceId' --output text)"
read -r -a instances <<<"$ids"
if [ "${#instances[@]}" -ne 1 ]; then
  echo "deploy.sh: expected one running instance in $STACK, found ${#instances[@]}: $ids" >&2
  exit 1
fi
instance="${instances[0]}"

command_id="$(aws ssm send-command --region "$REGION" \
  --document-name "$DOCUMENT" \
  --instance-ids "$instance" \
  --parameters "{\"digest\": [\"$digest\"]}" \
  --comment "deploy $digest" \
  --query Command.CommandId --output text)"
echo "deploy.sh: sent $DOCUMENT to $instance (command $command_id)"

waited=0
while :; do
  # Right after sending, the invocation may not exist yet; that counts as pending.
  answer="$(aws ssm get-command-invocation --region "$REGION" \
    --command-id "$command_id" --instance-id "$instance" \
    --query '{status: Status, out: StandardOutputContent, err: StandardErrorContent}' \
    --output json 2>/dev/null)" || answer='{"status": "Pending", "out": "", "err": ""}'
  status="$(python3 -c 'import json, sys; print(json.load(sys.stdin)["status"])' <<<"$answer")"
  case "$status" in
    Pending | InProgress | Delayed) ;;
    *) break ;;
  esac
  if [ "$waited" -ge "$WAIT_S" ]; then
    echo "deploy.sh: still $status after ${WAIT_S}s; see command $command_id" >&2
    exit 1
  fi
  sleep 5
  waited=$((waited + 5))
done

python3 -c '
import json, sys
answer = json.load(sys.stdin)
print(answer["out"], end="")
print(answer["err"], end="", file=sys.stderr)
' <<<"$answer"
echo "deploy.sh: $status"
[ "$status" = Success ]
