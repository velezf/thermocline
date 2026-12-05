"""Do the policies in infra/iam/ allow what the stacks need, and nothing they shouldn't? (ADR 0054)

The policies were written before the stacks existed. This asks AWS's own policy simulator,
without deploying anything:

- **CloudFormation's execution role** (``cfn-exec.json``): for every resource in the
  synthesized templates, every action CloudFormation's handler for that type says it calls
  (``iam/handler-permissions.json``, recorded from the CloudFormation registry), on that
  resource's ARN and with the tags, boundary and names the real call would carry. An action
  a handler lists but these templates never cause is named in ``NOT_USED`` with the reason.
- **The roles the stacks create** (the instance's and GitHub's): their own statements, read
  from the templates, capped by ``boundary.json``.
- **The operator role** (``operator.json``): what the first deploy needs of it.
- **What must be refused**: other instance types, roles without the boundary, other regions,
  other domains, untagged resources, other documents, other buckets and parameters.

    cd infra
    uv run python -m thermocline_infra.iam_simulation record   # refresh the two recorded lists
    uv run python -m thermocline_infra.iam_simulation run      # simulate; writes iam/simulation.json

Both need AWS credentials that may call ``cloudformation:DescribeType`` and
``iam:SimulateCustomPolicy`` (read-only; the CDK lookup role has them). ``record`` also reads
AWS's public service reference, which says what kind of resource each action is checked
against (``iam/action-resources.json``): the simulator answers "denied" for an ARN of the
wrong kind, whatever the policy says. For the same reason every case that expects a refusal is
also asked of a policy that allows everything, and must then be allowed: a refusal has to come
from the policy, never from a malformed question. ``run`` exits 1 if any check has the wrong
answer. ``infra/tests/test_iam_simulation.py`` fails when the recorded run
no longer matches the policies or the stacks, so a change to either means running this again.

The simulator judges policies, not CloudFormation: whether a handler really makes every call
it lists, and in which order tags land, only a deploy shows.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import names

INFRA = Path(__file__).resolve().parents[1]
IAM = INFRA / "iam"
HANDLERS_FILE = IAM / "handler-permissions.json"
REFERENCE_FILE = IAM / "action-resources.json"
RESULTS_FILE = IAM / "simulation.json"
SERVICE_REFERENCE = "https://servicereference.us-east-1.amazonaws.com/v1/{service}/{service}.json"

REGION = "us-east-1"
# A made-up account: the policies say `*`, and the real number stays out of the repo.
ACCOUNT = "111122223333"
BOUNDARY_ARN = f"arn:aws:iam::{ACCOUNT}:policy/thermocline-boundary"
SIMULATED_HANDLERS = ("create", "read", "update", "delete")

# Handler actions these templates never cause: {resource type: {action pattern: reason}}.
# Everything else a handler lists must be allowed. Kinds of reason:
#   unused      the property that needs it is not set in the template;
#   on-change   needed only if that property is later changed or removed: a reviewed
#               addition to cfn-exec.json when it is;
#   by-design   refused on purpose;
#   unverified  may be called anyway; only a deploy finds out. (None now: the first deploy,
#               2026-12-05, made the budget and the subnet association without the two
#               that were marked so.)
NOT_USED: dict[str, dict[str, str]] = {
    "AWS::Budgets::Budget": {
        "billing:GetBillingViewData": "unused: for a BillingViewArn, which is not set",
    },
    "AWS::EC2::EIP": {
        "ec2:AcceptAddressTransfer": "unused: TransferAddress is not set",
    },
    "AWS::EC2::Instance": {
        "ec2:AttachVolume": "unused: Volumes (extra EBS volumes) is not set",
        "ec2:DetachVolume": "unused: Volumes (extra EBS volumes) is not set",
        "ec2:ModifyInstancePlacement": "unused: Affinity, Tenancy and HostId are not set",
        "ec2:ModifyPrivateDnsNameOptions": "unused: PrivateDnsNameOptions is not set",
        "ec2:ModifyInstanceMaintenanceOptions": "unused: no maintenance options are set",
        "ec2:MonitorInstances": "unused: Monitoring (detailed) is not set",
        "ec2:UnmonitorInstances": "unused: Monitoring (detailed) is not set",
        "ssm:CreateAssociation": "unused: SsmAssociations is not set",
        "ssm:DeleteAssociation": "unused: SsmAssociations is not set",
    },
    "AWS::EC2::SecurityGroup": {
        "ec2:ModifySecurityGroupAttribute": "on-change: the group's attributes",
        "ec2:ResetSecurityGroupAttribute": "on-change: the group's attributes",
        "ec2:UpdateSecurityGroupRuleDescriptions*": "on-change: a rule's description",
    },
    "AWS::EC2::Subnet": {
        "ec2:*SubnetCidrBlock": "unused: no IPv6 block",
    },
    "AWS::EC2::SubnetRouteTableAssociation": {
        "ec2:ReplaceRouteTableAssociation": "unused: for a subnet that already has an association",
    },
    "AWS::EC2::VPC": {
        "ec2:CreateVpcEncryptionControl": "unused: no VPC encryption control",
        "ec2:ModifyVpcTenancy": "on-change: InstanceTenancy",
    },
    "AWS::EC2::VPCGatewayAttachment": {
        "ec2:*VpnGateway": "unused: an internet gateway, not a VPN gateway",
    },
    "AWS::IAM::OIDCProvider": {
        "iam:ListOpenIDConnectProviderTags": "on-change: the provider's tags",
    },
    "AWS::IAM::Policy": {
        "iam:*UserPolicy": "unused: the policies attach to roles only",
        "iam:*GroupPolicy": "unused: the policies attach to roles only",
    },
    "AWS::IAM::Role": {
        "iam:DeleteRolePermissionsBoundary": "by-design: cfn-exec never loosens the boundary",
    },
    "AWS::S3::Bucket": {
        "iam:PassRole": "unused: no replication role",
        "s3tables:*": "unused: no metadata tables",
        "s3:*MetadataTableConfiguration": "unused: no metadata tables",
        "s3:UpdateBucketMetadata*": "unused: no metadata tables",
        "s3:PutAccelerateConfiguration": "unused: property not set",
        "s3:PutAnalyticsConfiguration": "unused: property not set",
        "s3:PutBucketAbac": "unused: property not set",
        "s3:PutBucketAcl": "unused: no ACLs (bucket owner enforced)",
        "s3:PutBucketCORS": "unused: property not set",
        "s3:PutBucketDefaultStorageClass": "unused: property not set",
        "s3:PutBucketLogging": "unused: property not set",
        "s3:PutBucketNotification": "unused: property not set",
        "s3:PutBucketObjectLockConfiguration": "unused: no object lock",
        "s3:PutObjectLockConfiguration": "unused: no object lock",
        "s3:PutBucketReplication": "unused: no replication",
        "s3:PutReplicationConfiguration": "unused: no replication",
        "s3:PutBucketWebsite": "unused: property not set",
        "s3:PutIntelligentTieringConfiguration": "unused: property not set",
        "s3:PutInventoryConfiguration": "unused: property not set",
        "s3:PutMetricsConfiguration": "unused: property not set",
        "s3:PutObjectAcl": "unused: no ACLs (bucket owner enforced)",
        "s3:DeleteObject": "unused: nothing is written to the bucket by the stack",
        "s3:DeleteBucketAnalyticsConfiguration": "unused: property not set",
        "s3:DeleteBucketCors": "unused: property not set",
        "s3:DeleteBucketMetricsConfiguration": "unused: property not set",
        "s3:DeleteBucketReplication": "unused: no replication",
        "s3:DeleteBucketWebsite": "unused: property not set",
        "s3:DeleteBucketEncryption": "on-change: removing BucketEncryption",
        "s3:DeleteBucketLifecycle": "on-change: removing LifecycleConfiguration",
        "s3:UntagResource": "on-change: removing a tag",
    },
    "AWS::SSM::Document": {
        "iam:PassRole": "unused: no attachments",
        "s3:GetObject": "unused: no attachments",
    },
}

# CloudFormation resource type -> the kind of EC2 resource its handler acts on.
EC2_KIND = {
    "AWS::EC2::VPC": "vpc",
    "AWS::EC2::Subnet": "subnet",
    "AWS::EC2::InternetGateway": "internet-gateway",
    "AWS::EC2::VPCGatewayAttachment": "internet-gateway",
    "AWS::EC2::RouteTable": "route-table",
    "AWS::EC2::Route": "route-table",
    "AWS::EC2::SubnetRouteTableAssociation": "route-table",
    "AWS::EC2::SecurityGroup": "security-group",
    "AWS::EC2::Instance": "instance",
    "AWS::EC2::EIP": "elastic-ip",
}
# One example of every kind of EC2 resource the app stack has or touches (a launch uses the
# image, the subnet, the group, a network interface and a volume besides the instance).
EC2_WORLD = {
    ("ec2", kind): f"arn:aws:ec2:{REGION}:{'' if kind == 'image' else ACCOUNT}:{kind}/example"
    for kind in (*sorted(set(EC2_KIND.values())), "network-interface", "volume", "image")
}
ALLOW_EVERYTHING = (
    '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Action":"*","Resource":"*"}]}'
)


@dataclass(frozen=True)
class Case:
    """One question for the simulator: may these policies do these actions on this resource?"""

    name: str
    policies: tuple[str, ...]  # file names in iam/, or JSON policy documents
    actions: tuple[str, ...]
    resource: str
    context: tuple[tuple[str, tuple[str, ...]], ...] = ()
    boundary: str | None = None  # file name in iam/
    expect: str = "allowed"  # or "denied"


@dataclass
class World:
    """The synthesized templates, with an example ARN for every resource in them."""

    templates: dict[str, dict]  # stack name -> template
    arns: dict[str, str] = field(default_factory=dict)  # logical ID -> ARN
    names: dict[str, str] = field(default_factory=dict)  # logical ID -> what Ref returns
    kinds: dict[str, tuple[str, str]] = field(default_factory=dict)  # logical ID -> (service, kind)

    def resources(self):
        for stack, template in self.templates.items():
            for logical_id, res in template["Resources"].items():
                yield stack, logical_id, res


def ctx(pairs: dict[str, str | tuple[str, ...]]) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """Context keys for a request; the region is always there, as in every real call."""
    entries = {"aws:RequestedRegion": REGION, **pairs}
    return tuple(sorted((k, (v,) if isinstance(v, str) else tuple(v)) for k, v in entries.items()))


# --- The templates as the simulator needs them ---------------------------------------------


def synthesize() -> dict[str, dict]:
    """Both stacks' templates, built as the tests build them (cdk.json's context, example
    settings: the simulation depends on neither the alert address nor the zone)."""
    os.environ.setdefault("JSII_SILENCE_WARNING_UNTESTED_NODE_VERSION", "1")
    import aws_cdk as cdk
    from aws_cdk.assertions import Template

    from . import build
    from .settings import Settings

    cdk_json = json.loads((INFRA / "cdk.json").read_text())
    app = cdk.App(context=cdk_json["context"])
    settings = Settings(
        alert_email="alerts@example.com",
        hosted_zone_id="Z0123456789EXAMPLE",
        ami_id="ami-0123456789abcdef0",
        cost_center="example",
    )
    stacks = build(app, settings)
    return {stack.stack_name: Template.from_stack(stack).to_json() for stack in stacks}


def world(templates: dict[str, dict]) -> World:
    w = World(templates)

    def add(logical_id: str, service: str, kind: str, arn: str, name: str | None = None) -> None:
        w.kinds[logical_id], w.arns[logical_id] = (service, kind), arn
        w.names[logical_id] = name or arn

    for stack, logical_id, res in w.resources():
        kind, props = res["Type"], res.get("Properties", {})
        generated = f"{stack}-{logical_id}-EXAMPLE"  # how CloudFormation names what it creates
        if kind in EC2_KIND:
            add(logical_id, "ec2", EC2_KIND[kind], EC2_WORLD["ec2", EC2_KIND[kind]], "example")
        elif kind == "AWS::IAM::Role":
            add(logical_id, "iam", "role", f"arn:aws:iam::{ACCOUNT}:role/{generated}", generated)
        elif kind == "AWS::IAM::InstanceProfile":
            arn = f"arn:aws:iam::{ACCOUNT}:instance-profile/{generated}"
            add(logical_id, "iam", "instance-profile", arn, generated)
        elif kind == "AWS::IAM::OIDCProvider":
            host = props["Url"].removeprefix("https://")
            add(logical_id, "iam", "oidc-provider", f"arn:aws:iam::{ACCOUNT}:oidc-provider/{host}")
        elif kind == "AWS::S3::Bucket":
            add(logical_id, "s3", "bucket", f"arn:aws:s3:::{generated.lower()}", generated.lower())
        elif kind == "AWS::SSM::Document":
            arn = f"arn:aws:ssm:{REGION}:{ACCOUNT}:document/{props['Name']}"
            add(logical_id, "ssm", "document", arn, props["Name"])
        elif kind == "AWS::Budgets::Budget":
            name = props["Budget"]["BudgetName"]
            add(logical_id, "budgets", "budget", f"arn:aws:budgets::{ACCOUNT}:budget/{name}")
        elif kind == "AWS::CE::AnomalyMonitor":
            add(logical_id, "ce", "anomalymonitor", f"arn:aws:ce::{ACCOUNT}:anomalymonitor/example")
        elif kind == "AWS::CE::AnomalySubscription":
            arn = f"arn:aws:ce::{ACCOUNT}:anomalysubscription/example"
            add(logical_id, "ce", "anomalysubscription", arn)
        elif kind == "AWS::Route53::RecordSet":
            add(
                logical_id,
                "route53",
                "hostedzone",
                f"arn:aws:route53:::hostedzone/{props['HostedZoneId']}",
            )
    return w


def render(value, w: World) -> object:
    """A template value with its intrinsic functions resolved against the example world."""
    if isinstance(value, list):
        return [render(v, w) for v in value]
    if not isinstance(value, dict):
        return value
    if len(value) == 1:
        ((fn, arg),) = value.items()
        if fn == "Ref":
            pseudo = {"AWS::Partition": "aws", "AWS::AccountId": ACCOUNT, "AWS::Region": REGION}
            return pseudo.get(arg) or w.names.get(arg) or w.arns[arg]
        if fn == "Fn::GetAtt" and arg[1] == "Arn":
            return w.arns[arg[0]]
        if fn == "Fn::Join":
            return arg[0].join(str(render(part, w)) for part in arg[1])
    return {key: render(v, w) for key, v in value.items()}


def role_policy(w: World, role_id: str) -> str:
    """A created role's own statements, as one policy document."""
    statements = []
    for _stack, _logical_id, res in w.resources():
        if res["Type"] == "AWS::IAM::Policy" and {"Ref": role_id} in res["Properties"]["Roles"]:
            statements += res["Properties"]["PolicyDocument"]["Statement"]
    assert statements, f"no inline policy for {role_id}"
    return json.dumps({"Version": "2012-10-17", "Statement": render(statements, w)})


