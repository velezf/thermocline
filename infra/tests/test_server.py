"""thermocline-app: the network, the instance, backups, DNS and the deploy document (ADR 0054)."""

from __future__ import annotations

import re

from conftest import AMI_ID, ZONE_ID
from helpers import actions, as_list, flat, only, resources, role_statements

IMAGE = "ghcr.io/velezf/thermocline"


# --- Network -------------------------------------------------------------------------------


def test_public_subnets_only_no_nat_gateway_and_no_interface_endpoints(srv):
    """A NAT gateway is about $33 a month; interface endpoints $7 each (ADR 0054)."""
    assert resources(srv, "AWS::EC2::NatGateway") == {}
    assert resources(srv, "AWS::EC2::VPCEndpoint") == {}
    subnets = resources(srv, "AWS::EC2::Subnet")
    assert subnets
    assert all(s["Properties"]["MapPublicIpOnLaunch"] is True for s in subnets.values())
    igw_id, _ = only(srv, "AWS::EC2::InternetGateway")
    routes = resources(srv, "AWS::EC2::Route").values()
    assert routes and all(
        r["Properties"] == r["Properties"] | {"DestinationCidrBlock": "0.0.0.0/0"}
        and r["Properties"]["GatewayId"] == {"Ref": igw_id}
        for r in routes
    )


def ingress_rules(srv) -> list[dict]:
    rules = []
    for sg in resources(srv, "AWS::EC2::SecurityGroup").values():
        rules += sg["Properties"].get("SecurityGroupIngress", [])
    rules += [r["Properties"] for r in resources(srv, "AWS::EC2::SecurityGroupIngress").values()]
    return rules


def test_only_ports_80_and_443_are_open_and_no_ssh(srv):
    """A shell is reached through Session Manager; Caddy needs 80 for Let's Encrypt."""
    rules = ingress_rules(srv)
    assert sorted((r["IpProtocol"], r["FromPort"], r["ToPort"]) for r in rules) == [
        ("tcp", 80, 80),
        ("tcp", 443, 443),
    ]
    assert all(r["CidrIp"] == "0.0.0.0/0" for r in rules)


# --- Instance ------------------------------------------------------------------------------


def test_the_instance_type_is_a_parameter_limited_to_t4g_and_defaulting_to_micro(srv):
    param = srv.to_json()["Parameters"]["InstanceType"]
    assert param["Default"] == "t4g.micro"
    pattern = param["AllowedPattern"]
    assert re.fullmatch(pattern, "t4g.small")
    assert not re.fullmatch(pattern, "m7g.large")
    assert not re.fullmatch(pattern, "t4g.micro; m7g.large")
    _, instance = only(srv, "AWS::EC2::Instance")
    assert instance["Properties"]["InstanceType"] == {"Ref": "InstanceType"}


def test_the_ami_is_pinned_so_a_new_release_never_replaces_the_instance(srv):
    _, instance = only(srv, "AWS::EC2::Instance")
    assert instance["Properties"]["ImageId"] == AMI_ID
    for param in srv.to_json()["Parameters"].values():
        assert "AWS::EC2::Image::Id" not in param["Type"], "the AMI must not be looked up"


def test_the_instance_and_its_database_disk_outlive_the_stack(srv):
    """Kept when the stack is deleted or would replace it. Not kept when the stack's own first
    creation fails and rolls back: plain Retain would leave a running instance that neither
    CloudFormation nor the operator role could remove (RetainExceptOnCreate)."""
    _, instance = only(srv, "AWS::EC2::Instance")
    assert instance["DeletionPolicy"] == "RetainExceptOnCreate"
    assert instance["UpdateReplacePolicy"] == "Retain"
    (device,) = instance["Properties"]["BlockDeviceMappings"]
    ebs = device["Ebs"]
    assert (ebs["VolumeSize"], ebs["VolumeType"], ebs["Encrypted"]) == (16, "gp3", True)
    assert ebs["DeleteOnTermination"] is False
    assert instance["Properties"]["PropagateTagsToVolumeOnCreation"] is True


def metadata_options(srv) -> dict:
    _, instance = only(srv, "AWS::EC2::Instance")
    props = instance["Properties"]
    if "MetadataOptions" in props:
        return props["MetadataOptions"]
    template_id = props["LaunchTemplate"]["LaunchTemplateName"]["Ref"]  # pragma: no cover
    return srv.to_json()["Resources"][template_id]["Properties"]["LaunchTemplateData"][
        "MetadataOptions"
    ]


def test_instance_metadata_needs_a_session_token(srv):
    """IMDSv2 only: a request forwarded through the app can't read the instance's role."""
    assert metadata_options(srv)["HttpTokens"] == "required"


