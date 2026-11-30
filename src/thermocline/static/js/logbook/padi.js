// PADI's courses and specialty dives: suggestions for course names and dive tags. Course
// names and tags stay free text, so other agencies' courses and your own tags work too
// (ADR 0031). Checked against padi.com's specialty catalogue, 2026-11-30.

// Specialty dive types as short tags, each with the PADI specialty course it belongs to.
// Deep and Navigation are the two required Advanced Open Water adventure dives.
export const SPECIALTIES = [
  { tag: "Deep", course: "Deep Diver" },
  { tag: "Navigation", course: "Underwater Navigator" },
  { tag: "Night", course: "Night Diver" },
  { tag: "Drift", course: "Drift Diver" },
  { tag: "Wreck", course: "Wreck Diver" },
  { tag: "Boat", course: "Boat Diver" },
  { tag: "Buoyancy", course: "Peak Performance Buoyancy" },
  { tag: "Search & recovery", course: "Search and Recovery Diver" },
  { tag: "Dry suit", course: "Dry Suit Diver" },
  { tag: "Nitrox", course: "Enriched Air Diver" },
  { tag: "Photo", course: "Digital Underwater Photographer" },
  { tag: "Naturalist", course: "Underwater Naturalist" },
  { tag: "Fish ID", course: "Fish Identification" },
  { tag: "Dive Against Debris", course: "Dive Against Debris" },
  { tag: "Sidemount", course: "Sidemount Diver" },
  { tag: "Self-reliant", course: "Self-Reliant Diver" },
  { tag: "Altitude", course: "Altitude Diver" },
  { tag: "Ice", course: "Ice Diver" },
  { tag: "Cavern", course: "Cavern Diver" },
  { tag: "DPV", course: "Diver Propulsion Vehicle" },
  { tag: "Full face mask", course: "Full Face Mask Diver" },
  { tag: "Shark conservation", course: "AWARE Shark Conservation" },
  { tag: "Coral reef conservation", course: "Coral Reef Conservation" },
];

const CORE_COURSES = [
  "Discover Scuba Diving", "Open Water Diver", "Adventure Diver", "Advanced Open Water Diver",
  "Rescue Diver", "Master Scuba Diver", "Divemaster", "ReActivate",
];

// Course names offered when naming a course: the core ladder, then the specialties.
export const COURSES = [...CORE_COURSES, ...SPECIALTIES.map((s) => s.course)];
