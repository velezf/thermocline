# IAM for thermocline: least privilege, layer by layer

These policies put thermocline in Frank's existing AWS account with the least access each
part needs (ADR 0054). The console steps that create them are in `docs/aws-setup.md`.

**Each file pastes as it is.** Open it (`code infra/iam/<file>`, or on GitHub with **Raw**),
select all, copy, and paste it into the IAM console's JSON editor.

There are no placeholders: account numbers are `*`, as in mcfrs-dispatch-transcribe's
bake-off policy. The account number never appears in this public repo. A wildcard account
can't reach another account's resources unless that account grants access, so the
wildcard widens nothing in practice.

## Who can do what

```
thermocline-deployer (IAM user, access key, MFA device)
  └─ may only assume, with MFA ─> thermocline-operator (role, 1-hour sessions)
        ├─ assumes ─> cdk-thermo-* roles (made by `cdk bootstrap`)
        │     └─ deploy role hands CloudFormation ─> cdk-thermo-cfn-exec-role
        │           └─ limited by thermocline-cfn-exec
        │                 └─ every role it creates carries thermocline-boundary
        ├─ /thermocline/* parameters (the app's secrets)
        ├─ a shell on the instance tagged Project=thermocline
        ├─ upload under restore/ in the app stack's bucket
        └─ read: thermocline stacks, budget, costs
```

| File | IAM policy name | Attached to | Allows |
|---|---|---|---|
| `boundary.json` | `thermocline-boundary` | every role the stacks create (permissions boundary) | the most any of those roles can ever do (see below) |
| `cfn-exec.json` | `thermocline-cfn-exec` | CloudFormation's execution role, set at bootstrap | what the stacks may build (see below) |
| `operator.json` | `thermocline-operator` | the role `thermocline-operator` | assume the `cdk-thermo-*` roles; manage `/thermocline/*` parameters; Session Manager shell on the tagged instance; upload a database under `restore/` in the app stack's bucket (`deploy/restore.sh`); read the thermocline stacks, budget and costs |
| `bootstrap.json` | `thermocline-bootstrap` | the operator role, **only while bootstrapping** | create (or delete, after a failed first try) the `CDKToolkit-thermocline` stack: its bucket, empty image repository, `cdk-thermo-*` roles and version parameter; attach to those roles only `thermocline-cfn-exec` and AWS's `ReadOnlyAccess` (lookup role) and `AWSCloudFormationReadOnlyAccess` (deploy role) |
| `deployer-user.json` | `thermocline-deployer` | the user `thermocline-deployer` | assume `thermocline-operator`, only with MFA; nothing else |

**The operator role's trust** is not a file. The console makes it: Create role →
**AWS account** → **This account** → tick **Require MFA**. Only principals this account
lets assume the role can use it, and of those only the deployer user has that permission
(`deployer-user.json`).

### What `thermocline-cfn-exec` lets CloudFormation build

- **Region.** Regional services in us-east-1 only; IAM, Budgets, Cost Explorer and
  Route 53 are global.
- **Network.** The VPC pieces, the security group, the Elastic IP, and launch templates.
- **Instances.** `t4g` types only. EC2 resources may be changed or deleted only if
  tagged `Project=thermocline`.
- **IAM roles.**
  - Only names starting `thermocline-`, and only carrying `thermocline-boundary`.
  - It can never remove a boundary, or edit or delete a policy.
  - It may pass those roles to EC2 only.
- **GitHub Actions.** The GitHub Actions OIDC provider.
- **Other resources.**
  - S3 buckets named `thermocline-*`;
  - SSM documents named `thermocline-*`;
  - DNS records under `thermocline.blue` only;
  - budgets named `thermocline-*`;
  - cost anomaly monitors.
- **Reads its handlers make.** Describing EC2 resources; listing Systems Manager
  associations (the instance handler looks for them); the bucket's settings and tags, never
  its objects; the account's hosted zone names and records.

### What `thermocline-boundary` caps every created role at

- run the SSM agent (Session Manager and Run Command);
- read `/thermocline/*` parameters, decrypting them through SSM only;
- read and write objects in `thermocline-*` buckets (backups);
- send the `thermocline-*` deploy document, and follow its result.

So neither the instance role nor the GitHub deploy role can reach IAM, reef-sfm's
resources, or anything else in the account, whatever their own policies say.

## Bootstrap command

Run once (the infra stream runs it with Frank), with `thermocline-bootstrap` attached to the
operator role. Detach it afterwards.

