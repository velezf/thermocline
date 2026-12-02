// Combined dives on the logbook list (ADR 0051): a combination is one row whose selection is
// every part. Pure: rows are {id, diveIds} as logbook.js reads them from the table.

// A row's dives: a combined row's parts (data-parts), else the row's own dive (data-id).
export function rowDiveIds({ id, parts }) {
  return parts ? parts.split(",").map(Number) : [Number(id)];
}

// The picked rows (row ids) as every dive in them, in list order.
export function diveIdsOf(rows, rowIds) {
  const picked = new Set([...rowIds].map(Number));
  return rows.filter((r) => picked.has(Number(r.id))).flatMap((r) => r.diveIds);
}

// Combine (the batch bar): two or more picked rows -> POST /api/combinations (docs/api.md).
export function combineRequest(rows, rowIds) {
  const picked = new Set([...rowIds].map(Number));
  if (rows.filter((r) => picked.has(Number(r.id))).length < 2) {
    throw new Error("Select two or more dives to combine.");
  }
  return { method: "POST", url: "/api/combinations", body: { dive_ids: diveIdsOf(rows, picked) } };
}

// How many logbook rows hold any of these dives: a trip's or course's size, counting a
// combination once.
export function rowCount(diveIds, rows) {
  const ids = new Set(diveIds);
  return rows.filter((r) => r.diveIds.some((id) => ids.has(id))).length;
}

// The question asked before combining `names` ("No. 41 and No. 42", "the 3 selected dives").
export function combineConfirm(names) {
  return `Combine ${names} into one dive on the log?\n\n`
    + "Each keeps its own record, profile and conditions; nothing is merged. Split undoes it.";
}
