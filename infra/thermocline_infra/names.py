"""The names the stacks, the IAM policies (infra/iam/), CI and the server agree on.

This module is their authority in the CDK app; the policies match them by pattern
(``thermocline-*``), and ``deploy/`` and ``.github/workflows/ci.yml`` cite them.
"""

PROJECT = "thermocline"
ENVIRONMENT = "prod"
# cfn-exec.json denies regional services anywhere else.
REGION = "us-east-1"

GOVERNANCE_STACK = "thermocline-governance"
APP_STACK = "thermocline-app"

DOMAIN = "thermocline.blue"

# The image CI pushes, by digest; a public GHCR package (ADR 0054).
IMAGE = "ghcr.io/velezf/thermocline"

# GitHub Actions may become the deploy role only from this repo's protected environment.
# The subject prefix is GitHub's immutable form, owner@id/repo@id: what its tokens carry for
# repositories created after 2026-07-15. GitHub reports it as sub_claim_prefix:
#   gh api repos/velezf/thermocline/actions/oidc/customization/sub
# Both IDs are public. The name-only form (repo:velezf/thermocline) is refused by AWS.
GITHUB_SUBJECT = "repo:velezf@6929470/thermocline@1477913009"
GITHUB_ENVIRONMENT = "production"

# The SSM document the deploy role may send; cfn-exec allows document/thermocline-*.
DEPLOY_DOCUMENT = "thermocline-deploy"

# How the budget's name starts; governance.py adds a digest of its alerts.
BUDGET_NAME = "thermocline-monthly"
BUDGET_USD = 15
ANOMALY_MONITOR = "thermocline-cost"
# An anomaly is emailed once its total impact reaches this many dollars.
ANOMALY_ALERT_USD = 5

# The image's unprivileged user (Dockerfile), which owns the database folder on the host.
APP_UID = 10001