def only(w: World, kind: str, where=lambda res: True) -> tuple[str, dict]:
    found = [(i, r) for _s, i, r in w.resources() if r["Type"] == kind and where(r)]
    assert len(found) == 1, f"expected one {kind}, found {[i for i, _ in found]}"
    return found[0]


# --- The cases -----------------------------------------------------------------------------


def not_used(kind: str, action: str) -> str | None:
    for pattern, reason in NOT_USED.get(kind, {}).items():
        if fnmatch.fnmatchcase(action, pattern):
            return reason
    return None


def handler_cases(w: World, handlers: dict, reference: dict) -> list[Case]:
    """cfn-exec.json against every action CloudFormation's handlers list for the resources."""
    cases = []
    for stack, logical_id, res in w.resources():
        kind, props = res["Type"], res.get("Properties", {})
        for handler in SIMULATED_HANDLERS:
            by_target: dict[tuple, list[str]] = {}
            for action in sorted(set(handlers[kind].get(handler, []))):
                if not_used(kind, action):
                    continue
                extra = ctx(context_for(kind, props, action))
                for resource in targets(w, reference, stack, logical_id, action):
                    by_target.setdefault((resource, extra), []).append(action)
            for (resource, context_), actions in sorted(by_target.items()):
                cases.append(
                    Case(
                        name=f"{stack}/{logical_id} ({kind.removeprefix('AWS::')}) {handler}",
                        policies=("cfn-exec.json",),
                        actions=tuple(actions),
                        resource=resource,
                        context=context_,
                    )
                )
    return cases


