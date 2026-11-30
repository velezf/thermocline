// The logbook list (/logbook): units, the filter box, and totals over the visible rows.
import { getUnits } from "../units.js";
import { applyUnits } from "./common.js";
import { display } from "./edit.js";
import { matches, totals, hm } from "./list.js";

const units = await getUnits();
applyUnits(document, units);

const table = document.getElementById("logbook-table");
const filter = document.getElementById("logbook-filter");
const count = document.getElementById("filter-count");

if (table) {
  const rows = [...table.tBodies[0].rows].map((tr) => ({
    tr,
    id: tr.dataset.id,
    search: tr.dataset.search,
    duration_s: tr.dataset.duration === "" ? null : Number(tr.dataset.duration),
    max_depth_m: tr.dataset.depth === "" ? null : Number(tr.dataset.depth),
  }));
  const out = (name) => document.querySelector(`[data-total="${name}"]`);

  const update = () => {
    const q = filter.value.trim();
    const visible = rows.filter((r) => {
      const show = matches(r.search, q);
      r.tr.hidden = !show;
      return show;
    });
    const t = totals(visible);
    out("dives").textContent = t.dives;
    out("bottom").textContent = hm(t.bottom_s);
    const deep = out("deepest");
    if (t.deepest) {
      const a = document.createElement("a");
      a.href = `/dives/${t.deepest.id}`;
      a.textContent = display("depth", t.deepest.max_depth_m, units);
      deep.replaceChildren(a);
    } else deep.textContent = "—";
    count.textContent = q ? `${visible.length} of ${rows.length}` : "";
    const url = new URL(location.href);
    if (q) url.searchParams.set("q", q); else url.searchParams.delete("q");
    history.replaceState(null, "", url);
  };

  filter.value = new URL(location.href).searchParams.get("q") ?? "";
  filter.addEventListener("input", update);
  update();

  // the whole row opens the sheet; links inside it keep their own target
  table.addEventListener("click", (e) => {
    const tr = e.target.closest("tbody tr");
    if (tr && !e.target.closest("a")) location.href = `/dives/${tr.dataset.id}`;
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && document.activeElement !== filter) { e.preventDefault(); filter.focus(); }
  });
}
