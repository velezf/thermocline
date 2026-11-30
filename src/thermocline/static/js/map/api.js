// fetch wrapper that never throws: every call resolves to {ok, status, data, error}.
// status 0 = network failure. Missing endpoints (404) and disabled network (503) are
// ordinary answers, so pages can hide a layer group instead of breaking.

async function readBody(resp) {
  const text = await resp.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

export function createApi(fetchImpl = (...a) => globalThis.fetch(...a)) {
  async function request(method, path, body) {
    const init = { method, headers: { Accept: "application/json" } };
    if (body !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }
    let resp;
    try {
      resp = await fetchImpl(path, init);
    } catch {
      return { ok: false, status: 0, data: null, error: "Network error" };
    }
    const data = await readBody(resp);
    const error = resp.ok ? null : data?.error || `HTTP ${resp.status}`;
    return { ok: resp.ok, status: resp.status, data, error };
  }

  function url(path, params = {}) {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined && v !== "") q.set(k, v);
    const s = q.toString();
    return s ? `${path}?${s}` : path;
  }

  return {
    url,
    get: (path, params) => request("GET", url(path, params)),
    post: (path, body) => request("POST", path, body),
    patch: (path, body) => request("PATCH", path, body),
    del: (path) => request("DELETE", path),
  };
}

export const api = createApi();
