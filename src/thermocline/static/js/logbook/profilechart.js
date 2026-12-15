// A dive's profile chart in a container: the SVG from buildProfile (profile.js), a hover
// readout, and a redraw when the container's width changes. Used by the dive sheet and by the
// combined view, one chart per log (ADR 0051). Beside the profile, on the same depth scale,
// a panel draws temperature by depth, and a band marks the thermocline across both when the
// dive passed through one (thermocline.js, ADR 0063).
import { display } from "./edit.js";
import { buildProfile, nearestIndex, readout } from "./profile.js";
import { buildDepthPanel, describeWater, findThermocline, tempAtDepth, tempByDepth } from "./thermocline.js";

const SVG = "http://www.w3.org/2000/svg";
const TEMP_AXIS_W = 46; // right of the plot: the labels of the temperature-over-time axis
const PANEL_GAP = 12; // between those labels and the by-depth panel
const PANEL_PAD = 8; // right of the panel
let drawn = 0; // numbers each chart's gradient: a page may hold several charts

function draw(chart, samples, units, others) {
  const width = Math.max(320, Math.round(chart.clientWidth || 800));
  const height = Math.round(Math.min(300, Math.max(190, width * 0.33)));
  const curve = tempByDepth(samples);
  const panelW = curve.length ? Math.round(Math.min(170, Math.max(76, width * 0.19))) : 0;
  const margin = { top: 24, right: TEMP_AXIS_W + (panelW ? PANEL_GAP + panelW + PANEL_PAD : 0), bottom: 26, left: 46 };
  const plotW = width - margin.left - margin.right;
  const maxTimeTicks = Math.max(3, Math.min(8, Math.floor(plotW / 44)));
  const p = buildProfile(samples, { width, height, margin, units, maxTimeTicks, others });
  if (p.empty) { chart.innerHTML = '<p class="profile-empty">No depth samples for this dive.</p>'; return; }
  const { x0, x1, y0, y1 } = p.plot;
  const thermo = findThermocline(curve);
  const px0 = x1 + TEMP_AXIS_W + PANEL_GAP, px1 = width - PANEL_PAD;
  const panel = panelW ? buildDepthPanel(curve, thermo, { x0: px0, x1: px1, y: p.y, units }) : null;
  const note = describeWater(curve, thermo, units);
  const gradient = `pf-tz-${++drawn}`;
  const parts = [];
  if (panel) {
    // the line takes its colour from its temperature: cold at the panel's left, warm at its right
    parts.push(`<defs><linearGradient id="${gradient}" gradientUnits="userSpaceOnUse" x1="${px0}" x2="${px1}" y1="0" y2="0">` +
      `<stop offset="0" class="pf-stop-cold"/><stop offset="1" class="pf-stop-warm"/></linearGradient></defs>`);
  }
  for (const b of p.bands) {
    parts.push(`<rect class="pf-band-${b.kind}" x="${b.x0}" y="${y0}" width="${Math.max(1, b.x1 - b.x0)}" height="${y1 - y0}"/>`);
  }
  if (panel?.band) {
    const { y0: top, y1: bottom } = panel.band;
    const tall = bottom - top >= 16;
    const labelY = tall ? (top + bottom) / 2 + 3 : top - y0 >= 14 ? top - 4 : bottom + 11;
    parts.push(`<rect class="pf-thermo-band" x="${x0}" y="${top}" width="${px1 - x0}" height="${Math.max(2, bottom - top)}"/>`);
    // on a narrow plot the word would sit on the profile; the sentence under the chart says it
    if (plotW >= 220) parts.push(`<text class="pf-thermo-label" x="${x1 - 6}" y="${labelY}" text-anchor="end">thermocline</text>`);
  }
  for (const t of p.yTicks) parts.push(`<line class="pf-grid" x1="${x0}" x2="${x1}" y1="${t.y}" y2="${t.y}"/>`);
  for (const t of p.xTicks) parts.push(`<line class="pf-grid" x1="${t.x}" x2="${t.x}" y1="${y0}" y2="${y1}" opacity=".5"/>`);
  parts.push(`<path class="pf-area" d="${p.depthArea}"/>`, `<path class="pf-depth" d="${p.depthLine}"/>`);
  p.otherLines.forEach((d, i) => { if (d) parts.push(`<path class="pf-buddy pf-buddy-${i % 3}" d="${d}"/>`); });
  if (p.tempLine) parts.push(`<path class="pf-temp" d="${p.tempLine}"/>`);

  const axis = [`<g class="pf-axis">`];
  for (const t of p.yTicks) axis.push(`<text x="${x0 - 6}" y="${t.y + 3}" text-anchor="end">${t.label}</text>`);
  axis.push(`<text class="pf-unit" x="${x0 - 6}" y="${y0 - 11}" text-anchor="end">${p.unit}</text>`);
  for (const t of p.xTicks) axis.push(`<text x="${t.x}" y="${y1 + 15}" text-anchor="middle">${t.label}</text>`);
  axis.push(`<text class="pf-unit" x="${x0}" y="${height - 1}" text-anchor="start">min</text>`);
  axis.push(`</g>`);
  if (p.tempTicks.length) {
    axis.push(`<g class="pf-axis pf-temp-axis">`);
    for (const t of p.tempTicks) axis.push(`<text x="${x1 + 6}" y="${t.y + 3}">${t.label}</text>`);
    axis.push(`<text class="pf-unit" x="${x1 + 6}" y="${y0 - 11}">${p.tempUnit}</text></g>`);
  }
  parts.push(...axis);

  if (panel) {
    for (const t of p.yTicks) parts.push(`<line class="pf-grid" x1="${px0}" x2="${px1}" y1="${t.y}" y2="${t.y}"/>`);
    for (const t of panel.ticks) parts.push(`<line class="pf-grid" x1="${t.x}" x2="${t.x}" y1="${y0}" y2="${y1}" opacity=".5"/>`);
    parts.push(`<path class="pf-tz" stroke="url(#${gradient})" d="${panel.line}"/>`, `<g class="pf-axis pf-tz-axis">`);
    for (const t of panel.ticks) parts.push(`<text x="${t.x}" y="${y1 + 15}" text-anchor="middle">${t.label}</text>`);
    parts.push(
      `<text class="pf-unit" x="${px0}" y="${y0 - 11}">by depth</text>`,
      `<text class="pf-unit" x="${px0}" y="${height - 1}">${panel.unit}</text></g>`,
      `<line class="pf-zline" x1="${px0}" x2="${px1}" y1="0" y2="0" visibility="hidden"/>`,
      `<circle class="pf-zdot" r="4" visibility="hidden"/>`,
    );
  }

  const d = p.deepest;
  parts.push(
    `<circle class="pf-max" cx="${d.x}" cy="${d.y}" r="3.5"/>`,
    `<text class="pf-max-label" x="${Math.min(d.x + 7, x1 - 4)}" y="${d.y + 14}" text-anchor="${d.x > x1 - 60 ? "end" : "start"}">${display("depth", d.depth_m, units)}</text>`,
    `<line class="pf-cursor" x1="0" x2="0" y1="${y0}" y2="${y1}" visibility="hidden"/>`,
    `<circle class="pf-dot" r="4" visibility="hidden"/>`,
    `<rect class="pf-hit" x="${x0}" y="${y0}" width="${x1 - x0}" height="${y1 - y0}"/>`,
  );

  const max = display("depth", d.depth_m, units);
  chart.innerHTML =
    `<svg xmlns="${SVG}" viewBox="0 0 ${width} ${height}" role="img">${parts.join("")}</svg>` +
    `<div class="pf-readout" hidden></div>`;
  chart.querySelector("svg").setAttribute("aria-label", `Depth profile, maximum ${max}.${note ? ` ${note}` : ""}`);
  if (note) {
    const line = document.createElement("p");
    line.className = "pf-note";
    line.textContent = note;
    chart.append(line);
  }
  wireHover(chart, p, samples, units, panel && { ...panel, curve });
}

