import test from "node:test";
import assert from "node:assert/strict";
import { MAP } from "./_paths.mjs";

const { createApi } = await import(MAP + "api.js");

function fakeFetch(handler) {
  const calls = [];
  const fn = async (url, init = {}) => {
    calls.push({ url, init });
    return handler(url, init);
  };
  fn.calls = calls;
  return fn;
}
const json = (status, body) => new Response(body == null ? null : JSON.stringify(body),
  { status, headers: { "content-type": "application/json" } });

test("get returns ok and parsed JSON", async () => {
  const api = createApi(fakeFetch(() => json(200, [{ id: 1 }])));
  assert.deepEqual(await api.get("/api/sites"), { ok: true, status: 200, data: [{ id: 1 }], error: null });
});

test("a missing endpoint (404) or disabled network (503) is not ok, never throws", async () => {
  const api = createApi(fakeFetch((url) => url.includes("layers")
    ? json(503, { error: "network disabled" }) : new Response("<h1>Not Found</h1>", { status: 404 })));
  const a = await api.get("/api/layers");
  assert.deepEqual([a.ok, a.status, a.error], [false, 503, "network disabled"]);
  const b = await api.get("/api/pois");
  assert.deepEqual([b.ok, b.status, b.data, b.error], [false, 404, null, "HTTP 404"]);
});

test("a network failure becomes status 0", async () => {
  const api = createApi(fakeFetch(() => { throw new TypeError("Failed to fetch"); }));
  const r = await api.get("/api/sites");
  assert.deepEqual([r.ok, r.status, r.error], [false, 0, "Network error"]);
});

test("post sends JSON and keeps the 409 body for the caller", async () => {
  const f = fakeFetch(() => json(409, { error: "nearby", nearby: [{ id: 1 }] }));
  const api = createApi(f);
  const r = await api.post("/api/dives/1/site", { site_id: 2 });
  assert.equal(f.calls[0].init.method, "POST");
  assert.equal(f.calls[0].init.headers["Content-Type"], "application/json");
  assert.equal(f.calls[0].init.body, JSON.stringify({ site_id: 2 }));
  assert.deepEqual([r.ok, r.status, r.data.nearby[0].id, r.error], [false, 409, 1, "nearby"]);
});

test("query builds a URL with encoded params and skips empty ones", () => {
  const api = createApi(fakeFetch(() => json(200, {})));
  assert.equal(api.url("/api/pois", { bbox: "1,2,3,4", q: "blue hole", kinds: "", x: null }),
    "/api/pois?bbox=1%2C2%2C3%2C4&q=blue+hole");
  assert.equal(api.url("/api/sites"), "/api/sites");
});

test("patch sends a JSON body; del sends DELETE and accepts an empty 204", async () => {
  const f = fakeFetch((url, init) => (init.method === "DELETE" ? new Response(null, { status: 204 }) : json(200, { id: 4 })));
  const api = createApi(f);
  assert.deepEqual(await api.patch("/api/sites/4", { name: "X" }), { ok: true, status: 200, data: { id: 4 }, error: null });
  assert.equal(f.calls[0].init.method, "PATCH");
  assert.equal(f.calls[0].init.body, JSON.stringify({ name: "X" }));
  assert.deepEqual(await api.del("/api/sites/4"), { ok: true, status: 204, data: null, error: null });
  assert.equal(f.calls[1].init.method, "DELETE");
});
