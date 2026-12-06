// Copy the standalone promtest viewer into the Python package.
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const src = resolve(here, "../dist/promtest-standalone.js");
const dest = resolve(here, "../../src/timelineviz/static/promtest.js");
mkdirSync(dirname(dest), { recursive: true });
const pkg = JSON.parse(readFileSync(resolve(here, "../package.json"), "utf8"));
const banner = `/*! @garrywilliams/timelineviz ${pkg.version} promtest viewer (React inside; MIT). Built by npm run build:python. */\n`;
writeFileSync(dest, banner + readFileSync(src, "utf8"));
console.log(`wrote ${dest}`);