function wireHover(host, p, samples, units, panel) {
  const svg = host.querySelector("svg"), hit = svg.querySelector(".pf-hit");
  const cursor = svg.querySelector(".pf-cursor"), dot = svg.querySelector(".pf-dot");
  const zline = svg.querySelector(".pf-zline"), zdot = svg.querySelector(".pf-zdot");
  const box = host.querySelector(".pf-readout");
  const t0 = samples[0].t_s, t1 = samples.at(-1).t_s;
  const { x0, x1 } = p.plot;

  const show = (e) => {
    const rect = svg.getBoundingClientRect();
    const mx = ((e.clientX - rect.left) / rect.width) * p.width;
    const t = t0 + ((mx - x0) / (x1 - x0)) * (t1 - t0);
    const s = samples[nearestIndex(samples, t)];
    const sx = p.x(s.t_s);
    cursor.setAttribute("x1", sx); cursor.setAttribute("x2", sx);
    cursor.setAttribute("visibility", "visible");
    if (s.depth_m != null) {
      dot.setAttribute("cx", sx); dot.setAttribute("cy", p.y(s.depth_m));
      dot.setAttribute("visibility", "visible");
      if (panel) { // the same depth on the by-depth panel
        const zy = p.y(s.depth_m);
        zline.setAttribute("y1", zy); zline.setAttribute("y2", zy);
        zdot.setAttribute("cx", panel.tx(tempAtDepth(panel.curve, s.depth_m))); zdot.setAttribute("cy", zy);
        zline.setAttribute("visibility", "visible"); zdot.setAttribute("visibility", "visible");
      }
    }
    const r = readout(s, units);
    const rows = [["", `${r.time} · ${r.depth}`], ["temp", r.temp], ["NDL", r.ndl], ["tank", r.pressure], ["ppO₂", r.ppo2]];
    box.replaceChildren(...rows.filter(([, v]) => v).map(([k, v], i) => {
      const line = document.createElement("div");
      if (i === 0) { const b = document.createElement("b"); b.textContent = v; line.append(b); }
      else line.textContent = `${k} ${v}`;
      return line;
    }));
    box.hidden = false;
    const px = (sx / p.width) * rect.width;
    box.style.left = `${Math.min(Math.max(px, 70), rect.width - 70)}px`;
  };
  const hide = () => {
    box.hidden = true;
    cursor.setAttribute("visibility", "hidden");
    dot.setAttribute("visibility", "hidden");
    zline?.setAttribute("visibility", "hidden");
    zdot?.setAttribute("visibility", "hidden");
  };
  hit.addEventListener("pointermove", show);
  hit.addEventListener("pointerdown", show);
  hit.addEventListener("pointerleave", hide);
}

// Draw `samples` (SI, sorted by t_s) into `chart`; nothing when there are none (the
// server-rendered "no samples" note stays). `others`: buddies' depth lines (profile.js).
export function drawProfileChart(chart, samples, units, others = []) {
  if (!chart || !samples.length) return;
  draw(chart, samples, units, others);
  if (!("ResizeObserver" in window)) return;
  let lastWidth = chart.clientWidth;
  new ResizeObserver(() => {
    if (Math.abs(chart.clientWidth - lastWidth) > 8) { lastWidth = chart.clientWidth; draw(chart, samples, units, others); }
  }).observe(chart);
}
