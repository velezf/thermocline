# 0061: Hardening after the first review: updates, privileges, headers, DNS, alerts that mean something

Status: proposed, 2026-12-05

## Context

thermocline went live on 2026-12-05 (ADR 0060). The same day Frank asked for a review of
three things: is it as secure as it should be, are costs managed, and does anything on
GitHub hold a secret. This records what the review found outside AWS, what was changed, and
what stays as it is. The live AWS half of the review (IAM, the server, the bucket, the
domain's registration, actual spend) was done the same evening with an operator session; it
has its own section below.

## What the review found

- **No secret in the repository.** Every version of every file GitHub holds (1,253) and
  every commit message were searched for the exact values in `.env` (four app secrets, the
  alert address, the zone ID), the account number, and the formats of provider keys, tokens
  and private keys. Nothing. GitHub's own secret scanning and push protection were on, with
  no alerts. The published image holds none of those values either, and runs unprivileged.
- **The account number was in one public CI log.** A re-run with debug logging printed it:
  the AWS sign-in action sets it as an output, which debug logging shows. Session tokens
  were masked everywhere.
- **Frank's e-mail address is public** as the author of his commits, and from there in every
  CI log (the image build prints the commit). It is in no file. Frank's decision: no action.
- **The host never updated itself.** Amazon Linux 2023 stays on the release it launched
  with; a plain `dnf upgrade` on an older release offered nothing.
- **Nothing reported a stopped site.** A failed deploy shows in GitHub; a server that stops
  on a Tuesday night shows nowhere.
- **Nothing reported a vulnerable dependency.** Dependabot alerts were off.
- **`main` could be force-pushed or deleted.**
- **The site sent HSTS and no other browser header;** the domain had no CAA, SPF or DMARC
  record.
- **The containers kept Docker's default capabilities.**
- **The budget would mail every month.** By AWS's list prices as Claude knew them (no bill
  exists yet to check against), the tagged resources cost about $11 a month: the instance
  about $6, its public address about $3.65, the disk about $1.30. That is roughly three
  quarters of the $15 budget, so the alert at 50% was a monthly certainty.

From outside, the site itself was as intended: only ports 80 and 443 open, TLS 1.2 and 1.3
only, every page redirecting to sign-in and every API route answering 401 when signed out.

## What the review found in AWS

Read on 2026-12-05 through the CDK lookup role (read-only), after the app stack's deploy.

- **Sign-in.** The root user has MFA and no access keys. thermocline's own user has MFA and
  one key, and can do one thing: become the operator role, with MFA.
- **The live policies are the repo's.** The operator, cfn-exec, boundary, bootstrap and
  user policies each equal their file in `infra/iam/`. The bootstrap policy is attached to
  nothing.
- **Roles.** Both roles the stacks made carry the boundary. GitHub's role trusts only this
  repository's `production` environment. The CDK roles trust the account, as bootstrap
  makes them; that is the operator and the account's administrator in practice.
- **The server.** No key pair. Instance metadata needs a session token and stops at one
  hop. The firewall admits ports 80 and 443 and nothing else. The disk is encrypted and is
  kept if the instance is terminated.
- **The backup bucket.** Public access is blocked on the bucket and account-wide; objects
  are encrypted, versioned, refused without TLS, and expire after 35 days.
- **One refusal that a second hop gets around.** The operator's policy refuses reading the
  server's backups, but the operator may become the CDK lookup role, whose AWS-managed
  `ReadOnlyAccess` reads any object: 16 bytes of a backup came back that way. The lookup
  role could not decrypt the app's secrets. The operator already has a root shell on the
  server, so this exposes nothing new; it is recorded because the simulation checks each
  policy alone and cannot see it. Frank's decision: left as it is (see Consequences).
- **The domain.** Auto-renew is on, contact privacy is on, it expires on 2027-12-03. The
  transfer lock was off.
- **Cost.**
  - The account already had a budget over everything in it, which is the backstop for
    costs that carry no tag.
  - `Project` is now an active cost allocation tag, and the project's budget has begun to
    count. `Environment` and `CostCenter` were not active yet.
  - The first billed hours match the estimate's rates: $0.0084 an hour for the instance and
    $0.005 an hour for its address.
  - The domain's registration was $27, once a year.
- **Left to Frank, as account settings shared with his other projects.** They were reported
  to him and are not thermocline decisions:
  - the transfer lock (recommended on; his to switch in the console);
  - the two cost tags still to activate (the operator may only read billing data);
  - an audit trail beyond CloudTrail's 90 days: on 2026-12-06 Frank decided to have one,
    management events only. He creates it in the console: no thermocline policy has a
    CloudTrail action, and cfn-exec reaches only buckets named `thermocline-*`, so the
    roles the trail records can neither stop it nor remove its files;
  - what other projects' users in the account may do (answered; not recorded here).

## Decision

