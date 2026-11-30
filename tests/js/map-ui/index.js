// Lets `node --test tests/js/map-ui/` run every *.test.mjs in this folder: Node 22 resolves a
// directory argument to its index.js, which imports the test files.
import { readdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
for (const name of readdirSync(here).filter((n) => n.endsWith(".test.mjs")).sort()) {
  await import(pathToFileURL(join(here, name)).href);
}
