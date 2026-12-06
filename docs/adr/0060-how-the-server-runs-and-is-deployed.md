# 0060: How the server runs and is deployed: systemd around two containers, scripts from the image

Status: proposed, 2026-12-05

## Context

ADR 0054 chose one EC2 instance built with CDK, the app and Caddy as containers, secrets in
Parameter Store, nightly backups to S3, and deploys by digest once Frank approves. It left the
mechanics to the infra stream (`feat/infra`), with notes in `docs/RESUME.md`. They are decided
here.

## Decision

- **Two stacks, as ADR 0054 says,** in `infra/` (`infra/thermocline_infra/`, names in
  `names.py`):
  - `thermocline-governance`: the budget, the anomaly monitor and GitHub's deploy role;
  - `thermocline-app`: the network, the instance, the backup bucket, the DNS records and the
    deploy document.
- **Nothing account-specific is written into the repo.**
  - The stacks name only their region, `us-east-1`. The account is whichever one deploys, so
    its number never appears in a template.
  - Nothing is looked up at synth time, so there is no `cdk.context.json`. The hosted zone ID
    and the alert email come from `.env` (`infra/thermocline_infra/settings.py`).
  - The AMI is pinned in `infra/cdk.json`: a new AMI would replace the instance, and its disk
    holds the database. It is read once, as the CDK lookup role (the operator role can't read
    AWS's public parameters).
- **No `BootstrapVersion` parameter in the templates**
  (`generate_bootstrap_version_rule=False`). CloudFormation reads that parameter from
  Parameter Store as `cfn-exec`, which may read no parameters; the first deploy stopped
  there. The CDK CLI makes the same version check itself, as the deploy role.
- **The deploy role trusts GitHub's immutable subject:**
  `repo:velezf@6929470/thermocline@1477913009:environment:production`, an exact match
  (`GITHUB_SUBJECT` in `names.py`). For repositories created after 2026-07-15 GitHub's tokens
  carry the owner's and the repository's IDs. ADR 0054's name-only form
  (`repo:velezf/thermocline:environment:production`) is never issued for this repository,
  and a renamed or recreated namesake gets other IDs.
- **Tags go on resources, not on stacks.** Tagging a stack needs
  `cloudformation:TagResource`, which the CDK deploy role doesn't have (bootstrap template 34).
  Version reporting (`AWS::CDK::Metadata`) and the CDK CLI's telemetry are off.
- **The instance.**
  - **Protection.** It is retained if the stack is deleted or would replace it
    (`RetainExceptOnCreate`, as is the backup bucket). If the stack's own first creation
    fails, both are removed with the rollback: plain `Retain` would leave a running instance
    that neither CloudFormation nor the operator role could remove. Its 16 GiB gp3 root volume
    is encrypted and kept if the instance is terminated, so a rollback after the instance
    exists leaves that volume for Frank to delete in the console.
  - **Metadata.** IMDSv2 only, with a hop limit of 1, so the containers can't reach the
    instance role's credentials; only the host's own scripts use them. The limit is set in
    the stack: Amazon Linux 2023's own default is 2.
  - **CPU credits: standard.** A busy spell slows the instance down rather than billing extra.
  - **Network.** A single public subnet, in the first zone `Fn::GetAZs` lists, which offers
    `t4g` (us-east-1a, checked 2026-12-05).
- **First boot does little.** The user data (`infra/server/first-boot.sh`):
  - installs Docker, logging to the journal;
  - adds a 1 GiB swap file;
  - makes the database folder, owned by the image's user (uid 10001);
  - writes `/etc/thermocline/infra.env` (the bucket name, region and secrets path).
- **Everything else ships in the image** (`deploy/`, allowed by `.dockerignore`), so it
  versions with the app. The deploy document (`thermocline-deploy`):
  1. takes only a digest (`^sha256:[0-9a-f]{64}$`);
  2. pulls `ghcr.io/velezf/thermocline@<digest>`;
  3. unpacks the image's `/app/deploy` to a release folder;
  4. runs `install.sh` from it, as root.
- **`deploy/install.sh`:**
  1. installs the systemd units, the Caddyfile and the scripts;
  2. backs up the database, using the image being replaced, since the new one may expect a
     newer schema. A failed backup stops the deploy before anything switches;
  3. points `thermocline.service` at the new digest and restarts it. Caddy restarts only if
     its files changed;
  4. waits up to 2 minutes for `/healthz` on `127.0.0.1`;
  5. if health fails, goes back to the previous digest. If the new image changed
     `PRAGMA user_version`, it also restores the pre-deploy copy, since an older image refuses
     a newer database. It exits 1 either way, so the deploy shows as failed.
- **`deploy/restore.sh`** replaces the server's database with a file from the backup bucket:
  one the operator uploaded under `restore/`, or one of the server's own under `backups/`.
  Root runs it on the instance, in a Session Manager shell (`docs/aws-setup.md` 10).
  1. It downloads the file and asks the installed image whether the app could start on it
     (`check_restorable` in `src/thermocline/backup/core.py`): a SQLite file that passes the
     integrity check, with thermocline's tables, at a schema version the image knows.
  2. Without `--replace` it stops there, having said what the file holds.
  3. With `--replace` it backs up the server's database (`backup.sh pre-restore`), stops the
     app, swaps the file in, starts the app and waits for `/healthz`. If that never answers,
     the pre-restore copy goes back. A failed check or backup leaves the app running.
  - The operator's one S3 permission is `s3:PutObject` under `restore/` in the app stack's
    bucket (`infra/iam/operator.json`). It reads nothing there.
- **systemd runs `docker run`.** Amazon Linux 2023 has no compose plugin.
  - The app publishes its port on `127.0.0.1` only. Caddy reaches it over a Docker network,
    named `thermocline`.
  - Caddy (`caddy:2.11.9-alpine`, pinned by digest) serves `thermocline.blue`, redirects
    `www`, and sets HSTS.
  - The app gets `THERMOCLINE_ORIGIN=https://thermocline.blue` and
    `THERMOCLINE_TRUST_PROXY=1`.
- **Secrets** are SecureStrings under `/thermocline/app/`, one per variable named as in
  `.env`. `deploy/load-secrets.sh` writes them, before each start, to `/run/thermocline/env`
  (root only, mode 600, never logged). The Flask secret key ADR 0054 listed isn't needed:
  sessions are server-side (ADR 0056).
- **Backups.** `deploy/backup.sh` makes the copy with the app's own `make_backup` (online
  backup, integrity check, row counts) in a throwaway container with no network. It
  compresses the copy and uploads it to
  `backups/<nightly|pre-deploy|manual>/<year>/<month>/` in the bucket.
  - The bucket is versioned and private, refuses plain HTTP, and keeps 35 days.
  - Locally, the newest three copies of each label stay in `/var/lib/thermocline/offsite`.
  - Nightly runs at 07:15 UTC from a systemd timer, and catch up after a missed night.
