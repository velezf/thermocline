"""thermocline's CDK app (ADR 0054). RED checkpoint: two empty stacks."""

from __future__ import annotations

import aws_cdk as cdk

from .settings import Settings


def build(app: cdk.App, settings: Settings) -> tuple[cdk.Stack, cdk.Stack]:
    return cdk.Stack(app, "thermocline-governance"), cdk.Stack(app, "thermocline-app")
