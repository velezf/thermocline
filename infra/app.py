"""The CDK app's entry point (cdk.json "app"): `npx aws-cdk@<version> deploy` runs it.

Settings come from the environment or the repo's gitignored .env, and cdk.json's context
(thermocline_infra/settings.py); a missing one stops here with its name.
"""

from __future__ import annotations

import os
from pathlib import Path

import aws_cdk as cdk

from thermocline_infra import build
from thermocline_infra.settings import SettingsError, read

REPO = Path(__file__).resolve().parents[1]

app = cdk.App()
context = {
    key: app.node.try_get_context(key) for key in ("thermocline:amiId", "thermocline:costCenter")
}
try:
    settings = read(os.environ, REPO / ".env", context)
except SettingsError as err:
    raise SystemExit(f"thermocline infra: {err}") from None
build(app, settings)
app.synth()
