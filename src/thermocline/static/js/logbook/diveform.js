// A dive entered by hand (ADR 0052): the /dives/new form (POST /api/dives), and on a manual
// dive's sheet Edit dive (PATCH /api/dives/<id>, core fields) and Delete dive. The value
// handling is in divefields.js.
import { getUnits, unitLabel } from "../units.js";
import { api, readJson } from "./common.js";
import { changes, coreBody, coreForm, newDiveBody } from "./divefields.js";

const units = await getUnits();
for (const el of document.querySelectorAll("[data-unit]")) el.textContent = unitLabel[el.dataset.unit](units);

const values = (form) => Object.fromEntries(new FormData(form));

function say(el, message, isError = false) {
  el.textContent = message;
  el.classList.toggle("error", isError);
}

// ---------------------------------------------------------------- /dives/new

const newForm = document.getElementById("new-dive-form");
if (newForm) {
  const status = newForm.querySelector('[data-role="status"]');
  const save = newForm.querySelector('button[type="submit"]');
  newForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    let body;
    try {
      body = newDiveBody(values(newForm), units);
    } catch (err) {
      say(status, err.message, true);
      return;
    }
    save.disabled = true;
    say(status, "Saving…");
    try {
      const dive = await api("POST", "/api/dives", body);
      location.href = `/dives/${dive.id}`;
    } catch (err) {
      say(status, `Not saved: ${err.message}`, true);
      save.disabled = false;
    }
  });
}

// ---------------------------------------------------------------- a manual dive's sheet

const editForm = document.getElementById("dive-edit-form");
const tools = document.getElementById("manual-tools");
if (editForm && tools) {
  const dive = readJson("dive-data");
  const $ = (root, action) => root.querySelector(`[data-action="${action}"]`);
  const editStatus = editForm.querySelector('[data-role="status"]');
  const toolStatus = tools.querySelector('[data-role="status"]');
  const confirmRow = tools.querySelector('[data-role="confirm"]');

  const fill = () => {
    for (const [name, value] of Object.entries(coreForm(dive, units))) editForm.elements[name].value = value;
    say(editStatus, "");
  };
  fill();
  let before = null;
  try { before = coreBody(values(editForm), units); } catch { /* send every field */ }

  const showEdit = (yes) => {
    editForm.hidden = !yes;
    $(tools, "edit-dive").hidden = yes;
    if (yes) editForm.elements.date.focus();
    else fill();
  };
  $(tools, "edit-dive").addEventListener("click", () => showEdit(true));
  $(editForm, "cancel-edit").addEventListener("click", () => showEdit(false));
  editForm.addEventListener("keydown", (e) => { if (e.key === "Escape") showEdit(false); });
  editForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    let body;
    try {
      const after = coreBody(values(editForm), units);
      body = before ? changes(before, after) : after;
    } catch (err) {
      say(editStatus, err.message, true);
      return;
    }
    if (!Object.keys(body).length) { showEdit(false); return; }
    say(editStatus, "Saving…");
    try {
      await api("PATCH", `/api/dives/${dive.id}`, body);
      location.reload();
    } catch (err) {
      say(editStatus, `Not saved: ${err.message}`, true);
    }
  });

  const showConfirm = (yes) => {
    confirmRow.hidden = !yes;
    $(tools, "delete-dive").hidden = yes;
    if (yes) $(tools, "confirm-delete").focus();
  };
  $(tools, "delete-dive").addEventListener("click", () => showConfirm(true));
  $(tools, "cancel-delete").addEventListener("click", () => showConfirm(false));
  $(tools, "confirm-delete").addEventListener("click", async () => {
    say(toolStatus, "Deleting…");
    try {
      await api("DELETE", `/api/dives/${dive.id}`);
      location.href = "/logbook";
    } catch (err) {
      say(toolStatus, `Not deleted: ${err.message}`, true);
      showConfirm(false);
    }
  });
}