- **CI deploys the image it tested** (`.github/workflows/ci.yml`).
  - **On a push to `main`,** after the smoke test, the `image` job pushes the very image it
    built to GHCR and passes on its digest. A rebuild could differ.
  - **The `deploy` job:**
    - waits for every check (`python`, `js`, `infra`, `image`) and then for the `production`
      environment's required reviewer, Frank;
    - becomes the deploy role through OIDC;
    - runs `scripts/deploy.sh <digest>`, which finds the stack's one running instance, sends
      the document and follows it;
    - finally checks `https://thermocline.blue/healthz`.
  - **Each run on `main` is its own concurrency group.** A newer push can't stop a deploy
    half way, and a deploy waiting for approval doesn't hold back the next push's checks.
    Deploys themselves queue in one group.
- **Alerts.** The budget emails at the thresholds in `governance.py` (ADR 0061 moved them
  above an ordinary month's spend). The anomaly monitor emails daily once an anomaly's total
  impact reaches $5. Email can't be sent immediately without SNS, which cfn-exec doesn't
  allow.

## Alternatives

- **docker compose:** not packaged for Amazon Linux 2023. Installing the plugin by hand
  means one more thing to update outside the image.
- **Scripts in the user data, or in an SSM document of their own:** they would change apart
  from the image they install, and changing user data stops and starts the instance.
- **Rebuilding the image in the deploy job:** the digest deployed would not be the one
  smoke-tested.
- **The host's `sqlite3` for backups:** opening the database as root could leave journal
  files the app's user can't write. `make_backup` is already tested (ADR 0022).
- **The CDK L2 `OpenIdConnectProvider`, `HostedZone.from_lookup` and the latest-AMI lookup:**
  respectively, a Lambda (refused by cfn-exec), the account number in `cdk.context.json`, and
  a replaced instance on a new AMI.

## Evidence

- `infra/tests/` (57 tests) synthesize both stacks with cdk.json's context. Among other
  things they check:
  - only resource types `cfn-exec.json` allows; no Lambda;
  - the boundary on every role, and no managed policies;
  - the cost tags on every taggable resource, and none on the stacks;
  - no 12-digit number in any template;
  - no lookups.
- `tests/test_deploy.py` runs `install.sh`, `backup.sh`, `load-secrets.sh` and
  `scripts/deploy.sh` against a throwaway host root with stand-ins for docker, systemctl,
  curl and aws.
  - Mutations it caught (2026-12-05): no pre-deploy backup; no database restore on rollback;
    any digest accepted; a failed deploy reported as success; no rollback.
  - It also found that the first deploy would have stopped silently: under `pipefail`, a
    missing Caddyfile ended the script.
- `tests/test_deploy.py` runs `restore.sh` the same way, and `tests/test_backup.py` checks
  `check_restorable` on real SQLite files.
  - Mutations it caught (2026-12-05), 13 of 13: no pre-restore backup; the check's answer
    ignored; replacing without `--replace`; `..` in the key; no rollback; no health check;
    the app not stopped; the old `-wal` file kept; wrong owner or mode; the download left
    behind; a `.gz` not unpacked; an unknown option accepted.
  - Against the real image, with real databases: a look, a replace, a restore of the
    server's own compressed pre-restore backup, text and a database from newer code both
    refused, and the previous database back after a failed health check.
  - A copy in WAL mode opens read-only only as immutable when its folder can't be written;
    the test for that failed before `check_restorable` opened files that way.
  - **On the server, 2026-12-05:** Frank's log, uploaded by the operator role under
    `restore/`. The look said what the Mac's copy held (schema version 4, 78 dives, 1
    account). `--replace` backed up the empty database to `backups/pre-restore/`, swapped
    the file in (owner 10001, mode 600) and saw `/healthz` answer; `flask users list` then
    showed the account. The shell was a Session Manager session driven through a
    pseudo-terminal, since the operator role may open only the standard shell document.
