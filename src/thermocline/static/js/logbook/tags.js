// Dive tags (`dive.tags`, comma-separated free text): add/remove one, and the chips to
// offer: your own tags by use, then PADI specialty dives (ADR 0031). Pure.
import { normalizeTags } from "./edit.js";
import { SPECIALTIES } from "./padi.js";

export const splitTags = (tags) => normalizeTags(tags ?? "").split(", ").filter(Boolean);

export const hasTag = (tags, tag) => splitTags(tags).some((t) => t.toLowerCase() === String(tag).toLowerCase());

// `tag` removed if present (any case), else added at the end -> normalized tags.
export function toggleTag(tags, tag) {
  const t = String(tag ?? "").trim();
  const list = splitTags(tags);
  if (!t) return list.join(", ");
  const kept = list.filter((x) => x.toLowerCase() !== t.toLowerCase());
  return (kept.length < list.length ? kept : [...list, t]).join(", ");
}

// yours: [{tag, count}] most used first (the server's order) -> chips to offer, leaving out
// tags already in `current`: [{tag, kind: "yours"}] then [{tag, kind: "specialty", course}].
// Your spelling wins when a specialty matches one of your tags.
export function tagSuggestions({ current = "", yours = [] }) {
  const taken = new Set(splitTags(current).map((t) => t.toLowerCase()));
  const out = [];
  for (const { tag } of yours) {
    if (taken.has(tag.toLowerCase())) continue;
    taken.add(tag.toLowerCase());
    out.push({ tag, kind: "yours" });
  }
  for (const { tag, course } of SPECIALTIES) {
    if (taken.has(tag.toLowerCase())) continue;
    out.push({ tag, kind: "specialty", course });
  }
  return out;
}
