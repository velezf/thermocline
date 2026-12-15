// "Who can see this": the select and the journal checkbox on a dive's and a trip's page
// (ADRs 0057, 0067). patch(body) saves and may throw.
import { toast } from "../logbook/common.js";

export function wireSharing(audience, notesShared, patch) {
  const sync = () => { notesShared.disabled = audience.value === "private"; };
  async function share(control, body, undo) {
    control.disabled = true;
    try {
      await patch(body);
      toast("Saved");
    } catch (err) {
      undo();
      toast(`Not saved: ${err.message}`, true);
    } finally {
      control.disabled = false;
      sync();
    }
  }
  let shownTo = audience.value;
  audience.addEventListener("change", async () => {
    await share(audience, { audience: audience.value }, () => { audience.value = shownTo; });
    shownTo = audience.value;
  });
  notesShared.addEventListener("change", () => share(notesShared, { notes_shared: notesShared.checked },
    () => { notesShared.checked = !notesShared.checked; }));
  sync();
}
