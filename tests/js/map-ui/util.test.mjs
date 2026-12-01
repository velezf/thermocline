import test from "node:test";
import assert from "node:assert/strict";
import { MAP } from "./_paths.mjs";

const { debounce, throttle, escapeHtml } = await import(MAP + "util.js");

function fakeTimers() {
  let now = 0;
  let seq = 0;
  const pending = new Map();
  return {
    setTimeout(fn, ms) { const id = ++seq; pending.set(id, { fn, at: now + ms }); return id; },
    clearTimeout(id) { pending.delete(id); },
    advance(ms) {
      now += ms;
      for (const [id, t] of [...pending].sort((a, b) => a[1].at - b[1].at)) {
        if (t.at <= now) { pending.delete(id); t.fn(); }
      }
    },
    get pending() { return pending.size; },
  };
}

test("debounce calls once with the latest arguments after the quiet period", () => {
  const timers = fakeTimers();
  const calls = [];
  const d = debounce((x) => calls.push(x), 300, timers);
  d(1); timers.advance(100); d(2); timers.advance(100); d(3);
  assert.deepEqual(calls, []);
  timers.advance(299);
  assert.deepEqual(calls, []);
  timers.advance(1);
  assert.deepEqual(calls, [3]);
});

test("debounce.cancel drops the pending call", () => {
  const timers = fakeTimers();
  const calls = [];
  const d = debounce(() => calls.push(1), 50, timers);
  d(); d.cancel(); timers.advance(100);
  assert.deepEqual(calls, []);
  assert.equal(timers.pending, 0);
});

test("throttle runs at most once per interval and keeps the trailing call", () => {
  const timers = fakeTimers();
  const calls = [];
  const t = throttle((x) => calls.push(x), 1000, timers);
  t("a"); t("b"); t("c");
  assert.deepEqual(calls, ["a"]);
  timers.advance(1000);
  assert.deepEqual(calls, ["a", "c"]);
  timers.advance(5000);
  assert.deepEqual(calls, ["a", "c"]);
});

test("escapeHtml escapes markup and tolerates null", () => {
  assert.equal(escapeHtml(`<b a="1">'&'</b>`), "&lt;b a=&quot;1&quot;&gt;&#39;&amp;&#39;&lt;/b&gt;");
  assert.equal(escapeHtml(null), "");
  assert.equal(escapeHtml(42), "42");
});

// The layer panel remembers which sections are collapsed as a list of their names.
test("toggleKey adds a missing key, removes a present one, and leaves the list untouched", async () => {
  const util = await import(MAP + "util.js");
  const list = ["ocean"];
  assert.deepEqual(util.toggleKey(list, "ships"), ["ocean", "ships"]);
  assert.deepEqual(util.toggleKey(["ocean", "ships"], "ocean"), ["ships"]);
  assert.deepEqual(list, ["ocean"]);
  assert.deepEqual(util.toggleKey(null, "reefs"), ["reefs"]);
});
