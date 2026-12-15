// A buddy's dives and trips (/buddies/<id>, .../dives/<id>, .../trips/<id>): read-only, in your own units.
import { getUnits } from "../units.js";
import { applyUnits, readJson } from "../logbook/common.js";
import { renderMarkdown } from "../logbook/markdown.js";
import { drawProfileChart } from "../logbook/profilechart.js";

const units = await getUnits();
applyUnits(document, units);

const chart = document.getElementById("profile-chart");
if (chart) drawProfileChart(chart, readJson("dive-samples") ?? [], units);

// Someone else's text: renderMarkdown escapes everything and writes only its own tags.
const journal = document.getElementById("buddy-journal");
if (journal) journal.innerHTML = renderMarkdown(journal.textContent);
