/**
 * `bun site/build.ts map.json [file ...]` builds the page into `site/dist/`,
 * next to copies of the files, the favicon, and the map split into cells.
 *
 * Bun can't draw SVG, so PNG favicons are drawn elsewhere from `site/icon.svg`
 * and passed as files named `icon-32.png` (32px) and `apple-touch-icon.png` (180px).
 * The page links whichever of them it's given.
 */

import { rm } from "node:fs/promises";
import { basename, join } from "node:path";
import { ink } from "../map/ink.ts";
import type { MapData } from "../map/mapdata.ts";
import { escapeXml } from "../map/svg.ts";
import * as words from "./strings.ts";

const here = import.meta.dir;
const out = join(here, "dist");
await rm(out, { recursive: true, force: true });
await Bun.build({
  entrypoints: ["main.ts", "worker.ts", "style.css"].map((name) => join(here, name)),
  outdir: out,
  target: "browser",
  loader: { ".woff2": "file" }, // or the stylesheet would have them inside
  minify: true,
  publicPath: "./",
  naming: { entry: "[name].[ext]", asset: "[name].[ext]" },
});
const fill = { TITLE: words.TITLE, DESCRIPTION: words.DESCRIPTION, NO_SCRIPT: words.NO_SCRIPT };
let page = await Bun.file(join(here, "index.html")).text();
for (const [name, text] of Object.entries(fill))
  page = page.replaceAll(`{{${name}}}`, escapeXml(text));
const [from, ...others] = process.argv.slice(2);
if (!from) throw new Error("usage: bun site/build.ts map.json [file ...]");
const PNG_ICONS = {
  "icon-32.png": 'rel="icon" sizes="32x32"',
  "apple-touch-icon.png": 'rel="apple-touch-icon"',
};
const given = new Set(others.map((file) => basename(file)));
const icons = Object.entries(PNG_ICONS)
  .filter(([name]) => given.has(name))
  .map(([name, attributes]) => `    <link ${attributes} href="${name}" />\n`);
page = page.replace("{{PNG_ICONS}}", () => icons.join(""));
const map: MapData = await Bun.file(from).json();
const { header, cells } = ink(map);
// Nothing in it can end the element that it's in.
page = page.replace('"{{HEADER}}"', () => JSON.stringify(header).replaceAll("<", "\\u003c"));
await Bun.write(join(out, "index.html"), page);
for (const [i, cell] of cells.entries()) {
  await Bun.write(join(out, "cells", `${i}.json`), JSON.stringify(cell));
}
for (const file of [from, ...others, join(here, "icon.svg")]) {
  await Bun.write(join(out, basename(file)), Bun.file(file));
}
