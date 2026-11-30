// A small, safe Markdown subset for journals. Every character of input is escaped;
// only the tags this file writes reach the page.
// Blocks: # headings, paragraphs (single newline -> <br>), - / * / + lists, 1. lists,
// > blockquotes, --- rules. Inline: `code`, **bold** / __bold__, *italic* / _italic_,
// [text](url) with http(s), mailto, /path, ./path, ../path or #anchor URLs only.

const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

export function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ESC[c]);
}

const SAFE_URL = /^(https?:\/\/|mailto:|\/(?!\/)|\.{1,2}\/|#)/i;

function emphasis(escaped) {
  return escaped
    .replace(/\*\*\*(?=\S)(.+?)\*\*\*/g, "<em><strong>$1</strong></em>")
    .replace(/\*\*(?=\S)(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^\w])__(?=\S)(.+?)__(?![\w])/g, "$1<strong>$2</strong>")
    .replace(/\*(?=\S)(.+?)\*/g, "<em>$1</em>")
    .replace(/(^|[^\w])_(?=\S)(.+?)_(?![\w])/g, "$1<em>$2</em>");
}

// Code spans and links become placeholders (NUL + index + NUL) so that emphasis never
// reaches inside them; NULs are stripped from the input first so none can be forged.
function inline(raw) {
  const held = [];
  const hold = (html) => `\u0000${held.push(html) - 1}\u0000`;
  let s = raw
    .replace(/`([^`\n]+)`/g, (_, code) => hold(`<code>${escapeHtml(code)}</code>`))
    .replace(/\[([^\]\n]+)\]\(((?:[^()\s]|\([^()\s]*\))+)\)/g, (whole, text, url) =>
      SAFE_URL.test(url)
        ? hold(`<a href="${escapeHtml(url)}" rel="noopener noreferrer">${emphasis(escapeHtml(text))}</a>`)
        : hold(emphasis(escapeHtml(text))),
    );
  s = emphasis(escapeHtml(s));
  return s.replace(/\u0000(\d+)\u0000/g, (_, i) => held[Number(i)]);
}

const HEADING = /^(#{1,6})\s+(.*?)\s*#*\s*$/;
const RULE = /^\s{0,3}([-*_])(\s*\1){2,}\s*$/;
const UL = /^\s{0,3}[-*+]\s+(.*)$/;
const OL = /^\s{0,3}\d{1,9}[.)]\s+(.*)$/;
const QUOTE = /^\s{0,3}>\s?(.*)$/;

export function renderMarkdown(src) {
  if (src == null) return "";
  const lines = String(src).replace(/\u0000/g, "").replace(/\r\n?/g, "\n").split("\n");
  const out = [];
  let para = []; // raw lines of the open paragraph
  let list = null; // { tag, items }
  let quote = []; // raw lines of the open blockquote

  const flushPara = () => {
    if (para.length) out.push(`<p>${para.map(inline).join("<br>")}</p>`);
    para = [];
  };
  const flushList = () => {
    if (list) out.push(`<${list.tag}>${list.items.map((i) => `<li>${inline(i)}</li>`).join("")}</${list.tag}>`);
    list = null;
  };
  const flushQuote = () => {
    if (quote.length) out.push(`<blockquote><p>${quote.map(inline).join("<br>")}</p></blockquote>`);
    quote = [];
  };
  const flushAll = () => { flushPara(); flushList(); flushQuote(); };

  for (const line of lines) {
    let m;
    if (!line.trim()) {
      flushAll();
    } else if ((m = HEADING.exec(line))) {
      flushAll();
      const n = m[1].length;
      out.push(`<h${n}>${inline(m[2])}</h${n}>`);
    } else if (RULE.test(line)) {
      flushAll();
      out.push("<hr>");
    } else if ((m = UL.exec(line)) || (m = OL.exec(line))) {
      const tag = UL.test(line) ? "ul" : "ol";
      flushPara(); flushQuote();
      if (list && list.tag !== tag) flushList();
      list ??= { tag, items: [] };
      list.items.push(m[1]);
    } else if ((m = QUOTE.exec(line))) {
      flushPara(); flushList();
      quote.push(m[1]);
    } else if (quote.length) {
      quote.push(line.trim()); // lazy continuation
    } else {
      flushList();
      para.push(line.trim());
    }
  }
  flushAll();
  return out.join("\n");
}
