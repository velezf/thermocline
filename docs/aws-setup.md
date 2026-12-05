# AWS account setup (one time, by Frank in the AWS console)

These steps set up thermocline in your existing AWS account, beside reef-sfm, with least
privilege (ADR 0054). What each policy grants, and why, is in `infra/iam/README.md`. The
CDK code in `infra/` does everything after step 6, starting with the budget alerts; how the
server runs and deploys is ADR 0060.

Do them in order. Keep the access key and the alert email address out of this repo: it is
public.

## You need

- A sign-in to the account that can administer IAM. Use root only if no admin user or role
  exists. The `reef-sfm-cli` user is not for this.
- An authenticator app, for the deployer's MFA.
- A cost-center code of your choosing (for example `DIVE`). It goes on every resource as
  the `CostCenter` tag. It isn't secret.

## 1. Account-wide safety checks

- **Root user.** The root user has MFA, and no access keys (IAM → Security credentials).
- **S3 Block Public Access.** S3 → **Block Public Access settings for this account** → turn
  all four on.
  - First check that nothing in the account (reef-sfm) serves files from a public bucket.
  - If something does, leave this off and tell Claude: the bucket-policy risk the IAM lint
    noted (ADR 0054) is then handled differently.

## 2. Create the five policies

Each file in `infra/iam/` pastes as it is; there is nothing to fill in. For each row:

1. Open the file: `code infra/iam/<file>` from the repository root, or on GitHub with
   **Raw**.
2. Select all and copy.
3. IAM → Policies → **Create policy** → **JSON**, then paste over what the editor shows.
4. Next. Type the policy name by hand.
5. Add the tag `Project` = `thermocline`.
6. Create.

| File | Policy name |
|---|---|
| `boundary.json` | thermocline-boundary |
| `cfn-exec.json` | thermocline-cfn-exec |
| `operator.json` | thermocline-operator |
| `bootstrap.json` | thermocline-bootstrap |
| `deployer-user.json` | thermocline-deployer |

The editor checks each policy as you paste it. Note any warning it shows.

## 3. Create the user `thermocline-deployer`

1. IAM → Users → **Create user** → name `thermocline-deployer`.
   - No console access.
   - Attach `thermocline-deployer`.
   - Tag `Project` = `thermocline`.
2. The user → Security credentials → **Assign MFA device**:
   - device name: `thermocline-deployer`;
   - type: authenticator app.
3. Same tab → **Create access key** → "Command Line Interface". Store it straight into a
   profile, so it is never pasted anywhere else:

   ```
   aws configure --profile thermocline-user
   ```

   Region `us-east-1`, output `json`.

## 4. Create the role `thermocline-operator`

1. IAM → Roles → **Create role**.
2. Trusted entity type: **AWS account** → **This account**. Tick **Require MFA**.
3. Attach `thermocline-operator` and, for now, `thermocline-bootstrap`.
4. Name it `thermocline-operator`, and tag it `Project` = `thermocline`.

The maximum session stays at the default, 1 hour.

## 5. The command-line profile

Add this to `~/.aws/config`, with your 12-digit account number (top right of the console)
in both places. Or ask Claude to add it with `aws configure set`.

```
[profile thermocline]
role_arn = arn:aws:iam::123456789012:role/thermocline-operator
source_profile = thermocline-user
mfa_serial = arn:aws:iam::123456789012:mfa/thermocline-deployer
region = us-east-1
duration_seconds = 3600
```

Check it in your own terminal. It asks for the MFA code:

```
aws sts get-caller-identity --profile thermocline
```

The answer should end in `assumed-role/thermocline-operator/...`.

Then, at the start of each working session, run that same command once in your own
terminal. The CLI keeps the role's credentials for an hour, and Claude's commands use them
without asking for the code again.

Your default profile (`reef-sfm-cli`) stays as it is. Every thermocline command names
`--profile thermocline`.

## 6. Register the domain

As the administrator:

1. Route 53 → Domains → **Register domains** → `thermocline.blue` ($27 a year as of
   2026-12).
2. Turn on privacy protection, if it's offered for `.blue`.
3. Leave auto-renew on, and tag the domain `Project` = `thermocline`.
4. Click the link in the email that asks you to confirm your contact details.

Registration takes from a few minutes to a few days. Route 53 creates the domain's hosted
zone itself ($0.50 a month). CDK finds that zone and adds the records to it.

## 7. Hand over to the infra stream

Tell Claude in the session (none of this goes in the repo):

- the profile works;
- your cost-center code;
- the email address for budget alerts. It goes in the gitignored `.env` as
  `THERMOCLINE_ALERT_EMAIL`, and is read when CDK synthesizes.

The infra stream then:

1. runs the bootstrap (command in `infra/iam/README.md`). If it stops on an AccessDenied,
   the fix is a reviewed change to a file in `infra/iam/`, and you paste the new version:
   IAM → **Policies** → the policy → **Edit** → **JSON** → paste → **Next** → **Save
   changes**;
2. asks you to **detach `thermocline-bootstrap`** from the role;
3. deploys `thermocline-governance` first: the budget, the anomaly monitor and the GitHub
   OIDC role (`cd infra && npx -y aws-cdk@<version> deploy thermocline-governance`; the
   version is in `docs/RESUME.md`);
4. deploys `thermocline-app`: the instance boots with Docker and waits for its first image;
5. loads the app's secrets from `.env` into `/thermocline/app/<NAME>` parameters
   (SecureString, one per `.env` name, e.g. `/thermocline/app/AISSTREAM_API_KEY`), without
   printing them. The instance reads them at each start (ADR 0060).

## 8. GitHub, before the deploy job reaches `main`

The deploy job (`.github/workflows/ci.yml`) runs in the environment `production`. If that
environment doesn't exist when the job first runs, GitHub creates it **unprotected**, so set it
up first. In the repository: **Settings → Environments → New environment** → `production`:

1. **Required reviewers:** yourself. Every deploy then waits for you to approve it.
2. **Deployment branches and tags:** selected branches, `main` only.
3. **Environment secrets → Add secret:** `AWS_DEPLOY_ROLE_ARN`, the value of the
   `thermocline-governance` stack's output `DeployRoleArn` (Claude reads it for you; it holds
   the account number, so it stays out of the repo).

## 9. After the first deploy

- **The image package.** The first push to `main` creates the package
  `ghcr.io/velezf/thermocline`. The instance pulls it without signing in, so it must be
  public (on 2026-12-05 it was, from the first push). If a deploy can't pull it: GitHub →
  your profile → Packages → thermocline → Package settings → Change visibility → Public. It
  holds only this public repo's code.
- **Cost tags.** Billing and Cost Management → **Cost allocation tags** → activate
  `Project`, `Environment` and `CostCenter`. A tag key shows up within about 24 hours of
  its first use. Until the tags are active, the tag-filtered budget sees nothing.
- **Cost Explorer.** Open it once, if you never have; that turns it on.
- **Key rotation.** Rotate the deployer's access key every 90 days (IAM shows its age).
  Without MFA the key can do nothing.
