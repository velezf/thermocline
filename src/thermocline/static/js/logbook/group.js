// Pages for a group of dives, a trip (/trips/<id>) or a course (/courses/<id>): rename in
// place, the journal, choosing the dives (membership written as a whole) and delete.
import { api, toast, journalEditor, editInPlace } from "./common.js";
import { matches } from "./list.js";

// A "start a ..." form on a list page: create(form) -> the new group's page URL.
export function wireNewForm(form, create) {
  if (!form) return;
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const status = form.querySelector(".status");
    if (!form.elements.name.value.trim()) return;
    try {
      location.href = await create(form);
    } catch (err) {
      status.textContent = err.message;
      status.classList.add("error");
    }
  });
}

// data: the group's JSON (id, name, journal, ...). url: its API resource. noun: "trip" |
// "course". section: the page-title section ("Trips"). listHref: where delete returns to.
export function wireGroupPage(data, { url, noun, section, listHref, deleteAction }) {
  journalEditor(document.getElementById("journal"), {
    initial: data.journal,
    save: (text) => api("PATCH", url, { journal: text }),
  });

  const title = document.querySelector(".trip-title");
  const rename = async () => {
    if (title.classList.contains("editing")) return;
    const text = await editInPlace(title, { value: data.name });
    const name = text?.trim();
    if (!name || name === data.name) { title.textContent = data.name; return; }
    try {
      const updated = await api("PATCH", url, { name });
      data.name = updated.name;
      document.title = document.title.replace(new RegExp(`^.*? · ${section}`), `${data.name} · ${section}`);
      toast("Renamed");
    } catch (err) {
      toast(`Not renamed: ${err.message}`, true);
    }
    title.textContent = data.name;
  };
  title.addEventListener("click", rename);
  // e.target check: the editor's own Enter bubbles here once it has closed (it would reopen)
  title.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target === title) { e.preventDefault(); rename(); } });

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

  document.querySelector(`[data-action="${deleteAction}"]`).addEventListener("click", async () => {
    if (!confirm(`Delete the ${noun} "${data.name}"? Its dives stay in your logbook.`)) return;
    try {
      await api("DELETE", url);
      location.href = listHref;
    } catch (err) {
      toast(`Not deleted: ${err.message}`, true);
    }
  });
}
