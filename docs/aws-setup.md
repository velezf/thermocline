# AWS account setup (one time, by Frank in the AWS console)

These steps set up thermocline in your existing AWS account, beside reef-sfm, with least
privilege (ADR 0054). What each policy grants, and why, is in `infra/iam/README.md`. The
CDK code in `infra/` does everything after step 7, starting with the budget alerts.

Do them in order. Keep the account number, the access key and the alert email address out
of this repo: it is public.

## You need

- A sign-in to the account that can administer IAM. Use root only if no admin user or role
  exists. The `reef-sfm-cli` user is not for this.
- The account's 12-digit number (top right of the console).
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

## 2. Fill in the policies, outside the repo

From the repository root, with your account number in place of `123456789012`:

```
ACCOUNT_ID=123456789012
mkdir -p ~/thermocline-iam
for f in infra/iam/*.json; do sed "s/ACCOUNT_ID/$ACCOUNT_ID/g" "$f" > ~/thermocline-iam/"$(basename "$f")"; done
```

Paste from those copies in the steps below.

## 3. Create the managed policies

IAM → Policies → **Create policy** → JSON. Use exactly these names, and tag each one
`Project=thermocline`:

| Name | From |
|---|---|
| `thermocline-boundary` | `boundary.json` |
| `thermocline-cfn-exec` | `cfn-exec.json` |
| `thermocline-operator` | `operator.json` |
| `thermocline-bootstrap` | `bootstrap.json` |
| `thermocline-deployer` | `deployer-user.json` |

The editor checks each policy as you paste it. Note any warning it shows.

## 4. Create the user `thermocline-deployer`

1. IAM → Users → **Create user** → name `thermocline-deployer`.
   - No console access.
   - Attach `thermocline-deployer`.
   - Tag `Project=thermocline`.
2. The user → Security credentials → **Assign MFA device**:
   - device name: `thermocline-deployer`;
   - type: authenticator app.
3. Same tab → **Create access key** → "Command Line Interface". Store it straight into a
   profile, so it is never pasted anywhere else:

   ```
   aws configure --profile thermocline-user
   ```

   Region `us-east-1`, output `json`.

## 5. Create the role `thermocline-operator`

1. IAM → Roles → **Create role** → Custom trust policy → paste `operator-trust.json`.
2. Attach `thermocline-operator` and, for now, `thermocline-bootstrap`.
3. Name it `thermocline-operator`, keep the maximum session at 1 hour, and tag it
   `Project=thermocline`.

## 6. The command-line profile

Add to `~/.aws/config`, with your account number:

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

## 7. Register the domain

As the administrator:

1. Route 53 → Domains → **Register domains** → `thermocline.blue` ($27 a year as of
   2026-12).
2. Turn on privacy protection, if it's offered for `.blue`.
3. Leave auto-renew on, and tag the domain `Project=thermocline`.
4. Click the link in the email that asks you to confirm your contact details.

Registration takes from a few minutes to a few days. Route 53 creates the domain's hosted
zone itself ($0.50 a month). CDK finds that zone and adds the records to it.

## 8. Hand over to the infra stream

Tell Claude in the session (none of this goes in the repo):

- the profile works;
- your cost-center code;
- the email address for budget alerts. It goes in the gitignored `.env` as
  `THERMOCLINE_ALERT_EMAIL`, and is read when CDK synthesizes.

The infra stream then:

1. runs the bootstrap (command in `infra/iam/README.md`);
2. asks you to **detach `thermocline-bootstrap`** from the role;
3. deploys `thermocline-governance` first: the budget, the anomaly monitor and the GitHub
   OIDC role;
4. deploys the app;
5. loads the app's secrets from `.env` into `/thermocline/` parameters, without printing
   them.

## 9. After the first deploy

- **Cost tags.** Billing and Cost Management → **Cost allocation tags** → activate
  `Project`, `Environment` and `CostCenter`. A tag key shows up within about 24 hours of
  its first use. Until the tags are active, the tag-filtered budget sees nothing.
- **Cost Explorer.** Open it once, if you never have; that turns it on.
- **Key rotation.** Rotate the deployer's access key every 90 days (IAM shows its age).
  Without MFA the key can do nothing.
