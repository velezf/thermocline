import { test } from "node:test";
import assert from "node:assert/strict";
import { areaRequest } from "../../../src/thermocline/static/js/logbook/areas.js";

const AREAS = [{ area: "Bonaire", country: "Netherlands" }, { area: "Key Largo", country: "United States" }];

test("areaRequest: an existing area (any case) keeps its spelling and brings its country", () => {
  assert.deepEqual(areaRequest({ area: " key largo " }, [3, 5], AREAS),
    { site_ids: [3, 5], area: "Key Largo", country: "United States" });
});

test("areaRequest: a new area is sent as typed, and each site keeps its country", () => {
  assert.deepEqual(areaRequest({ area: " Islamorada " }, [7], AREAS), { site_ids: [7], area: "Islamorada" });
});

test("areaRequest: it needs a name and at least one site", () => {
  assert.throws(() => areaRequest({ area: "  " }, [1], AREAS), /name/i);
  assert.throws(() => areaRequest({ area: "Bonaire" }, [], AREAS), /site/i);
});