def context_for(kind: str, props: dict, action: str) -> dict[str, str | tuple[str, ...]]:
    """The condition keys a real call of ``action`` for this resource carries."""
    service = action.split(":")[0]
    if action == "ec2:RunInstances":
        return {"ec2:InstanceType": "t4g.micro"}
    if service == "ec2":
        # Everything the stacks create is tagged (infra/tests/test_guardrails.py).
        return {"ec2:ResourceTag/Project": "thermocline"}
    if action == "iam:PassRole":
        return {"iam:PassedToService": "ec2.amazonaws.com"}
    if service == "iam" and kind in ("AWS::IAM::Role", "AWS::IAM::Policy"):
        return {"iam:PermissionsBoundary": BOUNDARY_ARN}
    if action == "route53:ChangeResourceRecordSets":
        key = "route53:ChangeResourceRecordSetsNormalizedRecordNames"
        return {key: (props["Name"].rstrip("."),)}
    return {}


def targets(w: World, reference: dict, stack: str, logical_id: str, action: str) -> list[str]:
    """The ARNs a real call of ``action`` for this resource is checked against: of the kinds
    of resource the action takes (AWS's service reference), the ones this resource is or
    refers to, else an example of each kind; ``*`` for an action that takes no resource."""
    service = action.split(":")[0]
    kinds = reference["actions"].get(action)
    if kinds is None:
        raise SystemExit(f"{action} is not in {REFERENCE_FILE.name}: run `record` again")
    if not kinds:
        return ["*"]
    near = nearby(w, stack, logical_id)
    formats = reference["arn_formats"][service]
    own = w.kinds.get(logical_id)
    if (
        own
        and own[1] in kinds
        and formats[own[1]].split(":")[2] == own[0]
        and action != "ec2:RunInstances"
    ):
        return [w.arns[logical_id]]  # the resource itself is what the call names
    found = []
    for kind in kinds:
        # A kind named by another service's action (ssm's "instance") is that service's ARN.
        owner = formats[kind].split(":")[2]
        if (owner, kind) in near:
            found.append(near[owner, kind])
    return found or [example_arn(formats[kind]) for kind in kinds]


