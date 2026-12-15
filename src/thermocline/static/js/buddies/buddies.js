// The Buddies page: ask, answer, end, and what you share (docs/api.md, "Buddies").
import { api } from "../logbook/common.js";

const status = document.getElementById("buddy-status");
const ACTIONS = {
  ask: (id) => api("POST", "/api/buddies", { user_id: id }),
  accept: (id) => api("POST", `/api/buddies/${id}/accept`),
  decline: (id) => api("POST", `/api/buddies/${id}/decline`),
  cancel: (id) => api("DELETE", `/api/buddies/${id}`),
  end: (id) => api("DELETE", `/api/buddies/${id}`),
};

async function run(control, work) {
  control.disabled = true;
  try {
    await work();
    location.reload();
  } catch (err) {
    status.textContent = `Not saved: ${err.message}`;
    status.classList.add("error");
    control.disabled = false;
  }
}

for (const button of document.querySelectorAll("[data-action]")) {
  const { person, name } = button.closest("[data-person]").dataset;
  button.addEventListener("click", () => {
    const { action } = button.dataset;
    if (action === "end" && !confirm(`Stop being buddies with ${name}? Neither of you will see the other's dives.`)) return;
    run(button, () => ACTIONS[action](Number(person)));
  });
}

const newDives = document.getElementById("new-dives");
newDives.addEventListener("change", () => run(newDives, () => api("PUT", "/api/sharing", { new_dives: newDives.value })));

for (const button of document.querySelectorAll("[data-all]")) {
  button.addEventListener("click", () => {
    const audience = button.dataset.all;
    const ask = audience === "buddies" ? "Let your buddies see all your dives?" : "Hide all your dives from your buddies?";
    if (confirm(ask)) run(button, () => api("POST", "/api/sharing/all-dives", { audience }));
  });
}
