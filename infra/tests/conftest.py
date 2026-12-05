"""Synthesize both stacks once per test session, with cdk.json's own context (ADR 0054).

The settings that come from Frank's environment (the alert email, the hosted zone) are fake
here; everything else (qualifier, boundary, AMI, cost center) is read from cdk.json, so the
tests check the app as `cdk deploy` builds it.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

# The CDK library runs on Node through jsii; it warns on every start on a Node release newer
# than it was tested with. CI's Node is a supported one.
os.environ.setdefault("JSII_SILENCE_WARNING_UNTESTED_NODE_VERSION", "1")

import aws_cdk as cdk
from aws_cdk.assertions import Template

from thermocline_infra import build
from thermocline_infra.settings import Settings

INFRA = Path(__file__).resolve().parents[1]
ALERT_EMAIL = "alerts@example.com"
ZONE_ID = "Z0123456789ABCDEFGHIJ"
AMI_ID = "ami-0123456789abcdef0"


@pytest.fixture(scope="session")
def cdk_json() -> dict:
    return json.loads((INFRA / "cdk.json").read_text())


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(
        alert_email=ALERT_EMAIL, hosted_zone_id=ZONE_ID, ami_id=AMI_ID, cost_center="DIVE"
    )


@pytest.fixture(scope="session")
def synthesized(cdk_json, settings):
    app = cdk.App(context=cdk_json["context"])
    governance, server = build(app, settings)
    assembly = app.synth()
    return {
        "app": app,
        "assembly": assembly,
        "governance": governance,
        "server": server,
    }


@pytest.fixture(scope="session")
def gov(synthesized) -> Template:
    return Template.from_stack(synthesized["governance"])


@pytest.fixture(scope="session")
def srv(synthesized) -> Template:
    return Template.from_stack(synthesized["server"])


@pytest.fixture(scope="session", params=["governance", "server"])
def each_stack(request, synthesized):
    """(stack, template) for each of the two stacks."""
    stack = synthesized[request.param]
    return stack, Template.from_stack(stack)
