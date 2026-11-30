// Tiny DOM helpers shared by the pages.

// el("a", {href: "/x", class: "chip", onclick: fn}, "text", childNode)
export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
    else if (k === "class") node.className = v;
    else if (k === "dataset") Object.assign(node.dataset, v);
    else if (v === true) node.setAttribute(k, "");
    else node.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c == null || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

// Quiet one-line notes ("Live ships unavailable") collected under the layer panel.
export function createNotes(container) {
  const notes = new Map();
  const render = () => {
    container.replaceChildren(...[...notes.values()].map((t) => el("span", { class: "note" }, t)));
    container.hidden = notes.size === 0;
  };
  render();
  return {
    set(key, text) {
      if (text) notes.set(key, text);
      else notes.delete(key);
      render();
    },
  };
}

export function createToast(node) {
  let timer = null;
  return (message, { tone = "info", ms = 3500 } = {}) => {
    node.textContent = message;
    node.dataset.tone = tone;
    node.hidden = false;
    clearTimeout(timer);
    timer = setTimeout(() => { node.hidden = true; }, ms);
  };
}

export function storage(key, fallback) {
  try {
    const v = localStorage.getItem(`thermocline.${key}`);
    return v == null ? fallback : JSON.parse(v);
  } catch {
    return fallback;
  }
}

export function store(key, value) {
  try {
    localStorage.setItem(`thermocline.${key}`, JSON.stringify(value));
  } catch {
    /* private mode: preferences just do not persist */
  }
}
