// Ocean overlay layers (GET /api/layers, docs/api.md `Layer`) -> MapLibre sources/layers.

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

export function legendLabels(legend) {
  const unit = legend?.unit ? ` ${legend.unit}` : "";
  return { min: `${legend?.min ?? ""}`, max: `${legend?.max ?? ""}${unit}` };
}

export function anyTimed(layers) {
  return (layers ?? []).some((l) => l.time);
}
