// Trips: the list page (/trips: start a trip) and a trip's journal page (/trips/<id>).
import { getUnits } from "../units.js";
import { applyUnits, readJson, api, toast, journalEditor, editInPlace } from "./common.js";
import { matches } from "./list.js";

const units = await getUnits();
applyUnits(document, units);

// ---------------------------------------------------------------- /trips
const form = document.getElementById("new-trip");
if (form) {
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const status = form.querySelector(".status");
    const name = form.elements.name.value.trim();
    if (!name) return;
    try {
      const trip = await api("POST", "/api/trips", { name });
      location.href = `/trips/${trip.id}`;
    } catch (err) {
      status.textContent = err.message;
      status.classList.add("error");
    }
  });
}

// ---------------------------------------------------------------- /trips/<id>
const trip = readJson("trip-data");
if (trip) {
  const url = `/api/trips/${trip.id}`;

  journalEditor(document.getElementById("journal"), {
    initial: trip.journal,
    save: (text) => api("PATCH", url, { journal: text }),
  });

  const title = document.querySelector(".trip-title");
  const rename = async () => {
    if (title.classList.contains("editing")) return;
    const text = await editInPlace(title, { value: trip.name });
    const name = text?.trim();
    if (!name || name === trip.name) { title.textContent = trip.name; return; }
    try {
      const updated = await api("PATCH", url, { name });
      trip.name = updated.name;
      document.title = document.title.replace(/^.*? · Trips/, `${trip.name} · Trips`);
      toast("Renamed");
    } catch (err) {
      toast(`Not renamed: ${err.message}`, true);
    }
    title.textContent = trip.name;
  };
  title.addEventListener("click", rename);
  title.addEventListener("keydown", (e) => { if (e.key === "Enter" && !title.classList.contains("editing")) { e.preventDefault(); rename(); } });

  const box = document.getElementById("membership");
  const items = [...box.querySelectorAll(".pick-list li")];
  box.querySelector('[data-role="filter"]').addEventListener("input", (e) => {
    for (const li of items) li.hidden = !matches(li.dataset.search, e.target.value);
  });
  box.querySelector('[data-action="save-dives"]').addEventListener("click", async () => {
    const status = box.querySelector('[data-role="status"]');
    const dive_ids = items.map((li) => li.querySelector("input")).filter((c) => c.checked).map((c) => Number(c.value));
    status.textContent = "Saving…"; status.classList.remove("error");
    try {
      await api("PATCH", url, { dive_ids });
      location.reload();
    } catch (err) {
      status.textContent = err.message; status.classList.add("error");
    }
  });

  document.querySelector('[data-action="delete-trip"]').addEventListener("click", async () => {
    if (!confirm(`Delete the trip "${trip.name}"? Its dives stay in your logbook.`)) return;
    try {
      await api("DELETE", url);
      location.href = "/trips";
    } catch (err) {
      toast(`Not deleted: ${err.message}`, true);
    }
  });
}
