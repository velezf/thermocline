// The combined view (/combinations/<id>, ADR 0051): units, each log's own profile chart, and
// Split (DELETE /api/combinations/<id>), which keeps every log as its own dive.
import { getUnits } from "../units.js";
import { api, applyUnits, readJson, toast } from "./common.js";
import { drawProfileChart } from "./profilechart.js";

const units = await getUnits();
applyUnits(document, units);

const samples = readJson("session-samples") ?? {};
for (const chart of document.querySelectorAll(".profile-chart[data-dive-id]")) {
  drawProfileChart(chart, samples[chart.dataset.diveId] ?? [], units);
}

const split = document.querySelector('[data-action="split"]');
split?.addEventListener("click", async () => {
  const question = `Split No. ${split.dataset.numbers} back into separate dives?\n\n`
    + "Each log stays in your logbook as its own dive; nothing is lost.";
  if (!confirm(question)) return;
  split.disabled = true;
  try {
    await api("DELETE", split.dataset.url);
    location.href = "/logbook";
  } catch (err) {
    split.disabled = false;
    toast(`Not split: ${err.message}`, true);
  }
});
