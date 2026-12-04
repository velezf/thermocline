import test from "node:test";
import assert from "node:assert/strict";

const p = await import(new URL("../../../src/thermocline/static/js/auth/passkeys.js", import.meta.url).href);

const bytes = (...xs) => new Uint8Array(xs);
const view = (buf) => [...new Uint8Array(buf)];

test("base64url: round trip, no padding, URL-safe letters", () => {
  const data = bytes(0xfb, 0xff, 0x00, 0x10, 0x7e);
  const text = p.toBase64url(data.buffer);
  assert.equal(text, "-_8AEH4");
  assert.deepEqual(view(p.fromBase64url(text)), [...data]);
  assert.deepEqual(view(p.fromBase64url("AQ")), [1]);
});

test("creationOptions: the server's JSON becomes what navigator.credentials.create takes", () => {
  const json = {
    challenge: "AQID", rp: { id: "localhost", name: "Thermocline" },
    user: { id: "BAUG", name: "Sam", displayName: "Sam" },
    pubKeyCredParams: [{ type: "public-key", alg: -7 }], timeout: 300000,
    excludeCredentials: [{ id: "BwgJ", type: "public-key", transports: ["internal"] }],
    authenticatorSelection: { residentKey: "required", userVerification: "required" },
  };
  const o = p.creationOptions(json);
  assert.deepEqual(view(o.challenge), [1, 2, 3]);
  assert.deepEqual(view(o.user.id), [4, 5, 6]);
  assert.equal(o.user.name, "Sam");
  assert.deepEqual(view(o.excludeCredentials[0].id), [7, 8, 9]);
  assert.deepEqual(o.excludeCredentials[0].transports, ["internal"]);
  assert.equal(o.authenticatorSelection.residentKey, "required");
  assert.equal(json.challenge, "AQID"); // the input is left alone
});

test("requestOptions: the challenge and any allowed credentials become bytes", () => {
  const o = p.requestOptions({ challenge: "AQID", rpId: "localhost", allowCredentials: [], userVerification: "required" });
  assert.deepEqual(view(o.challenge), [1, 2, 3]);
  assert.deepEqual(o.allowCredentials, []);
  assert.equal(o.userVerification, "required");
});

function fakeCredential(response) {
  return { id: "BwgJ", rawId: bytes(7, 8, 9).buffer, type: "public-key", authenticatorAttachment: "platform",
    response, getClientExtensionResults: () => ({}) };
}

test("registrationJSON: what the server's verify expects (RegistrationResponseJSON)", () => {
  const cred = fakeCredential({ clientDataJSON: bytes(1).buffer, attestationObject: bytes(2).buffer,
    getTransports: () => ["internal", "hybrid"] });
  assert.deepEqual(p.registrationJSON(cred), {
    id: "BwgJ", rawId: "BwgJ", type: "public-key", authenticatorAttachment: "platform",
    response: { clientDataJSON: "AQ", attestationObject: "Ag", transports: ["internal", "hybrid"] },
    clientExtensionResults: {},
  });
});

test("assertionJSON: what the server's sign-in verify expects (AuthenticationResponseJSON)", () => {
  const cred = fakeCredential({ clientDataJSON: bytes(1).buffer, authenticatorData: bytes(2).buffer,
    signature: bytes(3).buffer, userHandle: bytes(4).buffer });
  assert.deepEqual(p.assertionJSON(cred).response,
    { clientDataJSON: "AQ", authenticatorData: "Ag", signature: "Aw", userHandle: "BA" });
  const noHandle = fakeCredential({ clientDataJSON: bytes(1).buffer, authenticatorData: bytes(2).buffer,
    signature: bytes(3).buffer, userHandle: null });
  assert.equal(p.assertionJSON(noHandle).response.userHandle, null);
});

test("safeNext: only a path on this site, never another site", () => {
  assert.equal(p.safeNext("/logbook?trip=3"), "/logbook?trip=3");
  for (const bad of ["https://evil.example/", "//evil.example", "/\\evil.example", "javascript:alert(1)", "", null, "logbook"]) {
    assert.equal(p.safeNext(bad), "/", String(bad));
  }
});

test("tokenFromHash: the link's token is after #, never sent to the server", () => {
  assert.equal(p.tokenFromHash("#abc-_123"), "abc-_123");
  assert.equal(p.tokenFromHash(""), null);
  assert.equal(p.tokenFromHash("#"), null);
});

test("firefoxOnWindows: where the sign-in page suggests Edge or Chrome (ADR 0056)", () => {
  assert.equal(p.firefoxOnWindows("Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:142.0) Gecko/20100101 Firefox/142.0"), true);
  assert.equal(p.firefoxOnWindows("Mozilla/5.0 (Macintosh; Intel Mac OS X 14.5; rv:142.0) Gecko/20100101 Firefox/142.0"), false);
  assert.equal(p.firefoxOnWindows("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36 Edg/140.0"), false);
});

test("failureMessage: a cancelled prompt reads as cancelled, not as an error", () => {
  assert.match(p.failureMessage({ name: "NotAllowedError" }), /cancelled|timed out/i);
  assert.match(p.failureMessage({ name: "InvalidStateError" }), /already/i);
  assert.match(p.failureMessage(new Error("boom")), /boom/);
});
