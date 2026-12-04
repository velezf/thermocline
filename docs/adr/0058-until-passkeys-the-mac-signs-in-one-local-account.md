# 0058: Until passkeys, the app signs in one local account, on the Mac only

Status: proposed, 2026-12-04

## Context

ADR 0055 makes every route private: it needs a signed-in account, and every owned query
takes the owner from `current_owner()`. Sign-in itself is passkeys (ADR 0056), built in
the stream after accounts. In between, Frank still uses the app on his Mac every day, and
the isolation tests need to act as two different accounts.

## Decision

- **A local account, switched on by configuration.** `THERMOCLINE_LOCAL_ACCOUNT=<id>` in the
  gitignored `.env` names the account the app acts as. It is never set on the server.
- **Only for requests that cannot have come from elsewhere.** The app acts as that account
  only when all of these hold:
  - the setting is present;
  - the request comes from the same machine (`127.0.0.1` or `::1`);
  - it carries no proxy header (`X-Forwarded-For`, `X-Forwarded-Host`, `Forwarded`, `X-Real-IP`).
    Caddy adds `X-Forwarded-For` to every request it passes on (ADR 0054), so a request
    through the proxy never qualifies, even if the setting were present.
  - the account exists and is not disabled.
- **Otherwise nobody is signed in,** and every route outside the public allowlist answers
  401: JSON for `/api/`, a short page for everything else. Until passkeys exist, the
  deployed app therefore refuses everything but `/healthz`, static files and the icon.
- **The auth package owns it** (ADR 0056: one package knows how someone signed in). The rest
  of the app asks only `current_owner()`. Passkeys add a second way in; whether the local
  account stays for development is decided then.
- **Accounts from the command line:** `flask users create <name> [--admin]` and
  `flask users list`. Migration 2 turns an existing log into account 1, an admin named
  "Owner" (`flask users rename 1 <name>` renames it).
- **Tests** act as an account through the same switch: the test client's requests come from
  `127.0.0.1`, and a fixture sets the account.

## Alternatives

- **No sign-in until passkeys:** private-by-default could not be built or tested in this
  stream, and every route would be written once without an owner and again with one.
- **A development login form on Flask's signed-cookie session:** more code to throw away,
  and a second session mechanism beside ADR 0056's server-side sessions.
- **HTTP basic auth:** a password to store and type, which ADR 0056 rejects.

## Consequences

- Frank adds `THERMOCLINE_LOCAL_ACCOUNT=1` to `.env` once the accounts stream is merged.
  Without it, the app on his Mac answers 401 too.
- The local account is a bypass of sign-in by design. It is safe only because all four
  conditions hold together; tests cover each one failing.