- Against the real image (built on the Mac, arm64): `backup.sh` made, compressed and handed
  over a verified copy. The rollback's schema reader opened both databases read-only, after
  a relative path that opened nothing was fixed. `scripts/smoke-image.sh` unpacks
  `/app/deploy` as the document does.
- **The IAM policies were simulated** before the first deploy
  (`infra/thermocline_infra/iam_simulation.py`, 2026-12-05): 505 checks against AWS's policy
  simulator, none wrong after four additions to `cfn-exec.json`. Run again the same day with
  the operator's upload for a restore: 514 checks, none wrong. Details and limits:
  `infra/iam/README.md` "Checks".
- **The first deploy, 2026-12-05,** from `fix/infra-first-deploy`:
  - `thermocline-governance`: 7 resources in 49 s, on the second try. The first stopped on
    the `BootstrapVersion` parameter before anything was created.
  - `thermocline-app`: 19 resources in 4 min, on the second try. The first stopped on a
    security group rule description with an apostrophe (EC2 allows few characters); its
    rollback removed everything, the bucket included.
  - No AccessDenied from any resource handler.
  - The instance came up with a hop limit of 2; an in-place update set it to 1.
  - First boot finished in 5 min (Docker 25.0.18, swap); the SSM agent is online; both
    names resolve to the Elastic IP; the image can be pulled from GHCR without signing in.
  - With one concurrency group for `main`, the run for the next push sat pending behind a
    deploy waiting for approval.
  - The first deploy job Frank approved was refused by AWS at sign-in ("Not authorized to
    perform sts:AssumeRoleWithWebIdentity"): the role trusted the name-only subject. CloudTrail
    showed the subject on the refused call; the role's trust was updated in place.
- **The app's first deploy, 2026-12-05,** the job for `aae52cf`, approved by Frank:
  - It signed in to AWS as the deploy role, sent `thermocline-deploy` to the instance and
    finished in 35 s. The instance pulled the image by digest; `install.sh` found no
    database to back up, started the units and saw `/healthz` answer.
  - The job's first request to `https://thermocline.blue/healthz` met a TLS alert while
    Caddy was getting its certificate; a retry answered.
  - From outside: `/healthz` answers `{"ok":true}` through Caddy with the HSTS header, on a
    Let's Encrypt certificate; `http://` redirects to `https://` and `www` to the apex; the
    front page sends a signed-out visitor to `/signin`.
  - Frank had also re-run the failed job of an older commit. It queued behind the one
    waiting for approval, and GitHub cancelled the queued deploy of a later push in its
    favour: a concurrency group keeps one waiting request, the newest.
  - That re-run was approved next and carried the same digest: the two commits build the
    same image. `install.sh` backed up first, the copy reached the bucket under
    `backups/pre-deploy/`, and it restarted the installed image. That was the first real
    run of `backup.sh` on the instance and of a deploy over a running app.
- AWS, read 2026-12-05 through the lookup role:
  - AMI `ami-0b8bfede19f8da7aa`: `al2023-ami-2023.12.20261204.0-kernel-6.18-arm64`, owner
    `amazon`, root `/dev/xvda`;
  - `t4g.micro` is offered in us-east-1a, b, c, d and f, not e;
  - the account has no GitHub OIDC provider yet;
  - `thermocline.blue`'s zone holds only NS and SOA.

## Consequences

- **A deploy can still find what the simulation can't.** The simulation covers what
  CloudFormation's handlers say they call; the first deploy found one refusal outside that
  (Evidence). Each AccessDenied gets a reviewed change in `infra/iam/`.
- **GitHub's `production` environment must exist before the deploy job runs on `main`,**
  or GitHub creates it unprotected (`docs/aws-setup.md`). It does, since 2026-12-05: Frank
  as required reviewer, `main` only, and the secret `AWS_DEPLOY_ROLE_ARN` from the
  governance stack's output.
- **The instance pulls the image without signing in,** so the GHCR package must stay
  public.
- **The server starts with an empty database.** Frank's log gets there through
  `deploy/restore.sh`, which disaster recovery uses too. `operator.json` changed for it, so
  the policy in IAM has to be pasted again.
- **A new AMI or Caddy release is a reviewed one-line change.** The AMI change replaces the
  instance: back up and restore around it.
