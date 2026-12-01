import test from "node:test";
import assert from "node:assert/strict";
import { MAP } from "./_paths.mjs";

const F = await import(MAP + "sitefilter.js").catch(() => ({}));

// Just enough of MapLibre's expression evaluation for these filters.
function evaluate(expr, props) {
  if (!Array.isArray(expr)) return expr;
  const [op, ...args] = expr;
  const v = (a) => evaluate(a, props);
  switch (op) {
    case "get": return props[args[0]] ?? null;
    case "coalesce": return args.map(v).find((x) => x != null) ?? null;
    case ">": return v(args[0]) > v(args[1]);
    case "!": return !v(args[0]);
    case "any": return args.some(v);
    case "boolean": return typeof v(args[0]) === "boolean" ? v(args[0]) : v(args[1]);
    default: throw new Error(`unexpected operator ${op}`);
  }
}

// The rule this bug broke. MapLibre reads a comparison whose operands are not arrays as the
// legacy filter syntax, which wants a property name first: ["==", 1, 0] is rejected
// ("filter[1]: string expected, number found") and the layer keeps its old filter.
function maplibreAccepts(filter) {
  if (!Array.isArray(filter)) return typeof filter === "boolean";
  const [op, ...args] = filter;
  if (["==", "!=", "<", "<=", ">", ">="].includes(op) && args.length === 2 && !args.some(Array.isArray)) {
    return typeof args[0] === "string";
  }
  return args.every((a) => !Array.isArray(a) || maplibreAccepts(a));
}

const SITES = [
  { id: 1, name: "Molasses Reef", dive_count: 6 },
  { id: 2, name: "Karpata", dive_count: 0 }, // wishlist only
  { id: 3, name: "Bari Reef" }, // no dive_count: counts as none
];
const shown = (filter) => SITES.filter((s) => evaluate(filter, s)).map((s) => s.id);
const COMBOS = [
  { dived: true, wishlist: true }, { dived: false, wishlist: true },
  { dived: true, wishlist: false }, { dived: false, wishlist: false },
];

test("siteFilters: with both shown, every site has a dot and dived sites a halo", () => {
  const f = F.siteFilters({ dived: true, wishlist: true });
  assert.deepEqual(shown(f.sites), [1, 2, 3]);
  assert.deepEqual(shown(f.halo), [1]);
});

test("siteFilters: hiding dived sites hides their dots and their halos", () => {
  const f = F.siteFilters({ dived: false, wishlist: true });
  assert.deepEqual(shown(f.sites), [2, 3]);
  assert.deepEqual(shown(f.halo), []);
});

test("siteFilters: hiding the wishlist keeps dived sites with their halos", () => {
  const f = F.siteFilters({ dived: true, wishlist: false });
  assert.deepEqual(shown(f.sites), [1]);
  assert.deepEqual(shown(f.halo), [1]);
});

test("siteFilters: hiding both shows no site at all", () => {
  const f = F.siteFilters({ dived: false, wishlist: false });
  assert.deepEqual(shown(f.sites), []);
  assert.deepEqual(shown(f.halo), []);
});

test("siteFilters: every filter is one MapLibre accepts", () => {
  for (const c of COMBOS) {
    const f = F.siteFilters(c);
    assert.ok(maplibreAccepts(f.sites), `sites ${JSON.stringify(c)}: ${JSON.stringify(f.sites)}`);
    assert.ok(maplibreAccepts(f.halo), `halo ${JSON.stringify(c)}: ${JSON.stringify(f.halo)}`);
  }
});

test("the old always-false halo filter is one MapLibre rejects", () => {
  assert.equal(maplibreAccepts(["==", 1, 0]), false);
});
