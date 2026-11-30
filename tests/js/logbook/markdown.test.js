// node --test tests/js/logbook/
import { test } from "node:test";
import assert from "node:assert/strict";
import { renderMarkdown, escapeHtml } from "../../../src/thermocline/static/js/logbook/markdown.js";

const md = renderMarkdown;

test("escapeHtml escapes the five specials", () => {
  assert.equal(escapeHtml(`<a href="x">'&'</a>`), "&lt;a href=&quot;x&quot;&gt;&#39;&amp;&#39;&lt;/a&gt;");
});

test("empty and whitespace input render nothing", () => {
  assert.equal(md(""), "");
  assert.equal(md("  \n\n "), "");
  assert.equal(md(null), "");
});

test("raw HTML is escaped, never passed through", () => {
  const out = md("<script>alert(1)</script>\n\n<img src=x onerror=alert(1)>");
  assert.ok(!out.includes("<script"));
  assert.ok(!out.includes("<img"));
  assert.ok(out.includes("&lt;script&gt;alert(1)&lt;/script&gt;"));
});

test("headings h1..h6; a hash without a space is just text", () => {
  assert.equal(md("# Day one"), "<h1>Day one</h1>");
  assert.equal(md("### Wreck"), "<h3>Wreck</h3>");
  assert.equal(md("###### six"), "<h6>six</h6>");
  assert.equal(md("####### seven"), "<p>####### seven</p>");
  assert.equal(md("#hashtag"), "<p>#hashtag</p>");
});

test("paragraphs split on blank lines; single newlines become <br>", () => {
  assert.equal(md("one\ntwo\n\nthree"), "<p>one<br>two</p>\n<p>three</p>");
  assert.equal(md("a\r\n\r\nb"), "<p>a</p>\n<p>b</p>");
});

test("bold and italic, both syntaxes, and nested", () => {
  assert.equal(md("**big** and *small*"), "<p><strong>big</strong> and <em>small</em></p>");
  assert.equal(md("__big__ and _small_"), "<p><strong>big</strong> and <em>small</em></p>");
  assert.equal(md("***both***"), "<p><em><strong>both</strong></em></p>");
});

test("underscores inside words are not emphasis", () => {
  assert.equal(md("snake_case_name stays"), "<p>snake_case_name stays</p>");
});

test("unordered and ordered lists, closed by a blank line or a type change", () => {
  assert.equal(md("- a\n- b\n* c"), "<ul><li>a</li><li>b</li><li>c</li></ul>");
  assert.equal(md("1. one\n2. two"), "<ol><li>one</li><li>two</li></ol>");
  assert.equal(
    md("- a\n1. b\n\npara"),
    "<ul><li>a</li></ul>\n<ol><li>b</li></ol>\n<p>para</p>",
  );
  assert.equal(md("intro\n- item"), "<p>intro</p>\n<ul><li>item</li></ul>");
  assert.equal(md("- **bold** item"), "<ul><li><strong>bold</strong> item</li></ul>");
});

test("links with safe schemes become anchors", () => {
  assert.equal(
    md("[NOAA](https://www.noaa.gov/a?b=1&c=2)"),
    '<p><a href="https://www.noaa.gov/a?b=1&amp;c=2" rel="noopener noreferrer">NOAA</a></p>',
  );
  assert.equal(md("[me](mailto:x@y.z)"), '<p><a href="mailto:x@y.z" rel="noopener noreferrer">me</a></p>');
  assert.equal(md("[dive 3](/dives/3)"), '<p><a href="/dives/3" rel="noopener noreferrer">dive 3</a></p>');
  assert.equal(md("[**b**](#top)"), '<p><a href="#top" rel="noopener noreferrer"><strong>b</strong></a></p>');
});

test("links with unsafe schemes render as plain text", () => {
  for (const url of ["javascript:alert(1)", "JaVaScRiPt:alert(1)", "data:text/html,x", "//evil.example", "vbscript:x"]) {
    const out = md(`[click](${url})`);
    assert.ok(!out.includes("<a"), url);
    assert.ok(out.includes("click"), url);
  }
});

test("a quote in a link URL cannot break out of the attribute", () => {
  const out = md('[x](https://a.b/"onmouseover="alert(1))');
  assert.ok(!/href="[^"]*"on/.test(out), out);
  assert.ok(out.includes("&quot;"));
});

test("inline code is escaped and not formatted", () => {
  assert.equal(md("use `**not bold** <b>` here"), "<p>use <code>**not bold** &lt;b&gt;</code> here</p>");
});

test("horizontal rule and blockquote", () => {
  assert.equal(md("a\n\n---\n\nb"), "<p>a</p>\n<hr>\n<p>b</p>");
  assert.equal(md("> calm *seas*\n> today"), "<blockquote><p>calm <em>seas</em><br>today</p></blockquote>");
});

test("NUL characters cannot forge placeholders", () => {
  const out = md("x \u00000\u0000 y `c`");
  assert.ok(!out.includes("\u0000"));
  assert.equal(out, "<p>x 0 y <code>c</code></p>");
});

test("link URLs may contain one level of balanced parentheses", () => {
  assert.equal(
    md("[tarpon](https://en.wikipedia.org/wiki/Tarpon_(fish))"),
    '<p><a href="https://en.wikipedia.org/wiki/Tarpon_(fish)" rel="noopener noreferrer">tarpon</a></p>',
  );
  assert.equal(md("[x](javascript:alert(1))"), "<p>x</p>");
});