def nearby(w: World, stack: str, logical_id: str) -> dict[tuple[str, str], str]:
    """(service, kind) -> ARN for what a resource's handler acts on: every EC2 example, the
    stack's bucket, document, zone, budget and monitors, and the IAM resources this one is
    or refers to."""
    res = w.templates[stack]["Resources"][logical_id]
    kind, props = res["Type"], res.get("Properties", {})
    near = dict(EC2_WORLD)
    for other_stack, other_id, _res in w.resources():
        if other_stack == stack and other_id in w.kinds and w.kinds[other_id][0] != "iam":
            near.setdefault(w.kinds[other_id], w.arns[other_id])
    related = [logical_id]
    if kind in ("AWS::IAM::Policy", "AWS::IAM::InstanceProfile"):
        related.append(props["Roles"][0]["Ref"])
    if kind == "AWS::EC2::Instance":
        profile_id = props["IamInstanceProfile"]["Ref"]
        profile = w.templates[stack]["Resources"][profile_id]
        related += [profile_id, profile["Properties"]["Roles"][0]["Ref"]]
    for related_id in related:
        if related_id in w.kinds:
            near[w.kinds[related_id]] = w.arns[related_id]
    if kind == "AWS::IAM::Policy":
        near.pop(("iam", "policy"), None)  # an inline policy: the role is what is checked
    return near


