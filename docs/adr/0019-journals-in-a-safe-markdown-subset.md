# 0019: Journals are Markdown, rendered by a small in-house renderer that escapes everything first

Status: accepted, 2026-11-29

Logbook stream merged.

## Decision

- Dive and trip journals are stored as Markdown text (`dive.journal`, `trip.journal`,
  `src/thermocline/schema.sql`) and rendered in the browser by
  `src/thermocline/static/js/logbook/markdown.js`.
- The renderer escapes every character of input, then emits only a fixed tag set:
  headings, paragraphs (a single newline becomes `<br>`), bulleted and numbered lists,
  blockquotes, rules, inline code, bold/italic, links. Link targets are limited to
  http(s), `mailto:`, site-relative and fragment URLs; anything else renders as text.
  NUL characters are stripped so its internal placeholders cannot be forged.
- The server never renders journals to HTML; without JS they show as escaped plain text.

## Alternatives

- A full Markdown library (marked, markdown-it) from the CDN plus a sanitizer
  (DOMPurify): two more pins (ADR 0016) and raw-HTML passthrough to disable or sanitize.
- Server-side rendering with a Python Markdown package: a new dependency, which the
  build rules exclude, and the live preview in the editor would need a round trip.
- Plain text only: loses headings, lists and links that make a journal readable.

## Evidence

- Shearwater's own notes are imported into `journal` on first import (ADR 0005), so
  journal text is not only typed here; escaping all input matters even in a one-user app.
- `markdown.js` header comment; tests in `tests/js/logbook/markdown.test.js` ("raw HTML
  is escaped, never passed through", "links with unsafe schemes render as plain text",
  "a quote in a link URL cannot break out of the attribute") and `test_journal_is_escaped`
  in `tests/test_logbook_pages.py`.
- Live preview and save checked in the headless smoke run
  (`.claude/agent-notes/logbook.md`).

## Consequences

- Tables, images and footnotes are not supported; photos belong to the `photo` table
  (logbook notes, recommended follow-up).
