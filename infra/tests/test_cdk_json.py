"""cdk.json: how the CDK CLI runs the app, and the context it gives it (infra/iam/README.md)."""

from __future__ import annotations

import re


def test_the_thermo_bootstrap_and_its_toolkit_stack(cdk_json):
    assert cdk_json["context"]["@aws-cdk/core:bootstrapQualifier"] == "thermo"
    assert cdk_json["toolkitStackName"] == "CDKToolkit-thermocline"


def test_every_role_gets_the_thermocline_boundary(cdk_json):
    boundary = cdk_json["context"]["@aws-cdk/core:permissionsBoundary"]
    assert boundary == {"name": "thermocline-boundary"}


def test_the_ami_is_pinned_here(cdk_json):
    """Amazon Linux 2023, arm64, in us-east-1; changing it replaces the instance."""
    assert re.fullmatch(r"ami-[0-9a-f]{17}", cdk_json["context"]["thermocline:amiId"])


def test_the_cost_center_is_frank_s_code(cdk_json):
    assert cdk_json["context"]["thermocline:costCenter"] == "thermocline"


def test_the_app_runs_from_this_uv_project(cdk_json):
    assert cdk_json["app"] == "uv run python app.py"


def test_nothing_is_reported_to_aws_about_this_app(cdk_json):
    """Version reporting adds an AWS::CDK::Metadata resource the tests never see (the CLI adds
    it, not the library); the CLI's own telemetry is off too."""
    assert cdk_json["versionReporting"] is False
    assert cdk_json["context"]["cli-telemetry"] is False