def example_arn(arn_format: str) -> str:
    filled = arn_format.replace("${Partition}", "aws").replace("${Region}", REGION)
    return re.sub(r"\$\{[^}]+\}", "example", filled.replace("${Account}", ACCOUNT))


def role_cases(w: World) -> list[Case]:
    """The roles the stacks create: their own statements, capped by the boundary."""
    _, profile = only(w, "AWS::IAM::InstanceProfile")
    server_role = profile["Properties"]["Roles"][0]["Ref"]
    deploy_role, _ = only(
        w,
        "AWS::IAM::Role",
        lambda r: "Federated" in json.dumps(r["Properties"]["AssumeRolePolicyDocument"]),
    )
    bucket_id, _ = only(w, "AWS::S3::Bucket")
    document_id, _ = only(w, "AWS::SSM::Document")
    instance = f"arn:aws:ec2:{REGION}:{ACCOUNT}:instance/i-0example"
    parameter = f"arn:aws:ssm:{REGION}:{ACCOUNT}:parameter"
    server, deploy = role_policy(w, server_role), role_policy(w, deploy_role)
    bucket = w.arns[bucket_id]
    via_ssm = {"kms:ViaService": f"ssm.{REGION}.amazonaws.com"}
    key = f"arn:aws:kms:{REGION}:{ACCOUNT}:key/example"
    tagged = {"ssm:resourceTag/Project": "thermocline"}
    aws_document = f"arn:aws:ssm:{REGION}::document/AWS-RunShellScript"

    def case(name, policy, actions, resource, extra=None, expect="allowed"):
        return Case(
            name, (policy,), tuple(actions), resource, ctx(extra or {}), "boundary.json", expect
        )

    agent = [
        "ssm:UpdateInstanceInformation",
        "ssmmessages:CreateControlChannel",
        "ssmmessages:CreateDataChannel",
        "ssmmessages:OpenControlChannel",
        "ssmmessages:OpenDataChannel",
        "ec2messages:GetMessages",
    ]
    return [
        # The instance: deploy/load-secrets.sh, deploy/backup.sh and the SSM agent.
        case("instance role: the SSM agent", server, agent, "*"),
        case(
            "instance role: reads its secrets",
            server,
            ["ssm:GetParametersByPath", "ssm:GetParameter"],
            f"{parameter}/thermocline/app",
        ),
        case("instance role: decrypts them through SSM", server, ["kms:Decrypt"], key, via_ssm),
        case(
            "instance role: uploads and restores backups",
            server,
            ["s3:PutObject", "s3:GetObject"],
            f"{bucket}/backups/nightly/2026/12/thermocline-20261205-071500-nightly.sqlite3.gz",
        ),
        case("instance role: lists its backups", server, ["s3:ListBucket"], bucket),
        case(
            "instance role: no other parameters",
            server,
            ["ssm:GetParametersByPath", "ssm:GetParameter"],
            f"{parameter}/reef-sfm/secret",
            expect="denied",
        ),
        case(
            "instance role: no decrypting outside SSM",
            server,
            ["kms:Decrypt"],
            key,
            {"kms:ViaService": f"s3.{REGION}.amazonaws.com"},
            expect="denied",
        ),
        case(
            "instance role: no other buckets",
            server,
            ["s3:PutObject", "s3:GetObject"],
            "arn:aws:s3:::reef-sfm-data/anything",
            expect="denied",
        ),
        case(
            "instance role: can't delete a backup",
            server,
            ["s3:DeleteObject"],
            f"{bucket}/backups/x",
            expect="denied",
        ),
        case(
            "instance role: can't delete the bucket",
            server,
            ["s3:DeleteBucket"],
            bucket,
            expect="denied",
        ),
        case(
            "instance role: can't make users",
            server,
            ["iam:CreateUser"],
            f"arn:aws:iam::{ACCOUNT}:user/example",
            expect="denied",
        ),
        case(
            "instance role: can't launch instances",
            server,
            ["ec2:RunInstances"],
            instance,
            {"ec2:InstanceType": "t4g.micro"},
            expect="denied",
        ),
        case(
            "instance role: can't send commands",
            server,
            ["ssm:SendCommand"],
            w.arns[document_id],
            expect="denied",
        ),
        # GitHub's deploy role: scripts/deploy.sh.
        case(
            "deploy role: sends the deploy document",
            deploy,
            ["ssm:SendCommand"],
            w.arns[document_id],
        ),
        case(
            "deploy role: to a thermocline instance", deploy, ["ssm:SendCommand"], instance, tagged
        ),
        case(
            "deploy role: finds the instance and follows the command",
            deploy,
            ["ec2:DescribeInstances", "ssm:GetCommandInvocation", "ssm:ListCommandInvocations"],
            "*",
        ),
        case(
            "deploy role: no other document",
            deploy,
            ["ssm:SendCommand"],
            aws_document,
            expect="denied",
        ),
        case(
            "deploy role: no instance without the tag",
            deploy,
            ["ssm:SendCommand"],
            instance,
            {"ssm:resourceTag/Project": "reef-sfm"},
            expect="denied",
        ),
        case(
            "deploy role: no shell, secrets, backups or IAM",
            deploy,
            ["ssm:StartSession", "ssm:GetParameter", "s3:GetObject", "iam:CreateUser"],
            "*",
            expect="denied",
        ),
    ]