- **The account number stays out of the logs.** The sign-in step sets
  `mask-aws-account-id`, so the action registers the number as a secret. The logs of the
  run that printed it were deleted.
- **The host updates itself weekly.** `deploy/os-update.sh`, from
  `thermocline-os-update.timer` on Sundays after the nightly backup:
  1. asks for the latest Amazon Linux 2023 release by name (`--releasever=latest`): the
     whole release, since releases are tested as sets;
  2. reboots if any package changed. That is what makes a new kernel, C library or Docker
     take effect. systemd brings Docker, the app, Caddy and the timers back.
- **The site is checked from outside.** `.github/workflows/uptime.yml` is scheduled to ask
  `/healthz` twice an hour and fails when it gets no answer within two minutes, or when the
  certificate has under two weeks left. GitHub mails the owner of a scheduled workflow that
  fails. It has no token permissions, no secrets and uses no actions. How often GitHub
  really starts it is under "Still open".
- **Dependabot** alerts and security updates are on; `.github/dependabot.yml` asks monthly
  for the pinned actions, the Dockerfile's images and the app's locked packages. The CDK
  project gets security fixes only: its library version is the one the IAM simulation
  checked.
- **A ruleset on `main`** refuses force-pushes and deletion, with no bypass. Ordinary pushes
  are unchanged.
- **Every response carries four headers,** set by the app (`BROWSER_HEADERS` in
  `src/thermocline/__init__.py`, `docs/api.md`): `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Content-Security-Policy: frame-ancestors 'none'` and
  `Referrer-Policy: strict-origin-when-cross-origin`. HSTS stays with Caddy.
- **DNS** (the app stack): a CAA record lets only Let's Encrypt issue for the domain; SPF
  (`v=spf1 -all`) and DMARC (`p=reject`) say it sends no mail. cfn-exec already allows any
  record under `thermocline.blue`, so no policy changed.
- **The containers can gain nothing.** The app runs with every capability dropped and
  `no-new-privileges`; Caddy the same, keeping only `NET_BIND_SERVICE`.
- **Budget alerts that mean something.** $15 stays. The alerts are now at 85% and 100% of
  actual spend and 100% of forecast: an ordinary month sends nothing. This replaces the
  50/80/100 of ADR 0054. To be checked against the first full month's bill (January 2027).
- **The budget's name follows its alerts.** CloudFormation changes a budget's alerts only by
  replacing the budget, and cannot replace a resource that keeps its name. The first retune
  showed it: `cdk diff` marked the budget "replace" under the fixed name
  `thermocline-monthly`. The name now ends in a digest of the alerts as CloudFormation gets
  them (`governance.py`), so new alerts or a new address always mean a new name, and the
  same alerts always the same one.

## Alternatives

- **Security fixes only** (`dnf upgrade --security`): fewer changes each week, but a mix of
  package versions no release was tested with.
- **Systems Manager Patch Manager:** the same result with a maintenance window, a baseline
  and an association to configure; cfn-exec allows none of those today.
- **Reboot only when the kernel changed:** a new C library or Docker needs running programs
  restarted too; one reboot covers everything and is a minute once a week at most.
- **A Route 53 health check with an alarm** instead of the scheduled workflow: about $0.50 a
  month plus SNS and CloudWatch resources cfn-exec would have to allow. The workflow costs
  nothing and needs no AWS change. Its limits: GitHub starts scheduled runs late, or drops
  them, when it is busy ("Still open"), and pauses them in a repository with no activity
  for 60 days, saying so by mail.
- **A full Content-Security-Policy:** worth having, but it needs an inventory of every script,
  style and tile host first. `frame-ancestors` alone restricts nothing else.
- **A version number in the budget's name, raised by hand:** works until someone changes an
  alert and forgets, and then fails only at deploy. The digest cannot be forgotten.
- **No name, letting AWS pick one:** it would no longer start with `thermocline-`, which is
  what cfn-exec allows.
- **Rewriting history to remove the e-mail address:** it would change every commit hash of a
  public repository, and copies exist. Declined by Frank.
- **A larger budget, alerts unchanged:** hides the same noise behind a bigger number.

## Evidence

- `tests/test_workflow.py`, `tests/test_app.py`, `tests/test_deploy.py`,
  `infra/tests/test_server.py` and `infra/tests/test_governance.py` hold a test for each
  decision above; each failed before its change.
- Against the image built from this branch, started with the unit's own flags: `/healthz`
  answered; the four headers were on a page and on a static file (served as
  `text/javascript`); the process ran as uid 10001 with no effective or bounding
  capabilities and `NoNewPrivs: 1`; an import through the locked-down worker added its two
  dives; a backup was made and checked; `scripts/smoke-image.sh` passed.
- Caddy's pinned image with its unit's flags served HTTPS on 443, redirected port 80, and
  wrote its certificates to its data volume, with `NET_BIND_SERVICE` as its only capability.
