"""thermocline-app: the network, the instance, its backups bucket, DNS and the deploy document.

One t4g instance in a public subnet, with no NAT gateway, load balancer or interface
endpoints (ADR 0054). The app and Caddy run on it as Docker containers under systemd; what
they are and how they start ships in the image (``deploy/``), installed by the deploy
document, so this stack changes only when the machine around them does.
"""

from __future__ import annotations

import json
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_iam as iam
from aws_cdk import aws_route53 as route53
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_ssm as ssm
from constructs import Construct

from . import names
from .settings import Settings

INFRA = Path(__file__).resolve().parents[1]
FIRST_BOOT = INFRA / "server" / "first-boot.sh"
BOUNDARY = INFRA / "iam" / "boundary.json"

# The secrets the app reads at start: SecureStrings under this path (docs/aws-setup.md).
# Under /thermocline/, the only path the boundary lets a role read.
SECRETS_PATH = "/thermocline/app"

# What the deploy document runs: pull the image by digest, unpack its deploy/ folder, and hand
# over to the installer there. The digest parameter's pattern keeps it a digest and nothing else.
DEPLOY_COMMANDS = [
    "set -euo pipefail",
    f'image="{names.IMAGE}@{{{{ digest }}}}"',
    'docker pull "$image"',
    'release="/opt/thermocline/releases/{{ digest }}"',
    'rm -rf "$release"',
    'install -d -m 755 "$release"',
    'docker run --rm --entrypoint tar "$image" -C /app/deploy -cf - . | tar -xf - -C "$release"',
    'exec bash "$release/install.sh" "{{ digest }}"',
]


def boundary_actions(sid: str) -> list[str]:
    """The actions one statement of ``thermocline-boundary`` allows: its authority is the file."""
    for statement in json.loads(BOUNDARY.read_text())["Statement"]:
        if statement.get("Sid") == sid:
            return statement["Action"]
    raise KeyError(f"no statement {sid!r} in {BOUNDARY}")


