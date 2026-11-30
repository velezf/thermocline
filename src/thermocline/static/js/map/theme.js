// Theme colours come from base.css :root; MapLibre paint needs concrete values, so read them.
const NAMES = ["abyss", "deep", "mid", "shallow", "foam", "muted", "accent", "wish", "danger"];

export function cssVar(name, root = document.documentElement) {
  return getComputedStyle(root).getPropertyValue(name).trim();
}

export function themeColors() {
  return Object.fromEntries(NAMES.map((n) => [n, cssVar(`--${n}`)]));
}
