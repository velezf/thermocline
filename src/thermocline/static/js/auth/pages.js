// The sign-in pages (templates/auth/): sign in, open an invitation or recovery link, and your
// account's passkeys. Each page says which it is in <body data-page>.
import {
  addPasskey, failureMessage, firefoxOnWindows, openLink, safeNext, send, signIn, supported, tokenFromHash,
} from "./passkeys.js";

const $ = (id) => document.getElementById(id);
const page = document.body.dataset.page;

function say(text, tone = "info") {
  const status = $("auth-status");
  status.textContent = text;
  status.dataset.tone = tone;
  status.hidden = !text;
}

function unsupported() {
  if (supported()) return false;
  say("This browser can't use passkeys. Try a current Safari, Chrome, Edge or Firefox.", "error");
  return true;
}

async function busy(button, work) {
  button.disabled = true;
  try {
    await work();
  } catch (err) {
    say(failureMessage(err), "error");
    button.disabled = false;
  }
}

if (page === "signin") {
  $("firefox-windows").hidden = !firefoxOnWindows(navigator.userAgent);
  const button = $("signin-button");
  if (unsupported()) button.disabled = true;
  button.addEventListener("click", () => busy(button, async () => {
    say("Waiting for your passkey…");
    await signIn();
    location.assign(safeNext(new URLSearchParams(location.search).get("next")));
  }));
}

if (page === "link") {
  const form = $("link-form");
  const token = tokenFromHash(location.hash);
  const button = form.querySelector("button[type=submit]");
  if (!token) {
    say("This link is incomplete. Open it exactly as you received it, or ask for a new one.", "error");
    button.disabled = true;
  } else if (unsupported()) {
    button.disabled = true;
  }
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    busy(button, async () => {
      say("Waiting for your passkey…");
      const name = form.dataset.kind === "invite" ? form.elements.name.value.trim() : undefined;
      await openLink(token, name, form.elements.passkey_name.value.trim());
      history.replaceState(null, "", location.pathname); // the token is spent; drop it
      location.assign("/");
    });
  });
}

if (page === "account") {
  const add = $("add-passkey");
  if (unsupported()) add.disabled = true;
  add.addEventListener("click", () => busy(add, async () => {
    say("Waiting for your passkey…");
    await addPasskey($("new-passkey-name").value.trim());
    location.reload();
  }));

  for (const row of document.querySelectorAll("[data-passkey]")) {
    const id = row.dataset.passkey;
    row.querySelector(".rename")?.addEventListener("click", async () => {
      const input = row.querySelector(".passkey-name-input");
      try {
        await send("PATCH", `/api/account/passkeys/${id}`, { name: input.value.trim() });
        location.reload();
      } catch (err) {
        say(failureMessage(err), "error");
      }
    });
    const remove = row.querySelector(".remove");
    const confirm = row.querySelector(".confirm-remove");
    remove?.addEventListener("click", () => { confirm.hidden = false; remove.hidden = true; });
    row.querySelector(".keep")?.addEventListener("click", () => { confirm.hidden = true; remove.hidden = false; });
    row.querySelector(".remove-yes")?.addEventListener("click", async () => {
      try {
        await send("DELETE", `/api/account/passkeys/${id}`);
        location.reload();
      } catch (err) {
        say(failureMessage(err), "error");
      }
    });
  }

  const signout = $("signout");
  signout.addEventListener("click", () => busy(signout, async () => {
    await send("POST", "/api/auth/signout");
    location.assign("/signin");
  }));
}