class AppStack(cdk.Stack):
    def __init__(self, scope: Construct, settings: Settings, **kwargs) -> None:
        super().__init__(scope, names.APP_STACK, **kwargs)

        instance_type = cdk.CfnParameter(
            self,
            "InstanceType",
            type="String",
            default="t4g.micro",
            # cfn-exec lets CloudFormation launch t4g types only.
            allowed_pattern=r"t4g\.[a-z0-9]+",
            description="Resized after measuring the real load (ADR 0054)",
        )

        vpc = ec2.Vpc(
            self,
            "Vpc",
            ip_addresses=ec2.IpAddresses.cidr("10.42.0.0/16"),
            max_azs=1,
            nat_gateways=0,
            subnet_configuration=[
                ec2.SubnetConfiguration(
                    name="public", subnet_type=ec2.SubnetType.PUBLIC, cidr_mask=24
                )
            ],
            # True would add a custom resource backed by a Lambda, which cfn-exec doesn't allow.
            restrict_default_security_group=False,
        )

        web = ec2.SecurityGroup(
            self,
            "Web",
            vpc=vpc,
            description="HTTP and HTTPS to Caddy; no SSH (Session Manager instead)",
            allow_all_outbound=True,
        )
        # EC2 takes few characters in a description: no apostrophe (test_server.py has the set).
        web.add_ingress_rule(
            ec2.Peer.any_ipv4(), ec2.Port.tcp(80), "HTTP: certificate challenges, redirect to HTTPS"
        )
        web.add_ingress_rule(ec2.Peer.any_ipv4(), ec2.Port.tcp(443), "HTTPS")

        self.backups = s3.Bucket(
            self,
            "Backups",
            versioned=True,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            lifecycle_rules=[
                s3.LifecycleRule(
                    expiration=cdk.Duration.days(35),
                    noncurrent_version_expiration=cdk.Duration.days(35),
                    abort_incomplete_multipart_upload_after=cdk.Duration.days(1),
                )
            ],
            # Kept on delete and replace; removed if the stack's first creation fails, when
            # plain RETAIN would leave it behind with nothing able to delete it.
            removal_policy=cdk.RemovalPolicy.RETAIN_ON_UPDATE_OR_DELETE,
        )

        role = self._instance_role()

        user_data = ec2.UserData.for_linux()
        user_data.add_commands(
            "set -euo pipefail",
            "install -d -m 755 /etc/thermocline",
            "cat >/etc/thermocline/infra.env <<EOF",
            f"BACKUP_BUCKET={self.backups.bucket_name}",
            f"AWS_REGION={names.REGION}",
            f"SECRETS_PATH={SECRETS_PATH}",
            "EOF",
            FIRST_BOOT.read_text(),
        )

        self.instance = ec2.Instance(
            self,
            "Server",
            instance_name=names.PROJECT,
            vpc=vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PUBLIC),
            instance_type=ec2.InstanceType(instance_type.value_as_string),
            # Pinned in cdk.json: a new AMI would replace the instance, and its disk holds the
            # database.
            machine_image=ec2.MachineImage.generic_linux({names.REGION: settings.ami_id}),
            security_group=web,
            role=role,
            user_data=user_data,
            http_tokens=ec2.HttpTokens.REQUIRED,
            # One hop: the host's own processes get the role's credentials, containers don't
            # (the AMI's default is 2).
            http_put_response_hop_limit=1,
            propagate_tags_to_volume_on_creation=True,
            block_devices=[
                ec2.BlockDevice(
                    device_name="/dev/xvda",
                    volume=ec2.BlockDeviceVolume.ebs(
                        16,
                        volume_type=ec2.EbsDeviceVolumeType.GP3,
                        encrypted=True,
                        delete_on_termination=False,
                    ),
                )
            ],
        )
        self.instance.apply_removal_policy(cdk.RemovalPolicy.RETAIN_ON_UPDATE_OR_DELETE)
        # Standard credits, so a busy spell slows down rather than bills extra. Set on the L1:
        # the L2 checks the type is burstable, which a parameter can't show (the pattern does).
        cfn_instance = self.instance.node.default_child
        assert isinstance(cfn_instance, ec2.CfnInstance)
        cfn_instance.credit_specification = ec2.CfnInstance.CreditSpecificationProperty(
            cpu_credits="standard"
        )

        address = ec2.CfnEIP(self, "Address", domain="vpc", instance_id=self.instance.instance_id)

        zone = route53.HostedZone.from_hosted_zone_attributes(
            self, "Zone", hosted_zone_id=settings.hosted_zone_id, zone_name=names.DOMAIN
        )
        for logical_id, record_name in (("Apex", None), ("Www", "www")):
            route53.ARecord(
                self,
                logical_id,
                zone=zone,
                record_name=record_name,
                target=route53.RecordTarget.from_ip_addresses(address.ref),
                ttl=cdk.Duration.minutes(5),
            )
        # Only Let's Encrypt, where Caddy gets its certificates, may issue for the domain and
        # the names under it (ADR 0061).
        route53.CaaRecord(
            self,
            "Caa",
            zone=zone,
            values=[
                route53.CaaRecordValue(flag=0, tag=route53.CaaTag.ISSUE, value="letsencrypt.org")
            ],
            ttl=cdk.Duration.hours(1),
        )
        # The domain sends no mail: SPF lists no senders, DMARC asks receivers to reject.
        route53.TxtRecord(self, "Spf", zone=zone, values=["v=spf1 -all"], ttl=cdk.Duration.hours(1))
        route53.TxtRecord(
            self,
            "Dmarc",
            zone=zone,
            record_name="_dmarc",
            values=["v=DMARC1; p=reject; adkim=s; aspf=s"],
            ttl=cdk.Duration.hours(1),
        )

        ssm.CfnDocument(
            self,
            "DeployDocument",
            name=names.DEPLOY_DOCUMENT,
            document_type="Command",
            document_format="JSON",
            update_method="NewVersion",
            content={
                "schemaVersion": "2.2",
                "description": "Deploy a thermocline image by digest (ADR 0054)",
                "parameters": {
                    "digest": {
                        "type": "String",
                        "description": "The image's digest, sha256:<64 hex digits>",
                        "allowedPattern": "^sha256:[0-9a-f]{64}$",
                    }
                },
                "mainSteps": [
                    {
                        "action": "aws:runShellScript",
                        "name": "deploy",
                        "inputs": {"timeoutSeconds": "1200", "runCommand": DEPLOY_COMMANDS},
                    }
                ],
            },
        )

        cdk.CfnOutput(self, "BackupBucket", value=self.backups.bucket_name)
        cdk.CfnOutput(self, "InstanceId", value=self.instance.instance_id)
        cdk.CfnOutput(self, "PublicIp", value=address.ref)

    def _instance_role(self) -> iam.Role:
        role = iam.Role(
            self,
            "ServerRole",
            description="thermocline's instance: Session Manager, its secrets, its backups",
            assumed_by=iam.ServicePrincipal("ec2.amazonaws.com"),
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid="SessionManagerAgent",
                actions=boundary_actions("SessionManagerAgent"),
                resources=["*"],
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid="ReadThermoclineSecrets",
                actions=["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"],
                resources=[
                    self.format_arn(
                        service="ssm", resource="parameter", resource_name="thermocline/*"
                    )
                ],
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid="DecryptThoseSecretsThroughSsmOnly",
                actions=["kms:Decrypt"],
                resources=["*"],
                conditions={
                    "StringEquals": {"kms:ViaService": f"ssm.{names.REGION}.amazonaws.com"}
                },
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid="WriteAndRestoreBackups",
                actions=["s3:PutObject", "s3:GetObject"],
                resources=[self.backups.arn_for_objects("*")],
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                sid="ListBackups",
                actions=["s3:ListBucket"],
                resources=[self.backups.bucket_arn],
            )
        )
        return role
