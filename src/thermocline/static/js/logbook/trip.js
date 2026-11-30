// Trips: the list page (/trips: start a trip) and a trip's journal page (/trips/<id>).
import { getUnits } from "../units.js";
import { applyUnits, readJson, api } from "./common.js";
import { wireGroupPage, wireNewForm } from "./group.js";

const units = await getUnits();
applyUnits(document, units);

wireNewForm(document.getElementById("new-trip"), async (form) => {
  const trip = await api("POST", "/api/trips", { name: form.elements.name.value.trim() });
  return `/trips/${trip.id}`;
});

const trip = readJson("trip-data");
if (trip) {
  wireGroupPage(trip, {
    url: `/api/trips/${trip.id}`, noun: "trip", section: "Trips", listHref: "/trips", deleteAction: "delete-trip",
  });
}