def operator_cases() -> list[Case]:
    """operator.json: what the first deploy asks of the operator role, and what it mustn't do."""
    parameter = f"arn:aws:ssm:{REGION}:{ACCOUNT}:parameter/thermocline/app/AISSTREAM_API_KEY"
    instance = f"arn:aws:ec2:{REGION}:{ACCOUNT}:instance/i-0example"
    stack = f"arn:aws:cloudformation:{REGION}:{ACCOUNT}:stack/thermocline-app/example"
    cdk_role = f"arn:aws:iam::{ACCOUNT}:role/cdk-thermo-deploy-role-{ACCOUNT}-{REGION}"
    # Named as CloudFormation names the app stack's bucket.
    bucket = f"arn:aws:s3:::{names.APP_STACK}-backups1a2b3c4d-example"

    def case(name, actions, resource, extra=None, expect="allowed"):
        return Case(
            name, ("operator.json",), tuple(actions), resource, ctx(extra or {}), None, expect
        )

    return [
        case("operator: becomes the CDK deploy role", ["sts:AssumeRole"], cdk_role),
        case(
            "operator: loads the app's secrets", ["ssm:PutParameter", "ssm:GetParameter"], parameter
        ),
        case(
            "operator: opens a shell on the thermocline instance",
            ["ssm:StartSession"],
            instance,
            {"ssm:resourceTag/Project": "thermocline"},
        ),
        case(
            "operator: with the standard shell document",
            ["ssm:StartSession"],
            f"arn:aws:ssm:{REGION}:{ACCOUNT}:document/SSM-SessionManagerRunShell",
        ),
        case("operator: reads the stacks", ["cloudformation:DescribeStacks"], stack),
        case(
            "operator: uploads a database for deploy/restore.sh",
            ["s3:PutObject"],
            f"{bucket}/restore/thermocline-20261205-120000-manual.sqlite3",
        ),
        case(
            "operator: no writing over the server's own backups",
            ["s3:PutObject"],
            f"{bucket}/backups/nightly/2026/12/thermocline-20261205-071500-nightly.sqlite3.gz",
            expect="denied",
        ),
        case(
            "operator: no reading or deleting what it uploaded",
            ["s3:GetObject", "s3:DeleteObject"],
            f"{bucket}/restore/thermocline-20261205-120000-manual.sqlite3",
            expect="denied",
        ),
        case(
            "operator: no uploading to another project's bucket",
            ["s3:PutObject"],
            "arn:aws:s3:::reef-sfm-data/restore/thermocline-20261205-120000-manual.sqlite3",
            expect="denied",
        ),
        case(
            "operator: no shell on other instances",
            ["ssm:StartSession"],
            instance,
            {"ssm:resourceTag/Project": "reef-sfm"},
            expect="denied",
        ),
        case(
            "operator: no other role",
            ["sts:AssumeRole"],
            f"arn:aws:iam::{ACCOUNT}:role/reef-sfm-admin",
            expect="denied",
        ),
        case(
            "operator: nothing on EC2, S3 or IAM directly",
            ["ec2:TerminateInstances", "s3:GetObject", "iam:AttachRolePolicy", "ssm:SendCommand"],
            "*",
            expect="denied",
        ),
    ]


