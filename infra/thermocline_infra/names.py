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
GITHUB_REPO = "velezf/thermocline"
GITHUB_ENVIRONMENT = "production"

# The SSM document the deploy role may send; cfn-exec allows document/thermocline-*.
DEPLOY_DOCUMENT = "thermocline-deploy"

BUDGET_NAME = "thermocline-monthly"
BUDGET_USD = 15
ANOMALY_MONITOR = "thermocline-cost"
# An anomaly is emailed once its total impact reaches this many dollars.
ANOMALY_ALERT_USD = 5

# The image's unprivileged user (Dockerfile), which owns the database folder on the host.
APP_UID = 10001
