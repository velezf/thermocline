# 0054: Hosted on one small EC2 instance, built with CDK, deployed by CI once Frank approves

Status: accepted, 2026-12-03

## Context

Until now the app has run on Frank's Mac (ADR 0002). The dive outlook (ADR 0050) is most
useful on a trip, from a phone. Frank wants:

- the app online for invited friends, sharing one database (ADR 0055) and signing in with
  passkeys (ADR 0056);
- to learn AWS along the way;
- the lowest budget possible;
- least-privilege access, cost codes and budget alerts.

## Decision

- **Account and access.** thermocline lives in Frank's existing AWS account, beside
  reef-sfm, deployed by an IAM user (Frank's choice). Access is least privilege at every
  layer:
  - **Policy files:** in `infra/iam/`.
  - **What each file grants and why:** `infra/iam/README.md`.
  - **The console steps:** `docs/aws-setup.md`.
  - **`thermocline-deployer`**, an IAM user:
    - it has an access key for the command line and no console password;
    - its only permission is to become the operator role, and only with MFA.
  - **`thermocline-operator`**, a role with one-hour sessions:
    - assume the CDK bootstrap roles;
    - manage the `/thermocline/` parameters;
    - open a shell on the thermocline instance;
    - read thermocline's stacks, budget and costs.
  - **The CDK bootstrap uses its own qualifier, `thermo`.** thermocline's bootstrap roles,
    bucket and stack (`CDKToolkit-thermocline`) stay apart from any other CDK use in the
    account. A bootstrap policy is attached to the operator only while bootstrapping, and
    detached afterwards.
  - **CloudFormation's execution role** may create only what the stacks need
    (`cfn-exec.json`):
    - regional services in us-east-1 only;
    - `t4g` instances only;
    - EC2 resources may be changed or deleted only if tagged `Project=thermocline`;
    - DNS records only under `thermocline.blue`;
    - IAM roles only if named `thermocline-*` and carrying the permissions boundary.
  - **A permissions boundary** (`boundary.json`) caps every role the stacks create. The
    instance role and the GitHub deploy role can never do more than:
    - run the SSM agent;
    - read the `/thermocline/` secrets;
    - write backups;
    - run the deploy document.
  - **GitHub Actions** reaches AWS through OIDC, as a role that trusts only
    `repo:velezf/thermocline:environment:production`. It may run one SSM document, the
    deploy command, on instances tagged `Project=thermocline`.
  - **The instance** has an instance role: SSM managed-instance access, read
    `/thermocline/*` parameters, write the backup bucket.
- **Cost codes and guardrails.**
  - **Tags.** The CDK app root tags every resource `Project=thermocline`,
    `Environment=prod` and `CostCenter=<a code Frank chooses>`. Frank activates those keys
    as cost allocation tags.
  - **Budget.** The account also pays for reef-sfm, so the AWS Budget is filtered by the
    `Project=thermocline` tag: $15 a month, with email alerts at 50%, 80% and 100% of
    actual spend and at 100% of forecast.
  - **Anomalies.** A Cost Anomaly Detection monitor on the same tag.
  - **Alert address.** The alert email address is read from the environment when the CDK
    app synthesizes. It is never written into this public repo.
- **Infrastructure as code: AWS CDK in Python,** an `infra/` uv project in this repo.
  - **Tests** assert on the synthesized templates: no NAT gateway, only ports 80 and 443
    open, the tags present, the budget in place, every role carrying the boundary.
  - **Stack names start `thermocline-`.** CloudFormation names the IAM roles, instance
    profiles and buckets it generates after their stack, which is what lets the policies
    match `thermocline-*`.
  - **Stack order.** `thermocline-governance` (budget, anomaly monitor, GitHub OIDC role)
    is deployed first, so alerts exist before anything costs money. `thermocline-app`
    (network, instance, backups, DNS records) comes after.
- **Compute.**
  - **Instance.** One EC2 `t4g.micro` (ARM, 1 GiB) on Amazon Linux 2023, with a 16 GiB gp3
    root volume, a swap file and an Elastic IP. The instance type is a stack parameter,
    resized after measuring the real load (memory measured below).
  - **Network.**
    - **VPC:** public subnets only, with no NAT gateway and no interface endpoints.
    - **Security group:** inbound 80 and 443 only. No SSH port; a shell is reached
      through SSM Session Manager.
  - **App server.** The app runs as a Docker container under gunicorn, with **one worker
    and several threads**. The AIS relay is a thread inside the process (ADR 0013), and
    one worker keeps one aisstream connection.
  - **TLS.** Caddy, in a second container, terminates TLS and gets and renews Let's Encrypt
    certificates.
- **Domain: `thermocline.blue`.** Frank registers it in Route 53; his contact details stay
  out of the repo. CDK looks up the hosted zone that registration creates and adds the
  records.
- **Secrets** live in SSM Parameter Store as SecureStrings under `/thermocline/`:
  - the aisstream key;
  - the RapidAPI key;
  - the Copernicus login;
  - the Flask secret key.

  The container reads them at start. `.env` stays the source for local development.
- **Data.** SQLite on the instance's EBS volume.
  - **Nightly backup.** A `.backup` copy of the database, compressed, goes to a versioned
    S3 bucket that keeps 35 days of copies.
  - **Before every deploy,** the same backup runs.
  - **Downloads.** The Data tab's download (ADR 0034) stays for people taking their own
    copy (ADR 0055).
- **CI** runs on GitHub Actions on every push and pull request:
  - pytest, with libdivecomputer built by `scripts/build-libdc.sh` and cached by
    `LIBDC_COMMIT`;
  - `ruff check` and `ruff format --check`. A one-time `ruff format` commit comes first,
    since 45 files are unformatted today.
  - both `node --test` suites.

  On `main`, CI also builds the ARM image on an `ubuntu-24.04-arm` runner and pushes it to
  the GitHub Container Registry. The image is a public package: it holds only this
  public repo's code, and no secrets.
- **Deploys wait for Frank.** The deploy job runs in the GitHub environment `production`,
  which requires Frank's approval in GitHub. It then:
  1. backs up the database;
  2. pulls the new image by digest;
  3. restarts;
  4. waits for `/healthz`;
  5. if health fails, goes back to the previous digest.

  Frank's "APPROVED: push" stays the gate for what reaches `main`.
- **Left out on purpose, for cost:** NAT gateway, load balancer, RDS, Secrets Manager, ECR
  images (the bootstrap's repository stays empty), interface endpoints and GuardDuty.
  Their prices are in Evidence, so adding one later is a conscious choice.

## Alternatives

- **IAM Identity Center and a dedicated thermocline account,** recommended on 2026-12-03 as
  AWS's guidance for people:
  - federated sign-in with temporary credentials, no access key on the Mac;
  - damage and billing kept apart from reef-sfm.

  Frank chose an IAM user in the existing account. The MFA-gated operator role means the
  access key alone can do nothing.
- **An IAM user with AdministratorAccess:** simplest, but a leaked key could do anything in
  the account, including to reef-sfm.
- **Lightsail** ($5–7 a month with IPv4): cheaper, but it has no IAM instance role, so the
  box would hold long-lived keys for S3 and Parameter Store, and there's no SSM deploy.
  It also teaches less AWS.
- **Containers on App Runner or ECS Fargate:** no lasting disk for SQLite (SQLite on EFS
  is unsafe for locking). Fargate plus a load balancer is $25 a month or more.
- **Lambda:** can't hold the AIS websocket, and the Copernicus toolbox starts slowly.
- **Private access through Tailscale only** (offered 2026-12-03): Frank chose a login page,
  so friends need no VPN client.
- **Litestream** (continuous copies to S3): a smaller window of loss, but one replica
  process per database file and more moving parts. Revisit if losing a day's edits
  matters.
- **Terraform:** Frank chose CDK.

## Evidence

- **Frank, 2026-12-03:**
  - "lets do private with the login page, and built ready for multiple friends to use";
  - "Lets do CDK. lets keep budget as low as possible.";
  - "domaine at .blue is fine";
  - "we will make an IAM user for this project, it needs to follow all the aws best
    practices and need billing/project codes too and budget alerts set that up";
  - after the Identity Center recommendation: "understood ill just do the IAM user just
    write the lest acces permission json file for me".
- **CDK bootstrap template,** version 34 (CDK CLI 2.1149.0, `cdk bootstrap
  --show-template`, 2026-12-03). It names its resources from the qualifier:
  - roles: `cdk-<qualifier>-{deploy,file-publishing,image-publishing,lookup,cfn-exec}-role-<account>-<region>`;
  - bucket: `cdk-<qualifier>-assets-<account>-<region>`;
  - repository: `cdk-<qualifier>-container-assets-<account>-<region>`;
  - parameter: `/cdk-bootstrap/<qualifier>/version`.

  Without `AWS_MANAGED_KEY` it would create a KMS key ($1 a month).
- **The policies,** checked 2026-12-03:
  - every file parses;
  - `cfn-exec.json` is 6,030 characters, under the 6,144 limit for managed policies.
  - **Linted with parliament** (offline; on a known-bad policy it does report "Unknown
    action"). No critical or high findings.
    - Its medium notes on `s3:PutBucketPolicy` are covered by turning on S3 Block Public
      Access for the whole account (`docs/aws-setup.md`).
    - The rest are false positives:
      - `ec2:RunInstances` split across two statements;
      - the public AMI parameter's ARN, which has no account by design.
- **Prices** (us-east-1, on demand, checked 2026-12-03; check again at deploy):

  | Item | Price | Monthly |
  |---|---|---|
  | `t4g.micro` | $0.0084 an hour | about $6.13 |
  | Public IPv4 address | $0.005 an hour | about $3.65 |
  | gp3 storage | $0.08 per GB-month | 16 GiB: about $1.28 |
  | Route 53 hosted zone | | $0.50 |
  | thermocline.blue | $27 a year (Route 53 domain price list, July 2026 revision) | |
  | **Total** | | **about $11.60, plus the domain** |

  - **Avoided:**
    - NAT gateway, about $33 a month (CDK's default `Vpc` makes one per availability
      zone);
    - load balancer, $16 a month and up;
    - RDS `db.t4g.micro`, $12 a month and up, plus storage;
    - Secrets Manager, $0.40 per secret per month.
  - **Free:**
    - AWS Budgets without actions;
    - Cost Anomaly Detection;
    - arm64 GitHub-hosted runners on public repos (unlimited; generally available August
      2025).
  - **Expiring:** the T4g free trial (750 hours a month of `t4g.small`) ends 2026-12-31.
- **Memory,** measured 2026-12-03 on the Mac with `ru_maxrss`:
  - the app factory alone: 47 MB;
  - with `copernicusmarine` and `xarray` imported: 157 MB.
- **Domain,** checked 2026-12-03:
  - `.ocean` is not a top-level domain (IANA root zone list).
  - thermocline.com, .net, .org, .app and .dev are registered.
  - thermocline.blue, .fish and .club were unregistered (RDAP).
  - Route 53 sells neither .surf nor .boats.

## Consequences

- **Frank's console steps come first** (`docs/aws-setup.md`): the user, the role, the
  policies, the cost tags, the domain.
- **The policies were written before the stacks exist.** The first bootstrap or deploy may
  stop on an AccessDenied that names a missing action. Each fix is a reviewed change to
  `infra/iam/`, never a wider wildcard.
- **The access key is long-lived.** Frank rotates it every 90 days (IAM shows its age).
  Without MFA it can do nothing.
- **Third-party terms from ADR 0025 are checked before friends are invited:**
  - Esri's basemap terms for a hosted app (ADR 0017);
  - Nominatim's usage policy (ADR 0008);
  - aisstream's limit of three connections per IP.
- **The server becomes the record.** The Mac is for development and keeps copies.
- **Uploaded files reach libdivecomputer, which is C** (ADR 0025). Parsing them in a
  separate, limited process is required before go-live.
- **One instance in one availability zone.** If it is lost, the app is down until CDK
  rebuilds it and the latest backup is restored. The infra stream writes and tries that
  procedure.