- `os-update.sh` in Amazon Linux's own 2023.9.20251110 image: a plain upgrade offered
  nothing; the script moved it to 2023.12.20261204 and asked for the reboot; a second run
  found nothing to update and did not.
- The policy simulation, run again with the three new records in the app stack: 568 checks,
  none wrong, with no policy changed (`infra/iam/README.md` "Checks").
- `cdk deploy thermocline-app` from the merged commit `6255597`: the three records were
  created in 52 s. A public resolver and the zone's own name servers both answer with them.
- The merge's own deploy succeeded on 2026-12-05 (20:45 US Eastern); the site then answered
  with the four headers, and the uptime workflow, run once by hand, passed both steps.
- GitHub, read back after the changes: the logs of the run that printed the account number
  answer 404; Dependabot alerts are enabled; the rules in force on `main` are `deletion` and
  `non_fast_forward`.

Read on 2026-12-06, with an operator session (times in UTC; US Eastern is five hours
earlier):

- **The budget.** `cdk diff` from `8bf22ed` showed one change, the budget replaced under its
  new name; `cdk deploy thermocline-governance` took 19 s (12:41). Read back: $15 a month,
  filtered by the `Project` tag, alerts at 85% and 100% of actual spend and 100% of
  forecast; the budget of ADR 0054 is gone.
- **The first run of the update timer** started at 08:43, after the nightly backup (07:21,
  in the bucket). `dnf` had nothing to do: the instance was launched the day before from the
  newest image (release 2023.12.20261204). The script said "nothing to update" and did not
  reboot.
- **The hardening deploy, on the server.** Docker, the app, Caddy and both timers were
  active and enabled, with no failed unit. The app's container: every capability dropped,
  none added, `no-new-privileges`, uid 10001, empty effective and bounding sets,
  `NoNewPrivs: 1`. Caddy's: the same with `NET_BIND_SERVICE` as its one capability.
- **The first reboot,** deliberate, on Frank's word (12:58): `sudo systemctl reboot`, with
  `/healthz` asked from outside every 2 s. The site was away for 20 s. Read on the server
  afterwards: a new boot, started in 9.7 s; Docker, the app, Caddy, both timers and the SSM
  agent active; no failed unit; the timers kept their last runs and their next times; the
  containers had the same flags. From outside: the four headers and HSTS.
- **The uptime workflow's schedule.** The first scheduled run started at 08:56, 7 h 50 min
  after the workflow reached `main`, and passed. It was the only one by 13:00: of the 24
  times scheduled in those twelve hours, GitHub started one.

## Consequences

- **A weekly reboot is possible,** early on a Sunday, US Eastern, in a week with a new
  release. The site is away for under a minute (20 s when measured). The first one was done
  by hand and watched (Evidence); the timer's own first reboot is still to come.
- **The uptime check is not prompt.** It is scheduled twice an hour; in its first twelve
  hours GitHub started it once. Until that is better understood, a stopped site can go
  hours before the mail ("Still open").
- **An update can break the host.** The nightly backup is in the bucket before it runs;
  rebuilding is a new instance and `deploy/restore.sh` (ADR 0060).
- **A failed nightly backup still tells nobody.** Each deploy backs up first and fails
  loudly, but between deploys only the bucket shows it. A next step: let the uptime check
  see how old the newest backup is.
- **Dependabot pull requests are merges like any other:** CI runs, Frank decides, and a
  merge to `main` ends in a deploy that waits for him.
- **Caddy's image and the AMI are still updated by hand** (`deploy/systemd/caddy.service`,
  `infra/cdk.json`).
- **The tag-filtered budget does not see everything.** The hosted zone ($0.50 a month), the
  domain's renewal and any tax carry no `Project` tag.
- **The stack changes** reach AWS with `cdk deploy`, on Frank's word: the DNS records since
  2026-12-05, the budget's new alerts since 2026-12-06. The rest came with the merge's own
  deploy.
- **Replacing the budget starts its history again.** It was two days old.
- **The lookup role still reads the backups,** by Frank's decision on 2026-12-05: the
  operator can read the database on the server anyway. If that changes, two ways to close
  it: a bucket policy that refuses that role, or an operator that may not become it (then
  `cdk diff` and the policy simulation need another way to read).

## Still open

This ADR stays `proposed` until this is settled. What was unchecked on the night of
2026-12-05 (the first reboot, the server's side of the hardening deploy, the budget's new
alerts, a scheduled run of the uptime workflow) was read on 2026-12-06 and is under
Evidence.

- **How often the uptime workflow really runs.** One scheduled run in twelve hours is far
  from twice an hour. It may be a new schedule settling in, or how GitHub treats this
  repository. To do: count the scheduled runs over a few days
  (`gh run list --workflow uptime.yml`). If they stay hours apart, the check moves to, or
  gains, the Route 53 health check under Alternatives, which costs a little and needs
  cfn-exec to allow it.
