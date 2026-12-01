// Small timing and HTML helpers. Timers are injectable so tests can drive time.

const realTimers = {
  setTimeout: (fn, ms) => globalThis.setTimeout(fn, ms),
  clearTimeout: (id) => globalThis.clearTimeout(id),
};

// Calls fn once, with the latest arguments, after `ms` without another call.
export function debounce(fn, ms, timers = realTimers) {
  let id = null;
  const debounced = (...args) => {
    if (id !== null) timers.clearTimeout(id);
    id = timers.setTimeout(() => {
      id = null;
      fn(...args);
    }, ms);
  };
  debounced.cancel = () => {
    if (id !== null) timers.clearTimeout(id);
    id = null;
  };
  return debounced;
}

// Calls fn at once, then at most once per `ms`, always delivering the trailing call.
export function throttle(fn, ms, timers = realTimers) {
  let cooling = false;
  let pending = null;
  const release = () => {
    if (pending) {
      const args = pending;
      pending = null;
      fn(...args);
      timers.setTimeout(release, ms);
    } else {
      cooling = false;
    }
  };
  return (...args) => {
    if (cooling) {
      pending = args;
      return;
    }
    cooling = true;
    fn(...args);
    timers.setTimeout(release, ms);
  };
}

const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

export function escapeHtml(value) {
  if (value == null) return "";
  return String(value).replace(/[&<>"']/g, (c) => ESCAPES[c]);
}

// A copy of `list` with `key` added if it was missing, removed if it was there.
export function toggleKey(list, key) {
  const items = [...(list ?? [])];
  return items.includes(key) ? items.filter((k) => k !== key) : [...items, key];
}
