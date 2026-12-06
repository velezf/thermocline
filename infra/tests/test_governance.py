"""thermocline-governance: the budget, the anomaly monitor and GitHub's way in (ADR 0054).

Deployed first, so the alerts exist before anything costs money.
"""

from __future__ import annotations

import dataclasses
import json

import aws_cdk as cdk
from aws_cdk.assertions import Template
from conftest import ALERT_EMAIL
from helpers import actions, as_list, flat, only, resources, role_statements

from thermocline_infra import build, governance

GITHUB = "token.actions.githubusercontent.com"
DEPLOY_DOCUMENT_ARN = "arn:${AWS::Partition}:ssm:us-east-1:${AWS::AccountId}:document/{name}"


def test_a_15_dollar_monthly_budget_filtered_to_the_project_tag(gov):
    _, budget = only(gov, "AWS::Budgets::Budget")
    data = budget["Properties"]["Budget"]
    assert data["BudgetName"].startswith("thermocline-"), "cfn-exec allows budget/thermocline-*"
    assert (data["BudgetType"], data["TimeUnit"]) == ("COST", "MONTHLY")
    assert data["BudgetLimit"] == {"Amount": 15, "Unit": "USD"}
    # The account also pays for reef-sfm: only resources tagged Project=thermocline count.
    assert data["CostFilters"] == {"TagKeyValue": ["user:Project$thermocline"]}


def test_budget_emails_only_when_a_month_runs_above_normal(gov):
    """An ordinary month costs about three quarters of the budget (ADR 0061), so an alert at
    50% would arrive every month and teach nothing. 85% of actual spend is the first sign of
    something extra; 100% of actual and of forecast are the budget itself."""
    _, budget = only(gov, "AWS::Budgets::Budget")
    notes = budget["Properties"]["NotificationsWithSubscribers"]
    got = sorted(
        (n["Notification"]["NotificationType"], n["Notification"]["Threshold"]) for n in notes
    )
    assert got == [("ACTUAL", 85), ("ACTUAL", 100), ("FORECASTED", 100)]
    for n in notes:
        assert n["Notification"]["ComparisonOperator"] == "GREATER_THAN"
        assert n["Notification"]["ThresholdType"] == "PERCENTAGE"
        assert n["Subscribers"] == [{"SubscriptionType": "EMAIL", "Address": ALERT_EMAIL}]


def budget_as_built(cdk_json, settings) -> dict:
    """The budget's properties in a fresh synthesis of the governance stack."""
    app = cdk.App(context=cdk_json["context"])
    stack, _ = build(app, settings)
    _, budget = only(Template.from_stack(stack), "AWS::Budgets::Budget")
    return budget["Properties"]


def test_a_budget_whose_alerts_change_gets_a_new_name(cdk_json, settings, monkeypatch):
    """CloudFormation replaces a budget when its alerts or their address change, and cannot
    replace a resource that keeps its name: the first retune stopped there (ADR 0061). So the
    name differs whenever the alerts do, and only then."""
    now = budget_as_built(cdk_json, settings)
    name = now["Budget"]["BudgetName"]
    assert name.startswith("thermocline-monthly-"), "names.BUDGET_NAME, then what tells them apart"
    assert budget_as_built(cdk_json, settings)["Budget"]["BudgetName"] == name, (
        "the same alerts must give the same name, or every deploy replaces the budget"
    )

    moved = dataclasses.replace(settings, alert_email="elsewhere@example.com")
    other_address = budget_as_built(cdk_json, moved)
    assert other_address["NotificationsWithSubscribers"] != now["NotificationsWithSubscribers"]
    assert other_address["Budget"]["BudgetName"] != name

    monkeypatch.setattr(governance, "ALERTS", [("ACTUAL", 90), *governance.ALERTS[1:]])
    other_threshold = budget_as_built(cdk_json, settings)
    assert other_threshold["NotificationsWithSubscribers"] != now["NotificationsWithSubscribers"]
    assert other_threshold["Budget"]["BudgetName"] not in (
        name,
        other_address["Budget"]["BudgetName"],
    )


