# 0056: Sign-in is by passkey only, and accounts come only from an invitation

Status: accepted, 2026-12-03

## Context

Once hosted (ADR 0054), thermocline will be on the open internet and hold several people's
logs (ADR 0055). Frank wants a login page done "the enterprise way", and he is "not sure
about cognito". The app has no accounts today.

## Decision

- **Passkeys only** (WebAuthn): there are no passwords to store, leak or phish.
  - The server uses `webauthn` (py_webauthn, Duo Labs).
  - The browser calls `navigator.credentials` from a no-build ES module, like the rest of
    the front end (ADR 0002).
- **Relying party.** The RP ID is the site's domain: `thermocline.blue` in production
  (ADR 0054), and `localhost` in development. Both are configuration values, defined once
  in the auth package.
- **Discoverable credentials, with user verification required.**
  - "Sign in with a passkey" asks for nothing else, not even a username.
  - The device's Face ID, Touch ID or PIN is the second factor, so a passkey sign-in counts
    as multi-factor on its own.
- **PCs and phones alike.**
  - **Windows 10 and 11:** Windows Hello (PIN, fingerprint or face), in Edge and Chrome.
  - **Any computer:** "Use a phone or tablet" shows a QR code, and the phone's passkey signs
    in. The phone must be near the computer, over Bluetooth.
  - **Synced passkeys:** saved in Google Password Manager (Chrome), iCloud Keychain (Safari,
    iPhone, Mac) or a password manager such as 1Password or Bitwarden, a passkey follows
    you to that manager's other devices.
  - **Security keys:** a USB or NFC security key works anywhere.
  - **Firefox on Windows:** its support was uneven in what was checked on 2026-12-03, so the
    sign-in page suggests Edge or Chrome there.
- **Invitation only.**
  - Frank, as admin, creates an invite: `flask users invite <email>` now, an admin page
    later.
  - It gives a single-use link, valid for 7 days. The server stores only a hash of its
    token.
  - Opening the link lets the friend name their account and register a passkey.
  - There is no public sign-up page.
- **Several passkeys per account,** for example one on the PC and one on the phone. Each has
  a name and a last-used date. An account page adds and removes them, and refuses to remove
  the last one.
- **Recovery** is a recovery link Frank issues, made the same way as an invite. It adds a new
  passkey. There is no email or SMS fallback. Synced passkeys (iCloud Keychain, Google
  Password Manager) make losing every device rare.
- **Sessions are rows on the server.**
  - The cookie is a `__Host-` cookie (Secure, HttpOnly, SameSite=Lax) holding a 256-bit
    random token. The server stores only the token's SHA-256.
  - A session lasts at most 30 days, and starts afresh at each sign-in.
  - Signing out deletes the row.
  - Removing a passkey or disabling an account ends that account's sessions.
- **Requests from other sites are refused.** Every state-changing request (POST, PUT, PATCH,
  DELETE) must come from the site's own origin; the `Origin` or `Sec-Fetch-Site` header is
  checked, on top of the SameSite cookie. That covers the JSON API and form posts such as
  `POST /import` (ADR 0025).
- **Abuse limits.**
  - Sign-in and invite routes are rate-limited per IP, in the process (one worker,
    ADR 0054).
  - Each challenge is single-use and expires in 5 minutes.
- **Audit.** An `auth_event` table records:
  - sign-ins and failed attempts;
  - passkeys added and removed;
  - invites created and used;
  - sessions ended.
- **Tests stay offline.** A software authenticator in the test suite (a P-256 key that builds
  registration and sign-in responses) drives the real verification code. The cases include:
  - the wrong origin;
  - the wrong RP ID;
  - a reused challenge;
  - an unknown credential;
  - an expired or already-used invite;
  - a disabled account.
- **One package knows how someone signed in.** The rest of the app only asks the auth package
  for the current account (`current_owner()`, ADR 0055). Moving to an outside identity
  provider (OIDC) later replaces that package alone.

## Alternatives

- **Amazon Cognito.** Its managed login offers passkeys on the Essentials plan, which has a
  free tier.
  - Handing identity to a provider is the usual enterprise choice.
  - It is not chosen now: local development and the offline tests would need a stand-in
    for it, and its login page lives on a Cognito-hosted domain.
  - Revisit when strangers, not invited friends, can sign up (ADR 0025's trigger). The
    auth-package boundary keeps that switch contained.
- **Email and password** (offered 2026-12-03): passwords can be phished, and the app would
  hold password hashes.
- **Email magic links:** need outgoing email (SES), and a trip to the inbox at every
  sign-in.
- **"Sign in with Google" or "Sign in with Apple":** every friend needs that account, and a
  third party sits in every sign-in.

## Evidence

- **Frank, 2026-12-03:**
  - "login - doing this the enterprise way passkeys sound nice and secure notm sure about
    cognito";
  - "passkeys it is as long as its pc friendly".
- **Windows support** (Microsoft's "Support for passkeys in Windows" and Windows passkey
  overview, checked 2026-12-03):
  - passkeys stored on the PC behind Windows Hello;
  - sign-in with a phone by QR code;
  - Edge and Chrome 109 or newer;
  - passkey-manager plug-ins, generally available since the November 2025 update.
- **py_webauthn:** `webauthn` 3.0.1, BSD-3-Clause (PyPI, checked 2026-12-03).
- **Cognito:** the Essentials plan is the lowest one with passkeys and managed login (AWS
  Cognito documentation, user pool feature plans, checked 2026-12-03).

## Consequences

- **Passkeys are tied to the RP ID.** Changing the domain later means everyone re-enrols
  through recovery links, so the domain is fixed before the first friend enrols
  (ADR 0054: `thermocline.blue`).
- **Local and production passkeys are separate credentials.**
- **Frank's account comes from the first migration** (ADR 0055). He enrols his passkey with a
  recovery link from the CLI.