def refusal_cases() -> list[Case]:
    """cfn-exec.json: what CloudFormation must not be able to do."""
    ec2 = f"arn:aws:ec2:{REGION}:{ACCOUNT}"
    role = f"arn:aws:iam::{ACCOUNT}:role/thermocline-app-ServerRole-EXAMPLE"
    zone = "arn:aws:route53:::hostedzone/Z0123456789EXAMPLE"
    names = "route53:ChangeResourceRecordSetsNormalizedRecordNames"

    def case(name, actions, resource, extra=None, region=REGION):
        entries = {"aws:RequestedRegion": region, **(extra or {})}
        context_ = tuple(
            sorted((k, (v,) if isinstance(v, str) else tuple(v)) for k, v in entries.items())
        )
        return Case(name, ("cfn-exec.json",), tuple(actions), resource, context_, None, "denied")

    boundary = {"iam:PermissionsBoundary": BOUNDARY_ARN}
    return [
        case(
            "cfn-exec: no instance type but t4g",
            ["ec2:RunInstances"],
            f"{ec2}:instance/i-0example",
            {"ec2:InstanceType": "m7g.large"},
        ),
        case(
            "cfn-exec: nothing regional outside us-east-1",
            ["ec2:CreateVpc", "s3:CreateBucket"],
            "*",
            region="us-west-2",
        ),
        *(
            case(
                f"cfn-exec: no changing or removing another project's {kind}",
                [action],
                f"{ec2}:{kind}/example",
                {"ec2:ResourceTag/Project": "reef-sfm"},
            )
            for kind, action in (
                ("instance", "ec2:TerminateInstances"),
                ("vpc", "ec2:DeleteVpc"),
                ("security-group", "ec2:DeleteSecurityGroup"),
            )
        ),
        case(
            "cfn-exec: no role without the boundary", ["iam:CreateRole", "iam:PutRolePolicy"], role
        ),
        case(
            "cfn-exec: no role with another boundary",
            ["iam:CreateRole"],
            role,
            {"iam:PermissionsBoundary": f"arn:aws:iam::{ACCOUNT}:policy/AdministratorAccess"},
        ),
        case(
            "cfn-exec: no role outside thermocline-*",
            ["iam:CreateRole", "iam:PutRolePolicy", "iam:DeleteRole"],
            f"arn:aws:iam::{ACCOUNT}:role/reef-sfm-admin",
            boundary,
        ),
        case(
            "cfn-exec: never removes a boundary",
            ["iam:DeleteRolePermissionsBoundary"],
            role,
            boundary,
        ),
        case(
            "cfn-exec: never edits or deletes a managed policy",
            ["iam:CreatePolicyVersion", "iam:DeletePolicy", "iam:SetDefaultPolicyVersion"],
            BOUNDARY_ARN,
        ),
        case(
            "cfn-exec: passes roles to EC2 only",
            ["iam:PassRole"],
            role,
            {"iam:PassedToService": "lambda.amazonaws.com"},
        ),
        case("cfn-exec: no users or access keys", ["iam:CreateUser", "iam:CreateAccessKey"], "*"),
        case(
            "cfn-exec: no DNS records outside thermocline.blue",
            ["route53:ChangeResourceRecordSets"],
            zone,
            {names: ("evil.example.com",)},
        ),
        case(
            "cfn-exec: no bucket outside thermocline-*",
            ["s3:CreateBucket", "s3:PutBucketPolicy"],
            "arn:aws:s3:::reef-sfm-data",
        ),
        case(
            "cfn-exec: no reading objects",
            ["s3:GetObject"],
            "arn:aws:s3:::thermocline-app-backups-example/backups/x",
        ),
        case(
            "cfn-exec: no document outside thermocline-*",
            ["ssm:CreateDocument", "ssm:UpdateDocument"],
            f"arn:aws:ssm:{REGION}:{ACCOUNT}:document/other",
        ),
        case("cfn-exec: no Lambda", ["lambda:CreateFunction"], "*"),
    ]


def cases(templates: dict[str, dict] | None = None) -> list[Case]:
    w = world(templates or synthesize())
    handlers = json.loads(HANDLERS_FILE.read_text())["types"]
    reference = json.loads(REFERENCE_FILE.read_text())
    return (
        handler_cases(w, handlers, reference) + role_cases(w) + operator_cases() + refusal_cases()
    )


