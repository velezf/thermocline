// Ocean overlay layers (GET /api/layers, docs/api.md `Layer`) -> MapLibre sources/layers.
import { convert } from "../units.js";
import { fieldTimeLabel } from "./particles.js";

// The time a layer row shows: the hour for hourly layers (Copernicus), else the date.
export function layerStamp(layer) {
  return layer.valid ? fieldTimeLabel(layer.valid) : layer.date ?? null;
}

const DEFAULT_OPACITY = 0.8;

export const layerId = (id) => `ocean-${id}`;

export function groupLayers(layers) {
  const groups = [];
  for (const layer of layers ?? []) {
    let g = groups.find((x) => x.group === layer.group);
    if (!g) groups.push((g = { group: layer.group, layers: [] }));
    g.layers.push(layer);
  }
  return groups;
}

export function sourceSpec(layer) {
  const spec = { type: "raster", tiles: layer.tiles, tileSize: layer.tileSize || 256 };
  if (layer.minzoom != null) spec.minzoom = layer.minzoom;
  if (layer.maxzoom != null) spec.maxzoom = layer.maxzoom;
  if (layer.attribution) spec.attribution = layer.attribution;
  return spec;
}

export function layerSpec(layer, state) {
  return {
    id: layerId(layer.id),
    type: "raster",
    source: layerId(layer.id),
    layout: { visibility: state.on ? "visible" : "none" },
    paint: { "raster-opacity": state.opacity },
  };
}

// {layerId: {on, opacity}}: keeps what the user chose, defaults layers seen for the first time.
export function reconcileState(prev, layers) {
  const next = {};
  for (const layer of layers ?? []) {
    next[layer.id] = prev[layer.id] ?? {
      on: Boolean(layer.default_on),
      opacity: layer.opacity ?? DEFAULT_OPACITY,
    };
  }
  return next;
}

export function legendGradient(legend) {
  const colors = legend?.colors ?? [];
  if (!colors.length) return null;
  const stops = colors.length === 1 ? [colors[0], colors[0]] : colors;
  const parts = stops.map((c, i) => `${c} ${Math.round((i / (stops.length - 1)) * 100)}%`);
  return `linear-gradient(90deg, ${parts.join(", ")})`;
}

const num = (x, digits) => String(Number(x.toFixed(digits)));

// The legend's end labels. Temperatures follow the units setting (units.js): imperial shows
// °F, and a change in temperature ("temperature_change", the SST anomaly) is only scaled.
// Current speeds are always knots, as on the dive sheet; wind speeds are knots for imperial.
export function legendLabels(legend, units = "metric") {
  const knots = legend?.unit === "m/s"
    && (legend.quantity === "current_speed" || (legend.quantity === "wind_speed" && units !== "metric"));
  if (knots) {
    const kn = convert.speed; // units.js: m/s to knots
    const digits = kn(legend.max) < 10 ? 1 : 0;
    return { min: num(kn(legend.min), digits), max: `${num(kn(legend.max), digits)} kn` };
  }
  if (legend?.unit === "°C" && units !== "metric") {
    const change = legend.quantity === "temperature_change";
    const f = (c) => String(Number((change ? (c * 9) / 5 : (c * 9) / 5 + 32).toFixed(change ? 1 : 0)));
    return { min: f(legend.min), max: `${f(legend.max)} °F` };
  }
  if (legend?.unit === "°C") return { min: num(legend.min, 1), max: `${num(legend.max, 1)} °C` };
  const unit = legend?.unit ? ` ${legend.unit}` : "";
  return { min: `${legend?.min ?? ""}`, max: `${legend?.max ?? ""}${unit}` };
}

export function anyTimed(layers) {
  return (layers ?? []).some((l) => l.time);
}