def test_standard_cpu_credits_so_bursting_never_bills_extra(srv):
    _, instance = only(srv, "AWS::EC2::Instance")
    assert instance["Properties"]["CreditSpecification"] == {"CPUCredits": "standard"}


def test_an_elastic_ip_stays_on_the_instance(srv):
    instance_id, _ = only(srv, "AWS::EC2::Instance")
    _, eip = only(srv, "AWS::EC2::EIP")
    assert eip["Properties"]["Domain"] == "vpc"
    assert eip["Properties"]["InstanceId"] == {"Ref": instance_id}


def user_data(srv) -> str:
    _, instance = only(srv, "AWS::EC2::Instance")
    return flat(instance["Properties"]["UserData"])


def test_first_boot_installs_docker_and_swap_and_records_the_backup_bucket(srv):
    bucket_id, _ = only(srv, "AWS::S3::Bucket")
    script = user_data(srv)
    assert script.startswith("#!/bin/bash")
    assert "set -euo pipefail" in script
    assert "dnf install -y docker" in script
    assert "swapon" in script
    assert f"BACKUP_BUCKET=${{{bucket_id}}}" in script
    # The database's folder, owned by the image's unprivileged user (Dockerfile, uid 10001).
    assert "/var/lib/thermocline" in script and "10001" in script


# --- Backups -------------------------------------------------------------------------------


def test_backups_go_to_a_private_versioned_bucket_that_keeps_35_days(srv):
    _, bucket = only(srv, "AWS::S3::Bucket")
    props = bucket["Properties"]
    # Kept on delete and replace; removed (still empty) if the stack's first creation fails.
    assert bucket["DeletionPolicy"] == "RetainExceptOnCreate"
    assert bucket["UpdateReplacePolicy"] == "Retain"
    assert props["VersioningConfiguration"] == {"Status": "Enabled"}
    assert props["PublicAccessBlockConfiguration"] == {
        "BlockPublicAcls": True,
        "BlockPublicPolicy": True,
        "IgnorePublicAcls": True,
        "RestrictPublicBuckets": True,
    }
    assert props["BucketEncryption"]
    (rule,) = props["LifecycleConfiguration"]["Rules"]
    assert rule["Status"] == "Enabled"
    assert rule["ExpirationInDays"] == 35
    assert rule["NoncurrentVersionExpiration"] == {"NoncurrentDays": 35}
    assert rule["AbortIncompleteMultipartUpload"] == {"DaysAfterInitiation": 1}


def test_the_backup_bucket_refuses_plain_http(srv):
    _, policy = only(srv, "AWS::S3::BucketPolicy")
    denies = [
        s
        for s in policy["Properties"]["PolicyDocument"]["Statement"]
        if s["Effect"] == "Deny"
        and s.get("Condition") == {"Bool": {"aws:SecureTransport": "false"}}
    ]
    assert denies


# --- The instance's role -------------------------------------------------------------------


def instance_role(srv) -> str:
    _, profile = only(srv, "AWS::IAM::InstanceProfile")
    (role,) = profile["Properties"]["Roles"]
    return role["Ref"]


def test_the_instance_reads_thermocline_secrets_and_writes_only_its_backup_bucket(srv):
    bucket_id, _ = only(srv, "AWS::S3::Bucket")
    statements = role_statements(srv, instance_role(srv))
    for stmt in statements:
        assert stmt["Effect"] == "Allow"
        acts = as_list(stmt["Action"])
        res = [flat(r) for r in as_list(stmt["Resource"])]
        if any(a.startswith("s3:") for a in acts):
            assert set(acts) <= {"s3:PutObject", "s3:GetObject", "s3:ListBucket"}
            assert set(res) <= {f"${{{bucket_id}.Arn}}", f"${{{bucket_id}.Arn}}/*"}
        if any(a.startswith("ssm:GetParameter") for a in acts):
            assert res == [
                "arn:${AWS::Partition}:ssm:us-east-1:${AWS::AccountId}:parameter/thermocline/*"
            ]
        if "kms:Decrypt" in acts:
            assert stmt["Condition"] == {
                "StringEquals": {"kms:ViaService": "ssm.us-east-1.amazonaws.com"}
            }
    acts = actions(statements)
    assert {"s3:PutObject", "ssm:GetParametersByPath", "ssmmessages:OpenDataChannel"} <= acts
    assert not {a for a in acts if a.startswith(("iam:", "sts:", "ec2:"))}
    assert "ssm:SendCommand" not in acts


# --- DNS -----------------------------------------------------------------------------------


def records(srv, kind: str) -> dict[str, dict]:
    """The stack's DNS records of one type, by name."""
    return {
        r["Properties"]["Name"]: r["Properties"]
        for r in resources(srv, "AWS::Route53::RecordSet").values()
        if r["Properties"]["Type"] == kind
    }


