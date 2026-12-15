// "Dived with Ben?" on a dive's sheet, the combined view and the Buddies page: each answer is
// POST /api/dives/<id>/together (docs/api.md, "Buddies").
import { api } from "../logbook/common.js";

for (const box of document.querySelectorAll(".together-ask")) {
  const { dive, other } = box.dataset;
  for (const button of box.querySelectorAll("[data-together]")) {
    button.addEventListener("click", async () => {
      const yes = button.dataset.together === "yes";
      const { name } = button.dataset;
      if (name && !confirm(`Say you didn't do this dive with ${name}? You won't be asked about it again.`)) return;
      button.disabled = true;
      try {
        await api("POST", `/api/dives/${dive}/together`, { dive_id: Number(other), together: yes });
        location.reload();
      } catch (err) {
        box.querySelector(".status").textContent = `Not saved: ${err.message}`;
        button.disabled = false;
      }
    });
  }
}