def test_a_cost_anomaly_monitor_on_the_project_tag_emails_daily(gov):
    monitor_id, monitor = only(gov, "AWS::CE::AnomalyMonitor")
    props = monitor["Properties"]
    assert props["MonitorName"].startswith("thermocline-")
    assert props["MonitorType"] == "CUSTOM"
    spec = json.loads(props["MonitorSpecification"])
    assert spec["Tags"]["Key"] == "Project"
    assert spec["Tags"]["Values"] == ["thermocline"]

    _, sub = only(gov, "AWS::CE::AnomalySubscription")
    props = sub["Properties"]
    assert props["SubscriptionName"].startswith("thermocline-")
    assert props["MonitorArnList"] == [{"Fn::GetAtt": [monitor_id, "MonitorArn"]}]
    # Email subscribers take DAILY or WEEKLY; IMMEDIATE needs SNS, which cfn-exec doesn't allow.
    assert props["Frequency"] == "DAILY"
    assert props["Subscribers"] == [{"Type": "EMAIL", "Address": ALERT_EMAIL}]
    assert "ANOMALY_TOTAL_IMPACT_ABSOLUTE" in props["ThresholdExpression"]


def test_github_actions_signs_in_through_oidc(gov):
    _, provider = only(gov, "AWS::IAM::OIDCProvider")
    assert provider["Properties"]["Url"] == f"https://{GITHUB}"
    assert provider["Properties"]["ClientIdList"] == ["sts.amazonaws.com"]


def deploy_role(gov) -> tuple[str, dict]:
    federated = {
        logical_id: role
        for logical_id, role in resources(gov, "AWS::IAM::Role").items()
        if any(
            "Federated" in s.get("Principal", {})
            for s in role["Properties"]["AssumeRolePolicyDocument"]["Statement"]
        )
    }
    assert len(federated) == 1, f"expected one GitHub deploy role, found {sorted(federated)}"
    return next(iter(federated.items()))


def test_only_this_repo_s_production_environment_may_become_the_deploy_role(gov):
    provider_id, _ = only(gov, "AWS::IAM::OIDCProvider")
    _, role = deploy_role(gov)
    (stmt,) = role["Properties"]["AssumeRolePolicyDocument"]["Statement"]
    assert stmt["Effect"] == "Allow"
    assert stmt["Action"] == "sts:AssumeRoleWithWebIdentity"
    assert stmt["Principal"]["Federated"] in (
        {"Ref": provider_id},
        {"Fn::GetAtt": [provider_id, "Arn"]},
    )
    # Exact matches, no StringLike: a branch, a pull request or another environment can't.
    # The subject is GitHub's immutable form, with the owner's and the repository's IDs: what
    # it issues for repositories created after 2026-07-15. AWS refused the name-only form on
    # the first deploy (2026-12-05). A renamed or recreated repository gets other IDs, so a
    # namesake can never become the role.
    assert stmt["Condition"] == {
        "StringEquals": {
            f"{GITHUB}:aud": "sts.amazonaws.com",
            f"{GITHUB}:sub": "repo:velezf@6929470/thermocline@1477913009:environment:production",
        }
    }
    assert role["Properties"]["MaxSessionDuration"] == 3600


def test_the_deploy_role_runs_the_deploy_document_on_thermocline_instances_and_nothing_else(
    gov, srv
):
    role_id, _ = deploy_role(gov)
    statements = role_statements(gov, role_id)
    assert actions(statements) == {
        "ssm:SendCommand",
        "ssm:GetCommandInvocation",
        "ssm:ListCommandInvocations",
        "ec2:DescribeInstances",
    }
    _, document = only(srv, "AWS::SSM::Document")
    name = document["Properties"]["Name"]
    for stmt in statements:
        assert stmt["Effect"] == "Allow"
        if "ssm:SendCommand" not in as_list(stmt["Action"]):
            assert set(as_list(stmt["Action"])).isdisjoint({"ssm:SendCommand"})
            continue
        assert as_list(stmt["Action"]) == ["ssm:SendCommand"]
        for resource in map(flat, as_list(stmt["Resource"])):
            if ":document/" in resource:
                assert resource == DEPLOY_DOCUMENT_ARN.replace("{name}", name)
                assert "Condition" not in stmt
            else:
                assert (
                    resource == "arn:${AWS::Partition}:ec2:us-east-1:${AWS::AccountId}:instance/*"
                )
                assert stmt["Condition"] == {
                    "StringEquals": {"ssm:resourceTag/Project": "thermocline"}
                }


def test_the_deploy_role_s_arn_is_an_output_for_github_s_secret(gov):
    """It becomes the production environment's AWS_DEPLOY_ROLE_ARN (docs/aws-setup.md)."""
    role_id, _ = deploy_role(gov)
    output = gov.to_json()["Outputs"]["DeployRoleArn"]
    assert output["Value"] == {"Fn::GetAtt": [role_id, "Arn"]}