def test_thermocline_blue_and_www_point_at_the_elastic_ip_in_the_given_zone(srv):
    eip_id, _ = only(srv, "AWS::EC2::EIP")
    addresses = records(srv, "A")
    assert sorted(addresses) == ["thermocline.blue.", "www.thermocline.blue."]
    for props in addresses.values():
        assert props["HostedZoneId"] == ZONE_ID
        assert props["ResourceRecords"] == [{"Ref": eip_id}]


def test_only_let_s_encrypt_may_issue_certificates_for_the_domain(srv):
    """Caddy gets its certificates there (deploy/Caddyfile). A CAA record at the apex also
    covers www and every other name under it."""
    caa = records(srv, "CAA")
    assert list(caa) == ["thermocline.blue."]
    assert caa["thermocline.blue."]["ResourceRecords"] == ['0 issue "letsencrypt.org"']
    assert caa["thermocline.blue."]["HostedZoneId"] == ZONE_ID


def test_the_domain_says_it_sends_no_mail(srv):
    """Nothing here sends mail, so a message claiming to be from the domain is forged: SPF
    lists no senders and DMARC asks receivers to reject."""
    txt = records(srv, "TXT")
    assert sorted(txt) == ["_dmarc.thermocline.blue.", "thermocline.blue."]
    assert txt["thermocline.blue."]["ResourceRecords"] == ['"v=spf1 -all"']
    (dmarc,) = txt["_dmarc.thermocline.blue."]["ResourceRecords"]
    assert dmarc.startswith('"v=DMARC1; p=reject')
    assert all(props["HostedZoneId"] == ZONE_ID for props in txt.values())


def test_every_record_is_under_the_domain_cfn_exec_allows(srv):
    """cfn-exec lets CloudFormation change only thermocline.blue and names under it."""
    for r in resources(srv, "AWS::Route53::RecordSet").values():
        name = r["Properties"]["Name"]
        assert name == "thermocline.blue." or name.endswith(".thermocline.blue."), name


# --- The deploy document -------------------------------------------------------------------


def deploy_document(srv) -> dict:
    _, document = only(srv, "AWS::SSM::Document")
    return document["Properties"]


def test_the_deploy_document_is_named_for_cfn_exec_and_updates_in_place(srv):
    props = deploy_document(srv)
    assert props["Name"] == "thermocline-deploy"
    assert props["DocumentType"] == "Command"
    # A named document can only change as a new version; otherwise CloudFormation replaces it.
    assert props["UpdateMethod"] == "NewVersion"


def test_the_deploy_document_takes_only_an_image_digest(srv):
    content = deploy_document(srv)["Content"]
    assert set(content["parameters"]) == {"digest"}
    pattern = content["parameters"]["digest"]["allowedPattern"]
    assert re.fullmatch(pattern, "sha256:" + "0123456789abcdef" * 4)
    for bad in ("latest", "sha256:abc", "sha256:" + "a" * 64 + "; reboot", "sha256:" + "A" * 64):
        assert not re.fullmatch(pattern, bad), bad


def test_the_deploy_document_pulls_the_image_by_digest_and_runs_its_installer(srv):
    """The deploy scripts live in the image, so they version with it (RESUME, feat/infra)."""
    (step,) = deploy_document(srv)["Content"]["mainSteps"]
    assert step["action"] == "aws:runShellScript"
    script = "\n".join(step["inputs"]["runCommand"])
    assert script.startswith("set -euo pipefail")
    assert f"{IMAGE}@{{{{ digest }}}}" in script
    assert "docker pull" in script
    assert "install.sh" in script


def test_security_group_descriptions_use_only_characters_ec2_accepts(srv):
    """EC2 refuses a group or rule description with, say, an apostrophe; only the deploy shows
    it (the first one stopped here, 2026-12-05). The set is from EC2's own error message."""
    allowed = re.compile(r"[a-zA-Z0-9. _\-:/()#,@\[\]+=&;{}!$*]{1,255}")
    for logical_id, group in resources(srv, "AWS::EC2::SecurityGroup").items():
        props = group["Properties"]
        described = [props["GroupDescription"]]
        for rule in props.get("SecurityGroupIngress", []) + props.get("SecurityGroupEgress", []):
            described.append(rule["Description"])
        for text in described:
            assert allowed.fullmatch(text), f"{logical_id}: {text!r}"


def test_containers_cannot_reach_the_instance_role_s_credentials(srv):
    """A metadata answer may travel one hop: to the host's own processes (the SSM agent,
    deploy/backup.sh, deploy/load-secrets.sh), not on into a container. Amazon Linux 2023's
    default is 2, which the first deploy showed (2026-12-05)."""
    assert metadata_options(srv)["HttpPutResponseHopLimit"] == 1
