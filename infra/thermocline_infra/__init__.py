"""thermocline's CDK app (ADR 0054): two stacks, governance first.

``build`` is what ``app.py`` runs and what the tests synthesize.
"""

from __future__ import annotations

import aws_cdk as cdk

from . import names
from .governance import GovernanceStack
from .server import AppStack
from .settings import Settings


def build(app: cdk.App, settings: Settings) -> tuple[GovernanceStack, AppStack]:
    # The region only: the account is the one deploying, so its number is never written here.
    env = cdk.Environment(region=names.REGION)

    def synthesizer() -> cdk.DefaultStackSynthesizer:
        # No BootstrapVersion parameter in the templates: CloudFormation would read it from
        # Parameter Store as cfn-exec, which may read no parameters. The CDK CLI makes the
        # same check itself, as the deploy role. (The qualifier comes from cdk.json.)
        return cdk.DefaultStackSynthesizer(generate_bootstrap_version_rule=False)

    governance = GovernanceStack(
        app,
        settings,
        env=env,
        synthesizer=synthesizer(),
        description="thermocline: budget, cost alerts, GitHub deploy role",
    )
    server = AppStack(
        app,
        settings,
        env=env,
        synthesizer=synthesizer(),
        description="thermocline: network, instance, backups, DNS",
    )
    # The alerts exist before anything that costs money.
    server.add_stack_dependency(governance)

    tags = {"Project": names.PROJECT, "Environment": names.ENVIRONMENT}
    tags["CostCenter"] = settings.cost_center
    for key, value in tags.items():
        # On every resource, not on the stacks: tagging a stack needs cloudformation:TagResource,
        # which the CDK deploy role doesn't have (bootstrap template v34).
        cdk.Tags.of(app).add(key, value, exclude_resource_types=["aws:cdk:stack"])
    return governance, server
