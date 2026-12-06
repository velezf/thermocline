"""thermocline-governance: the budget, the cost anomaly monitor and GitHub's deploy role.

Deployed before the app stack, so the alerts exist before anything costs money (ADR 0054).
"""

from __future__ import annotations

import hashlib
import json

import aws_cdk as cdk
from aws_cdk import aws_budgets as budgets
from aws_cdk import aws_ce as ce
from aws_cdk import aws_iam as iam
from constructs import Construct

from . import names
from .settings import Settings

GITHUB_OIDC = "token.actions.githubusercontent.com"

# The budget's alerts: what is compared, and at what percent of the budget. An ordinary month
# is about three quarters of the budget (ADR 0061): the first alert sits above that, so every
# alert means something changed.
ALERTS = [("ACTUAL", 85), ("ACTUAL", 100), ("FORECASTED", 100)]


class GovernanceStack(cdk.Stack):
    def __init__(self, scope: Construct, settings: Settings, **kwargs) -> None:
        super().__init__(scope, names.GOVERNANCE_STACK, **kwargs)
        self._budget(settings.alert_email)
        self._anomaly_monitor(settings.alert_email)
        self.deploy_role = self._github_deploy_role()
        # GitHub's production environment holds it as the secret AWS_DEPLOY_ROLE_ARN.
        cdk.CfnOutput(self, "DeployRoleArn", value=self.deploy_role.role_arn)

    def _budget(self, email: str) -> None:
        subscriber = budgets.CfnBudget.SubscriberProperty(subscription_type="EMAIL", address=email)
        budget = budgets.CfnBudget(
            self,
            "Budget",
            budget=budgets.CfnBudget.BudgetDataProperty(
                budget_name=names.BUDGET_NAME,
                budget_type="COST",
                time_unit="MONTHLY",
                budget_limit=budgets.CfnBudget.SpendProperty(amount=names.BUDGET_USD, unit="USD"),
                # The account also pays for reef-sfm: count only resources tagged for this
                # project. Frank activates the tag as a cost allocation tag (docs/aws-setup.md).
                cost_filters={"TagKeyValue": [f"user:Project${names.PROJECT}"]},
            ),
            notifications_with_subscribers=[
                budgets.CfnBudget.NotificationWithSubscribersProperty(
                    notification=budgets.CfnBudget.NotificationProperty(
                        notification_type=kind,
                        comparison_operator="GREATER_THAN",
                        threshold=percent,
                        threshold_type="PERCENTAGE",
                    ),
                    subscribers=[subscriber],
                )
                for kind, percent in ALERTS
            ],
        )
        # CloudFormation replaces a budget when its alerts or their address change, and
        # cannot replace a resource that keeps its name (ADR 0061). So the name ends in a
        # digest of the alerts as CloudFormation gets them: new alerts, new name.
        alerts = json.dumps(self.resolve(budget.notifications_with_subscribers), sort_keys=True)
        digest = hashlib.sha256(alerts.encode()).hexdigest()[:8]
        budget.add_property_override("Budget.BudgetName", f"{names.BUDGET_NAME}-{digest}")

    def _anomaly_monitor(self, email: str) -> None:
        monitor = ce.CfnAnomalyMonitor(
            self,
            "AnomalyMonitor",
            monitor_name=names.ANOMALY_MONITOR,
            monitor_type="CUSTOM",
            monitor_specification=json.dumps(
                {"Tags": {"Key": "Project", "Values": [names.PROJECT], "MatchOptions": ["EQUALS"]}}
            ),
        )
        ce.CfnAnomalySubscription(
            self,
            "AnomalySubscription",
            subscription_name=names.ANOMALY_MONITOR,
            monitor_arn_list=[monitor.attr_monitor_arn],
            # Email subscribers take DAILY or WEEKLY; IMMEDIATE would need SNS.
            frequency="DAILY",
            subscribers=[ce.CfnAnomalySubscription.SubscriberProperty(type="EMAIL", address=email)],
            threshold_expression=json.dumps(
                {
                    "Dimensions": {
                        "Key": "ANOMALY_TOTAL_IMPACT_ABSOLUTE",
                        "MatchOptions": ["GREATER_THAN_OR_EQUAL"],
                        "Values": [str(names.ANOMALY_ALERT_USD)],
                    }
                }
            ),
        )

    def _github_deploy_role(self) -> iam.Role:
        # The L1 provider: the L2 OpenIdConnectProvider is a custom resource backed by a Lambda,
        # which cfn-exec doesn't allow. IAM checks GitHub's certificate itself (no thumbprints).
        provider = iam.CfnOIDCProvider(
            self,
            "GitHubOidc",
            url=f"https://{GITHUB_OIDC}",
            client_id_list=["sts.amazonaws.com"],
        )
        role = iam.Role(
            self,
            "GitHubDeployRole",
            description="GitHub Actions in the production environment: run the deploy document",
            max_session_duration=cdk.Duration.hours(1),
            assumed_by=iam.FederatedPrincipal(
                provider.attr_arn,
                conditions={
                    "StringEquals": {
                        f"{GITHUB_OIDC}:aud": "sts.amazonaws.com",
                        f"{GITHUB_OIDC}:sub": (
                            f"{names.GITHUB_SUBJECT}:environment:{names.GITHUB_ENVIRONMENT}"
                        ),
                    }
                },
                assume_role_action="sts:AssumeRoleWithWebIdentity",
            ),
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid="SendTheDeployDocument",
                actions=["ssm:SendCommand"],
                resources=[
                    self.format_arn(
                        service="ssm", resource="document", resource_name=names.DEPLOY_DOCUMENT
                    )
                ],
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid="ToThermoclineInstancesOnly",
                actions=["ssm:SendCommand"],
                resources=[self.format_arn(service="ec2", resource="instance", resource_name="*")],
                conditions={"StringEquals": {"ssm:resourceTag/Project": names.PROJECT}},
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid="FindTheInstanceAndFollowTheDeploy",
                actions=[
                    "ec2:DescribeInstances",
                    "ssm:GetCommandInvocation",
                    "ssm:ListCommandInvocations",
                ],
                resources=["*"],
            )
        )
        return role
