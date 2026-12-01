// "Find dive spots here", on the map page and in the Inbox: POST /api/pois/fetch for the
// map's view, then a toast saying what came back, what was cut short and how many
// TheDiveAPI requests are left (ADR 0041). The wording lives in placing.js (pure, tested).
import { api } from "./api.js";
import { boundsToBbox } from "./geo.js";
import { findSpotsRequest, findSpotsSummary, findSpotsTone } from "./placing.js";

// `hiddenNote()` (optional) names kinds the page has switched off, so the toast can say why
// some of what was found isn't drawn.
export function wireFindSpots(button, { map, toast, after, hiddenNote }) {
  const label = button.textContent;
  button.addEventListener("click", async () => {
    let req;
    try {
      req = findSpotsRequest(boundsToBbox(map.getBounds().toArray()));
    } catch (err) {
      toast(err.message, { tone: "warn", ms: 5000 });
      return;
    }
    button.disabled = true;
    button.textContent = "Looking for dive spots…";
    const r = await api.post("/api/pois/fetch", req);
    button.disabled = false;
    button.textContent = label;
    if (!r.data?.fetched) {
      toast(r.status === 503 ? "Looking up dive spots needs the network, which is off." : `Could not look: ${r.error}`,
        { tone: "error", ms: 6000 });
      return;
    }
    const hidden = hiddenNote?.() ?? null;
    const tone = findSpotsTone(r.data);
    toast(hidden ? `${findSpotsSummary(r.data)} ${hidden}` : findSpotsSummary(r.data),
      { tone: hidden && tone === "ok" ? "warn" : tone, ms: 10000 });
    await after?.();
  });
}
