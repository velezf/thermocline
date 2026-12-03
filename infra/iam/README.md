# IAM for thermocline: least privilege, layer by layer

These policies put thermocline in Frank's existing AWS account with the least access each
part needs (ADR 0054). The console steps that create them are in `docs/aws-setup.md`.

Every file uses the placeholder `ACCOUNT_ID`. Fill it in on copies kept outside this
public repo; the account number never gets committed.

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
        └─ read: thermocline stacks, budget, costs
```

| File | IAM name | Attached to | Allows |
|---|---|---|---|
| `deployer-user.json` | `thermocline-deployer` (policy) | the user `thermocline-deployer` | assume `thermocline-operator`, only with MFA; nothing else |
| `operator-trust.json` | (trust policy) | the role `thermocline-operator` | only the deployer user may assume it, with MFA from the last hour |
| `operator.json` | `thermocline-operator` (policy) | the role `thermocline-operator` | assume the `cdk-thermo-*` roles; manage `/thermocline/*` parameters; Session Manager shell on the tagged instance; read the thermocline stacks, budget and costs |
| `bootstrap.json` | `thermocline-bootstrap` | the operator role, **only while bootstrapping** | create the `CDKToolkit-thermocline` stack: its bucket, empty image repository, `cdk-thermo-*` roles and version parameter |
| `cfn-exec.json` | `thermocline-cfn-exec` | CloudFormation's execution role, set at bootstrap | what the stacks may build (see below) |
| `boundary.json` | `thermocline-boundary` | every role the stacks create (permissions boundary) | the most any of those roles can ever do (see below) |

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
cdk bootstrap aws://<account-id>/us-east-1 --profile thermocline \
  --qualifier thermo \
  --toolkit-stack-name CDKToolkit-thermocline \
  --bootstrap-kms-key-id AWS_MANAGED_KEY \
  --cloudformation-execution-policies arn:aws:iam::<account-id>:policy/thermocline-cfn-exec
```

The CDK app then uses the same qualifier (`@aws-cdk/core:bootstrapQualifier`). It applies
`thermocline-boundary` to its roles with `@aws-cdk/core:permissionsBoundary`.
`--custom-permissions-boundary` is not used: it would put the boundary on CloudFormation's
own role and stop it building anything.

## Checks

- **The IAM console checks a policy as you paste it** (IAM Access Analyzer policy
  validation). Report any warning it shows.
- **These files were written before the stacks exist.** A first bootstrap or deploy may stop
  on an AccessDenied naming a missing action. That gets a reviewed change here, never a
  broader wildcard.
- **Linted with parliament on 2026-12-03:** no critical or high findings. Details are in
  ADR 0054's Evidence.
