"""What holds for every stack: what cfn-exec lets CloudFormation build, the boundary on every
role, the cost tags, and nothing account-specific in the public repo (ADR 0054)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from helpers import flat, resources, tags_of

# Everything the stacks may contain. A type outside this list is either something cfn-exec
# (infra/iam/cfn-exec.json) doesn't allow, or a deliberate change to both.
ALLOWED_TYPES = {
    "AWS::EC2::VPC",
    "AWS::EC2::Subnet",
    "AWS::EC2::InternetGateway",
    "AWS::EC2::VPCGatewayAttachment",
    "AWS::EC2::RouteTable",
    "AWS::EC2::SubnetRouteTableAssociation",
    "AWS::EC2::Route",
    "AWS::EC2::SecurityGroup",
    "AWS::EC2::Instance",
    "AWS::EC2::EIP",
    "AWS::EC2::LaunchTemplate",
    "AWS::IAM::Role",
    "AWS::IAM::Policy",
    "AWS::IAM::InstanceProfile",
    "AWS::IAM::OIDCProvider",
    "AWS::S3::Bucket",
    "AWS::S3::BucketPolicy",
    "AWS::SSM::Document",
    "AWS::Route53::RecordSet",
    "AWS::Budgets::Budget",
    "AWS::CE::AnomalyMonitor",
    "AWS::CE::AnomalySubscription",
}

# Types that carry tags in CloudFormation, so cost allocation sees them.
MUST_BE_TAGGED = {
    "AWS::EC2::VPC",
    "AWS::EC2::Subnet",
    "AWS::EC2::InternetGateway",
    "AWS::EC2::RouteTable",
    "AWS::EC2::SecurityGroup",
    "AWS::EC2::Instance",
    "AWS::EC2::EIP",
    "AWS::IAM::Role",
    "AWS::IAM::OIDCProvider",
    "AWS::S3::Bucket",
    "AWS::SSM::Document",
    "AWS::Budgets::Budget",
    "AWS::CE::AnomalyMonitor",
    "AWS::CE::AnomalySubscription",
}

BOUNDARY = "arn:${AWS::Partition}:iam::${AWS::AccountId}:policy/thermocline-boundary"


def test_the_two_stacks_and_their_names(synthesized):
    """CloudFormation names generated roles, profiles and buckets after their stack, which is
    what lets the IAM policies match thermocline-*."""
    names = {synthesized["governance"].stack_name, synthesized["server"].stack_name}
    assert names == {"thermocline-governance", "thermocline-app"}


def test_only_resource_types_cfn_exec_lets_cloudformation_create(each_stack):
    _, template = each_stack
    types = {r["Type"] for r in template.to_json()["Resources"].values()}
    assert types <= ALLOWED_TYPES, f"not allowed: {sorted(types - ALLOWED_TYPES)}"


def test_no_lambda_and_no_custom_resources(each_stack):
    """cfn-exec allows no Lambda, so no construct that makes a custom resource."""
    _, template = each_stack
    types = {r["Type"] for r in template.to_json()["Resources"].values()}
    assert not {t for t in types if t.startswith(("Custom::", "AWS::Lambda::"))}
    assert not {t for t in types if t == "AWS::CloudFormation::CustomResource"}


def test_every_role_carries_the_boundary_and_a_generated_name(each_stack):
    _, template = each_stack
    roles = resources(template, "AWS::IAM::Role")
    assert roles, "each stack makes a role (GitHub's deploy role; the instance's)"
    for logical_id, role in roles.items():
        props = role["Properties"]
        assert flat(props.get("PermissionsBoundary", "")) == BOUNDARY, logical_id
        assert "RoleName" not in props, f"{logical_id}: let CloudFormation name it thermocline-…"


def test_no_managed_policies_are_attached(each_stack):
    """Inline statements only: what a role may do reads in this repo, not in AWS's policies."""
    _, template = each_stack
    for logical_id, role in resources(template, "AWS::IAM::Role").items():
        assert "ManagedPolicyArns" not in role["Properties"], logical_id


def test_every_taggable_resource_carries_the_cost_tags(each_stack, settings):
    _, template = each_stack
    expected = {"Project": "thermocline", "Environment": "prod", "CostCenter": settings.cost_center}
    for logical_id, res in template.to_json()["Resources"].items():
        tags = tags_of(res)
        if res["Type"] in MUST_BE_TAGGED:
            assert tags is not None, f"{logical_id} ({res['Type']}) has no tags"
        if tags is not None:
            assert tags | expected == tags, f"{logical_id}: {tags}"


def test_the_stacks_themselves_carry_no_tags(each_stack, synthesized):
    """The CDK deploy role may not cloudformation:TagResource (bootstrap template v34)."""
    stack, _ = each_stack
    artifact = synthesized["assembly"].get_stack_by_name(stack.stack_name)
    assert not artifact.tags


def test_us_east_1_and_no_account_number_in_the_template(each_stack):
    """The account number never goes in this public repo: the stacks take it at deploy time."""
    stack, template = each_stack
    assert stack.region == "us-east-1"
    assert not re.search(r"(?<!\d)\d{12}(?!\d)", json.dumps(template.to_json()))


def test_nothing_is_looked_up(synthesized):
    """A lookup writes cdk.context.json, keyed by account number, which would be committed."""
    manifest = json.loads((Path(synthesized["assembly"].directory) / "manifest.json").read_text())
    assert manifest.get("artifacts"), "no assembly manifest to check"
    assert not manifest.get("missing")


def test_deployed_with_the_thermo_bootstrap(each_stack, synthesized):
    """The assembly tells the CDK CLI which bootstrap to use: its roles, and the version
    parameter the CLI reads itself, as the deploy role, before it deploys."""
    stack, _ = each_stack
    manifest = json.loads((Path(synthesized["assembly"].directory) / "manifest.json").read_text())
    props = manifest["artifacts"][stack.stack_name]["properties"]
    assert props["bootstrapStackVersionSsmParameter"] == "/cdk-bootstrap/thermo/version"
    assert props["requiresBootstrapStackVersion"] >= 6
    assert "/cdk-thermo-deploy-role-" in props["assumeRoleArn"]
    assert "/cdk-thermo-cfn-exec-role-" in props["cloudFormationExecutionRoleArn"]


def test_cloudformation_is_not_asked_to_read_parameter_store(each_stack):
    """A template parameter of an SSM type is read by CloudFormation as cfn-exec, which may
    read no parameters. CDK's own BootstrapVersion parameter did exactly that and stopped the
    first deploy (2026-12-05) before anything was created."""
    _, template = each_stack
    for name, param in template.to_json().get("Parameters", {}).items():
        assert not param["Type"].startswith("AWS::SSM::Parameter"), name
    assert "CheckBootstrapVersion" not in template.to_json().get("Rules", {})
