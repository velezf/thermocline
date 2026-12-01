// "Find dive spots here", on the map page and in the Inbox: POST /api/pois/fetch for the
// map's view, then a toast saying what came back, what was cut short and how many
// TheDiveAPI requests are left (ADR 0041). The wording lives in placing.js (pure, tested).
import { api } from "./api.js";
import { boundsToBbox } from "./geo.js";
import { findSpotsRequest, findSpotsSummary, findSpotsTone } from "./placing.js";

export function wireFindSpots(button, { map, toast, after }) {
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
    toast(findSpotsSummary(r.data), { tone: findSpotsTone(r.data), ms: 10000 });
    await after?.();
  });
}
