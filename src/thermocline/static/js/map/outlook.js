// Dive outlook strip for the site panel (ADR 0050): one chip per day coloured by level, the day's
// label and reasons on hover or tap, and the site's exposure in words. The API sends SI values and
// unit-free notes (docs/api.md, "Dive outlook"); the lines are written here with units.js.
import { convert, fmt } from "../units.js";
import { api as defaultApi } from "./api.js";
import { el } from "./ui.js";

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export const levelClass = (level) => `outlook-l${level}`;

const utcDate = (iso) => new Date(`${iso}T00:00:00Z`);
export const dayName = (iso) => { const d = utcDate(iso); return `${DAYS[d.getUTCDay()]} ${d.getUTCDate()}`; };
export const dayLong = (iso) => `${dayName(iso)} ${MONTHS[utcDate(iso).getUTCMonth()]}`;

// Wind in knots for imperial and m/s for metric, as the wind legend (layers.js); currents in knots.
function windSpeed(ms, units) {
  return units === "metric" ? `${ms.toFixed(1)} m/s` : `${Math.round(convert.speed(ms))} kn`;
}

const QUANTITY = {
  wind: (f, units) => `Wind ${f.from_compass} ${windSpeed(f.speed_ms, units)}`,
  waves: (f, units) => `Waves ${fmt.depth(f.height_m, units, units === "metric" ? 1 : 0)} at ${Math.round(f.period_s)} s from ${f.from_compass}`,
  current: (f) => `Current ${fmt.knots(f.speed_ms)}`,
};

// "Wind ENE 16 kn, onshore here"; "" when the day has no such factor.
export function reasonLine(reason, factors, units) {
  const f = factors?.[reason.factor];
  const quantity = QUANTITY[reason.factor];
  if (!f || !quantity) return "";
  return [quantity(f, units), ...(reason.notes ?? [])].join(", ");
}

export function chipModel(day, units) {
  const faded = day.confidence !== "confident";
  const lines = day.reasons.map((r) => reasonLine(r, day.factors, units)).filter(Boolean);
  const head = `${dayLong(day.date)}: ${day.label}${faded ? " (less certain)" : ""}`;
  return { cls: levelClass(day.level), faded, text: dayName(day.date), label: day.label, lines, title: [head, ...lines].join("\n") };
}

export function outlookModel(data, units) {
  const chips = (data.days ?? []).map((d) => chipModel(d, units));
  const missing = (data.missing ?? []).map((key) => `No ${key}: ${data.sources?.[key]?.reason ?? "unavailable"}`);
  const inland = Boolean(data.exposure?.inland);
  return { exposure: data.exposure?.text ?? null, chips, missing, empty: chips.length || inland ? null : "No forecast days to show." };
}

export function errorNote(r) {
  return r.status === 503 ? "Outlook offline (network disabled)." : "Outlook unavailable.";
}

// The strip for one site: an element that fills itself once the outlook arrives.
export function outlookStrip(siteId, { units, api = defaultApi } = {}) {
  const detail = el("p", { class: "outlook-detail", hidden: true });
  const node = el("section", { class: "outlook", "aria-label": "Dive outlook" },
    el("h3", {}, "Dive outlook"), el("p", { class: "muted small" }, "Loading the outlook…"));
  api.get(`/api/outlook/sites/${siteId}`).then((r) => {
    if (!r.ok || !r.data) {
      node.replaceChildren(el("h3", {}, "Dive outlook"), el("p", { class: "muted small" }, errorNote(r)));
      return;
    }
    const m = outlookModel(r.data, units);
    const show = (chip, button) => {
      for (const b of node.querySelectorAll(".outlook-day")) b.setAttribute("aria-pressed", String(b === button));
      detail.replaceChildren(el("strong", {}, `${chip.text}: ${chip.label}`), ...chip.lines.map((l) => [el("br"), l]));
      detail.hidden = false;
    };
    const chips = m.chips.map((chip) => {
      const button = el("button", { type: "button", class: `outlook-day ${chip.cls}${chip.faded ? " faded" : ""}`,
        title: chip.title, "aria-pressed": "false" }, chip.text);
      button.addEventListener("click", () => show(chip, button));
      return button;
    });
    node.replaceChildren(...[ // replaceChildren would write a null as the text "null"
      el("h3", {}, "Dive outlook"),
      chips.length ? el("div", { class: "outlook-strip" }, chips) : null,
      detail,
      m.empty ? el("p", { class: "muted small" }, m.empty) : null,
      m.exposure ? el("p", { class: "outlook-exposure small" }, m.exposure) : null,
      ...m.missing.map((t) => el("p", { class: "muted small" }, t)),
    ].filter(Boolean));
  });
  return node;
}