```
ACCOUNT_ID=$(aws sts get-caller-identity --profile thermocline --query Account --output text)
cdk bootstrap "aws://$ACCOUNT_ID/us-east-1" --profile thermocline \
  --qualifier thermo \
  --toolkit-stack-name CDKToolkit-thermocline \
  --bootstrap-kms-key-id AWS_MANAGED_KEY \
  --cloudformation-execution-policies "arn:aws:iam::$ACCOUNT_ID:policy/thermocline-cfn-exec"
```

The CDK app then uses the same qualifier (`@aws-cdk/core:bootstrapQualifier`). It applies
`thermocline-boundary` to its roles with `@aws-cdk/core:permissionsBoundary`.
`--custom-permissions-boundary` is not used: it would put the boundary on CloudFormation's
own role and stop it building anything.

## Checks

- **Simulated before the first deploy** with AWS's policy simulator
  (`infra/thermocline_infra/iam_simulation.py`; the answers are in `simulation.json`).
  - **What is asked.**
    - `cfn-exec.json`: every action CloudFormation's handlers list for the resources in the
      synthesized stacks (`handler-permissions.json`), each on the kind of resource it takes
      (`action-resources.json`).
    - The instance role and GitHub's deploy role: their own statements, capped by
      `boundary.json`.
    - `operator.json`: what the first deploy and a restore need of the operator.
    - What each of them must be refused. Every refusal is also asked of a policy that allows
      everything, so it is known to come from the policy.
  - **2026-12-05: 505 checks, none wrong,** after four additions to `cfn-exec.json` that the
    first run showed missing:
    - `ec2:ModifyInstanceCreditSpecification` and `ec2:ModifyInstanceMetadataOptions`, on
      tagged instances;
    - `ssm:ListAssociations` and `ssm:DescribeAssociation`;
    - on `thermocline-*` buckets: `s3:ListBucket`, `s3:TagResource`,
      `s3:ListTagsForResource`, and `s3:Get*Configuration` in place of two named ones;
    - `route53:ListHostedZones`.

    The statement for AWS's public AMI parameters went: the AMI is pinned and no handler
    reads them.
  - **2026-12-05, again: 514 checks, none wrong,** with the operator's upload under
    `restore/` and three refusals around it (the server's own backups, reading or deleting
    the upload, another project's bucket).
  - **2026-12-05, a third time: 568 checks, none wrong,** with the CAA, SPF and DMARC
    records the app stack gained (ADR 0061). No policy changed: `cfn-exec.json` already
    allowed any record under the domain. Run once more that day when the budget's name
    gained a digest of its alerts: the same 568, none wrong.
  - **Run it again after changing a policy here or the stacks** (`infra/tests/` fails until
    you do): `cd infra && uv run python -m thermocline_infra.iam_simulation run`, with
    credentials that may simulate (the CDK lookup role).
  - **What it can't show.** The simulator judges policies, not CloudFormation: a handler may
    call something it doesn't list, or skip something it does. Handler actions the stacks
    never cause are named, with reasons, in `NOT_USED` in the script.
- **First deploy, 2026-12-05:** both stacks were created, the instance was updated in place
  and a failed attempt was rolled back, with no AccessDenied from any resource handler.
  - **One refusal the simulation could not see.** CDK's `BootstrapVersion` template
    parameter is read from Parameter Store by CloudFormation itself, as `cfn-exec`, which
    may read no parameters. The templates no longer carry it (ADR 0060); the CDK CLI makes
    the same check as the deploy role.
  - **The two handler actions marked unverified were not needed:**
    `billing:GetBillingViewData` and `ec2:ReplaceRouteTableAssociation`.
- **The IAM console checks a policy as you paste it** (IAM Access Analyzer policy
  validation). Report any warning it shows.
- **These files were written before the stacks exist.** A first bootstrap or deploy may stop
  on an AccessDenied naming a missing action. That gets a reviewed change here, never a
  broader wildcard.
- **Linted with parliament on 2026-12-03:** no critical or high findings. Details are in
  ADR 0054's Evidence.
- **First bootstrap, 2026-12-05** (template version 34, CDK CLI 2.1149.0): stopped on
  `iam:AttachRolePolicy` for the deploy role, which the template gives AWS's
  `AWSCloudFormationReadOnlyAccess`. `bootstrap.json` now allows attaching that policy, and
  `cloudformation:DeleteStack` on `CDKToolkit-thermocline`, which the CDK CLI needs to clear
  a stack left in `ROLLBACK_COMPLETE` before trying again. The rollback kept the assets
  bucket (the template retains it); it was empty and was deleted before the retry.