def digest(all_cases: list[Case]) -> str:
    """What was asked, so a recorded run can be matched to the cases the code builds now."""
    canonical = json.dumps([asdict(c) for c in all_cases], sort_keys=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


def policy_digests() -> dict[str, str]:
    return {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(IAM.glob("*.json"))
        if path.name != RESULTS_FILE.name
    }


# --- Asking AWS ----------------------------------------------------------------------------


class AwsError(Exception):
    pass


def aws(*args: str) -> dict:
    done = subprocess.run(
        ["aws", *args, "--output", "json"], capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise AwsError(f"aws {' '.join(args[:2])} failed: {done.stderr.strip()}")
    return json.loads(done.stdout)


def record() -> None:
    """Write iam/handler-permissions.json from the CloudFormation registry, and
    iam/action-resources.json from AWS's service reference."""
    types = sorted(
        {
            res["Type"]
            for template in synthesize().values()
            for res in template["Resources"].values()
        }
    )
    recorded = {}
    for kind in types:
        described = aws(
            "cloudformation",
            "describe-type",
            "--region",
            REGION,
            "--type",
            "RESOURCE",
            "--type-name",
            kind,
        )
        handlers = json.loads(described["Schema"]).get("handlers", {})
        recorded[kind] = {
            name: sorted(set(h.get("permissions", []))) for name, h in sorted(handlers.items())
        }
        print(f"{kind}: {sum(len(v) for v in recorded[kind].values())} actions")
    HANDLERS_FILE.write_text(
        json.dumps(
            {
                "source": "aws cloudformation describe-type --type RESOURCE: Schema.handlers.*.permissions",
                "types": recorded,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )

    wanted = sorted(
        {a for handlers in recorded.values() for actions in handlers.values() for a in actions}
    )
    actions: dict[str, list[str] | None] = {}
    formats: dict[str, dict[str, str]] = {}
    for service in sorted({a.split(":")[0] for a in wanted}):
        url = SERVICE_REFERENCE.format(service=service)
        fetched = subprocess.run(
            ["curl", "-fsS", "--max-time", "60", url], capture_output=True, text=True, check=False
        )
        if fetched.returncode != 0:
            raise AwsError(f"could not read {url}: {fetched.stderr.strip()}")
        described = json.loads(fetched.stdout)
        by_name = {f"{service}:{a['Name']}": a for a in described["Actions"]}
        arn_formats = {r["Name"]: r["ARNFormats"][0] for r in described.get("Resources", [])}
        for action in (a for a in wanted if a.startswith(f"{service}:")):
            if action not in by_name:
                actions[action] = None  # the reference doesn't know it
                continue
            kinds = [r["Name"] for r in by_name[action].get("Resources", [])]
            actions[action] = kinds
            for kind in kinds:
                formats.setdefault(service, {})[kind] = arn_formats[kind]
        print(f"{service}: {sum(a.startswith(service + ':') for a in wanted)} actions")
    REFERENCE_FILE.write_text(
        json.dumps(
            {
                "source": SERVICE_REFERENCE + ": Actions[].Resources and Resources[].ARNFormats",
                "actions": actions,
                "arn_formats": formats,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )


def simulate(case: Case) -> list[dict]:
    """A row per action with the simulator's decision. The simulator refuses a call that mixes
    actions on different kinds of resource, so such a case is asked one action at a time; an
    action it can't evaluate at all becomes a row with the decision "error"."""
    try:
        return ask(case, case.actions)
    except AwsError as err:
        if len(case.actions) == 1 or "require different authorization information" not in str(err):
            raise
    rows = []
    for action in case.actions:
        try:
            rows += ask(case, (action,))
        except AwsError as err:
            rows.append(
                {
                    "case": case.name,
                    "action": action,
                    "resource": case.resource,
                    "decision": "error",
                    "aws": str(err)[-300:],
                    "expected": case.expect,
                    "missing_context": [],
                }
            )
    return rows


def controls(case: Case) -> list[dict]:
    """The same question asked of a policy that allows everything: it must be allowed, or the
    refusal the case expects says nothing about the policy under test."""
    control = Case(
        f"{case.name} [control]", (ALLOW_EVERYTHING,), case.actions, case.resource, case.context
    )
    return simulate(control)


def ask(case: Case, actions: tuple[str, ...]) -> list[dict]:
    """One simulator call."""

    def document(policy: str) -> str:
        return policy if policy.lstrip().startswith("{") else (IAM / policy).read_text()

    request = {
        "PolicyInputList": [document(p) for p in case.policies],
        "ActionNames": list(actions),
        "ResourceArns": [case.resource],
        "ContextEntries": [
            {
                "ContextKeyName": key,
                "ContextKeyValues": list(values),
                "ContextKeyType": "stringList" if "NormalizedRecordNames" in key else "string",
            }
            for key, values in case.context
        ],
    }
    if case.boundary:
        request["PermissionsBoundaryPolicyInputList"] = [(IAM / case.boundary).read_text()]
    with tempfile.NamedTemporaryFile("w", suffix=".json") as handle:
        json.dump(request, handle)
        handle.flush()
        answer = aws("iam", "simulate-custom-policy", "--cli-input-json", f"file://{handle.name}")
    rows = []
    for result in answer["EvaluationResults"]:
        decision = "allowed" if result["EvalDecision"] == "allowed" else "denied"
        rows.append(
            {
                "case": case.name,
                "action": result["EvalActionName"],
                "resource": case.resource,
                "decision": decision,
                "aws": result["EvalDecision"],
                "expected": case.expect,
                "missing_context": result.get("MissingContextValues", []),
            }
        )
    return rows


def run() -> int:
    all_cases = cases()
    rows = []
    for index, case in enumerate(all_cases, 1):
        rows += simulate(case)
        if case.expect == "denied":
            rows += controls(case)
        if sys.stderr.isatty():
            print(f"\r{index}/{len(all_cases)} cases", end="", file=sys.stderr)
    wrong = [row for row in rows if row["decision"] != row["expected"]]
    explained = {
        kind: {pattern: reason for pattern, reason in sorted(patterns.items())}
        for kind, patterns in sorted(NOT_USED.items())
    }
    RESULTS_FILE.write_text(
        json.dumps(
            {
                "what": "AWS policy simulator answers for infra/iam/ (thermocline_infra/iam_simulation.py)",
                "cases_digest": digest(all_cases),
                "policies": policy_digests(),
                "summary": {
                    "cases": len(all_cases),
                    "checks": len(rows),
                    "allowed_as_expected": sum(
                        r["decision"] == r["expected"] == "allowed" for r in rows
                    ),
                    "denied_as_expected": sum(
                        r["decision"] == r["expected"] == "denied" for r in rows
                    ),
                    "wrong": len(wrong),
                },
                "wrong": wrong,
                "not_simulated": explained,
            },
            indent=2,
        )
        + "\n"
    )
    for row in wrong:
        print(
            f"WRONG  {row['case']}: {row['action']} on {row['resource']} is {row['aws']}, expected {row['expected']}"
        )
    summary = f"{len(rows)} checks in {len(all_cases)} cases: {len(wrong)} wrong"
    print(summary)
    return 1 if wrong else 0


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        if command == "record":
            record()
        elif command == "run":
            sys.exit(run())
        else:
            sys.exit(__doc__)
    except AwsError as err:
        sys.exit(str(err))
