// Shared page glue for the logbook pages: units, JSON calls, toasts, the journal editor.
import { renderMarkdown } from "./markdown.js";
import { display } from "./edit.js";

// Format every server-rendered quantity (<span class="q" data-q data-si>) in `units`.
export function applyUnits(root, units) {
  for (const el of root.querySelectorAll(".q[data-q]")) {
    const digits = el.dataset.digits == null ? undefined : Number(el.dataset.digits);
    const text = display(el.dataset.q, el.dataset.si, units, digits);
    if (el.dataset.siMax == null) { el.textContent = text; continue; }
    // a range: "26–28 °C" (one unit, after the high value)
    const high = display(el.dataset.q, el.dataset.siMax, units, digits);
    const unit = high.slice(high.lastIndexOf(" "));
    el.textContent = `${text.endsWith(unit) ? text.slice(0, -unit.length) : text}–${high}`;
  }
}

export function readJson(id) {
  const el = document.getElementById(id);
  return el ? JSON.parse(el.textContent) : null;
}

// fetch() a JSON route; throws Error(message) with the API's {"error"} text on failure.
export async function api(method, url, body) {
  const init = { method, headers: { Accept: "application/json" } };
  if (body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  let r;
  try {
    r = await fetch(url, init);
  } catch {
    throw new Error("Could not reach the server");
  }
  const text = await r.text();
  let json = null;
  try { json = text ? JSON.parse(text) : null; } catch { /* not JSON */ }
  if (!r.ok) {
    const why = json?.error ?? (r.status === 404 || r.status === 405 ? "not available yet" : r.statusText);
    throw new Error(`${why} (${r.status})`);
  }
  return json;
}

let toastTimer;
export function toast(message, isError = false) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = message;
  el.classList.toggle("error", isError);
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, isError ? 6000 : 2200);
}

const EMPTY = '<p class="empty-note">Nothing written yet.</p>';

// Markdown journal with live preview. `save(text)` persists and may throw.
// Ctrl/Cmd+Enter saves, Escape cancels.
export function journalEditor(section, { initial, save }) {
  const $ = (sel) => section.querySelector(sel);
  const view = $('[data-role="view"]'), editor = $('[data-role="editor"]');
  const input = $('[data-role="input"]'), preview = $('[data-role="preview"]');
  const status = $('[data-role="status"]'), editBtn = $('[data-action="edit-journal"]');
  let current = initial ?? "";

  const renderView = () => { view.innerHTML = current.trim() ? renderMarkdown(current) : EMPTY; };
  const renderPreview = () => { preview.innerHTML = renderMarkdown(input.value) || EMPTY; };
  const open = (yes) => {
    editor.hidden = !yes; view.hidden = yes; editBtn.hidden = yes;
    if (yes) { input.value = current; renderPreview(); input.focus(); }
  };
  const dirty = () => !editor.hidden && input.value !== current;

  async function commit() {
    const text = input.value;
    status.textContent = "Saving…"; status.classList.remove("error");
    try {
      await save(text);
      current = text;
      status.textContent = "";
      renderView();
      open(false);
      toast("Journal saved");
    } catch (err) {
      status.textContent = `Not saved: ${err.message}`; status.classList.add("error");
    }
  }

  renderView();
  editBtn.addEventListener("click", () => open(true));
  input.addEventListener("input", renderPreview);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); commit(); }
    if (e.key === "Escape") open(false);
  });
  $('[data-action="save-journal"]').addEventListener("click", commit);
  $('[data-action="cancel-journal"]').addEventListener("click", () => open(false));
  window.addEventListener("beforeunload", (e) => { if (dirty()) e.preventDefault(); });
}

// Click-to-edit for a single line of text; resolves with the new text or null if cancelled.
export function editInPlace(el, { value, inputMode, suffix }) {
  return new Promise((resolve) => {
    const before = [...el.childNodes];
    const input = document.createElement("input");
    input.value = value;
    if (inputMode) input.inputMode = inputMode;
    el.classList.add("editing");
    el.replaceChildren(input);
    if (suffix) {
      const u = document.createElement("span");
      u.className = "unit"; u.textContent = suffix;
      el.append(u);
    }
    input.focus(); input.select();
    let done = false;
    const finish = (result) => {
      if (done) return;
      done = true;
      el.classList.remove("editing");
      if (result === null) el.replaceChildren(...before);
      resolve(result);
    };
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); finish(input.value); }
      if (e.key === "Escape") { e.preventDefault(); finish(null); }
    });
    input.addEventListener("blur", () => finish(input.value));
    input.addEventListener("click", (e) => e.stopPropagation());
  });
}
