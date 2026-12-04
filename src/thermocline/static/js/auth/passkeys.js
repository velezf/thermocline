// Passkeys in the browser (ADR 0056): the server's JSON options to navigator.credentials and the
// browser's answer back to JSON, with no build step (ADR 0002). The helpers are DOM-free, so
// node --test runs them (tests/js/auth/); the flows below need a browser.

export function toBase64url(buffer) {
  let text = "";
  for (const b of new Uint8Array(buffer)) text += String.fromCharCode(b);
  return btoa(text).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function fromBase64url(text) {
  const raw = atob(text.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((text.length + 3) % 4));
  const out = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i += 1) out[i] = raw.charCodeAt(i);
  return out.buffer;
}

const descriptors = (list) => (list ?? []).map((c) => ({ ...c, id: fromBase64url(c.id) }));

// PublicKeyCredentialCreationOptionsJSON -> what navigator.credentials.create({publicKey}) takes.
export function creationOptions(json) {
  return {
    ...json,
    challenge: fromBase64url(json.challenge),
    user: { ...json.user, id: fromBase64url(json.user.id) },
    excludeCredentials: descriptors(json.excludeCredentials),
  };
}

// PublicKeyCredentialRequestOptionsJSON -> what navigator.credentials.get({publicKey}) takes.
export function requestOptions(json) {
  return { ...json, challenge: fromBase64url(json.challenge), allowCredentials: descriptors(json.allowCredentials) };
}

function common(cred) {
  return {
    id: cred.id,
    rawId: toBase64url(cred.rawId),
    type: cred.type,
    authenticatorAttachment: cred.authenticatorAttachment ?? null,
    clientExtensionResults: cred.getClientExtensionResults?.() ?? {},
  };
}

// A new passkey -> RegistrationResponseJSON (POST .../verify).
export function registrationJSON(cred) {
  const r = cred.response;
  return {
    ...common(cred),
    response: {
      clientDataJSON: toBase64url(r.clientDataJSON),
      attestationObject: toBase64url(r.attestationObject),
      transports: r.getTransports?.() ?? [],
    },
  };
}

// A sign-in -> AuthenticationResponseJSON (POST /api/auth/signin/verify).
export function assertionJSON(cred) {
  const r = cred.response;
  return {
    ...common(cred),
    response: {
      clientDataJSON: toBase64url(r.clientDataJSON),
      authenticatorData: toBase64url(r.authenticatorData),
      signature: toBase64url(r.signature),
      userHandle: r.userHandle ? toBase64url(r.userHandle) : null,
    },
  };
}

// Where to go after signing in: a path on this site only (never "//host" or another scheme).
export function safeNext(next) {
  if (typeof next !== "string" || !next.startsWith("/") || next.startsWith("//") || next.startsWith("/\\")) {
    return "/";
  }
  return next;
}

// An invitation or recovery link carries its token after "#", which never reaches the server.
export function tokenFromHash(hash) {
  const token = String(hash ?? "").replace(/^#/, "");
  return token || null;
}

export function firefoxOnWindows(userAgent) {
  return /Windows/.test(userAgent) && /Firefox\//.test(userAgent);
}

export function failureMessage(err) {
  if (err?.name === "NotAllowedError") {
    return "The passkey prompt was cancelled or timed out. Try again when you're ready.";
  }
  if (err?.name === "InvalidStateError") return "This device already has a passkey for this account.";
  if (err?.name === "SecurityError") {
    return "Passkeys need this site's own address (on the Mac: http://localhost, not 127.0.0.1).";
  }
  return err?.message || String(err);
}

// ---------------------------------------------------------------- flows (browser only)

export const supported = () => typeof window !== "undefined" && "PublicKeyCredential" in window;

export async function send(method, url, body) {
  const r = await fetch(url, {
    method,
    credentials: "same-origin",
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = r.status === 204 ? null : await r.json().catch(() => null);
  if (!r.ok) throw new Error(data?.error ?? `${r.status} ${r.statusText}`);
  return data;
}

export async function signIn() {
  const { challenge_id, options } = await send("POST", "/api/auth/signin/options", {});
  const cred = await navigator.credentials.get({ publicKey: requestOptions(options) });
  return send("POST", "/api/auth/signin/verify", { challenge_id, credential: assertionJSON(cred) });
}

// An invitation (with the new account's name) or a recovery link.
export async function openLink(token, name, passkeyName) {
  const o = await send("POST", "/api/auth/link/options", name === undefined ? { token } : { token, name });
  const cred = await navigator.credentials.create({ publicKey: creationOptions(o.options) });
  return send("POST", "/api/auth/link/verify", {
    token, challenge_id: o.challenge_id, credential: registrationJSON(cred), name: passkeyName || null,
  });
}

export async function addPasskey(name) {
  const o = await send("POST", "/api/account/passkeys/options", {});
  const cred = await navigator.credentials.create({ publicKey: creationOptions(o.options) });
  return send("POST", "/api/account/passkeys/verify", {
    challenge_id: o.challenge_id, credential: registrationJSON(cred), name: name || null,
  });
}
