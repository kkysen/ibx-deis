/**
 * `bun site/build.ts map.json [file ...]` builds the page into `site/dist/`,
 * next to copies of the files and the favicon.
 * The files `geo.json`, `forecasts.json`, and `forecasts.csv` become those in `data/`: see `data.ts`.
 * What the page itself loads, such as the map split into cells, is in a folder named by its contents.
 *
 * Bun can't draw SVG, so PNG favicons are drawn elsewhere from `site/icon.svg`
 * and passed as files named `icon-32.png` (32px) and `apple-touch-icon.png` (180px).
 * The page links whichever of them it's given.
 */

import { execFileSync } from "node:child_process";
import { mkdir, readdir, rename, rm } from "node:fs/promises";
import { basename, join } from "node:path";
import { type Ink, ink } from "../map/ink.ts";
import type { MapData } from "../map/mapdata.ts";
import { escapeXml } from "../map/svg.ts";
import { type Documents, type Geo, writeData } from "./data.ts";
import type { Network } from "./forecasts.ts";
import * as words from "./strings.ts";

const SITE = "https://kkysen.github.io/ibx-deis/";
const here = import.meta.dir;
const root = join(here, "..");
const git = (...args: string[]) =>
  execFileSync("git", args, { cwd: root, encoding: "utf8" }).trim();
if (git("rev-parse", "--is-shallow-repository") === "true") {
  throw new Error("The site version counts commits and requires the full Git history.");
}
const project = Bun.TOML.parse(await Bun.file(join(root, "pyproject.toml")).text()) as {
  project: { version: string };
};
const [major, minor] = project.project.version.split(".");
const version = `${major}.${minor}.${git("rev-list", "--count", "HEAD")}`;
const commit = git("rev-parse", "HEAD");
const commitDate = git("log", "-1", "--format=%cI");
const modified = git("status", "--porcelain") !== "";
const out = join(here, "dist");
await rm(out, { recursive: true, force: true });
const inside = join(out, "files"); // until its name is known
await mkdir(inside, { recursive: true });
await Bun.build({
  entrypoints: ["main.ts", "worker.ts", "style.css"].map((name) => join(here, name)),
  outdir: inside,
  target: "browser",
  loader: { ".woff2": "file" }, // or the stylesheet would have them inside
  minify: true,
  publicPath: "./",
  naming: { entry: "[name].[ext]", asset: "[name].[ext]" },
});
/** Which of the given files the page loads, rather than linking to. */
const LOADED = new Set(["map.json", "overview.webp", "context.webp"]);
const fill = {
  SITE, // previews of links need whole addresses
  PREVIEW: words.PREVIEW,
  TITLE: words.TITLE,
  DESCRIPTION: words.DESCRIPTION,
  NO_SCRIPT: words.NO_SCRIPT,
  VERSION: `v${version}${modified ? " (modified)" : ""}`,
  COMMIT: commit,
  SHORT_COMMIT: commit.slice(0, 7),
  COMMIT_DATE: commitDate,
};
let page = await Bun.file(join(here, "index.html")).text();
for (const [name, text] of Object.entries(fill))
  page = page.replaceAll(`{{${name}}}`, escapeXml(text));
const [from, ...others] = process.argv.slice(2);
if (!from) throw new Error("usage: bun site/build.ts map.json [file ...]");
const PNG_ICONS = {
  "icon-32.png": 'rel="icon" sizes="32x32"',
  "apple-touch-icon.png": 'rel="apple-touch-icon"',
};
/** For other programs, rather than the page. */
const DATA = new Set(["geo.json", "forecasts.json", "forecasts.csv"]);
const given = new Set(others.map((file) => basename(file)));
const icons = Object.entries(PNG_ICONS)
  .filter(([name]) => given.has(name))
  .map(([name, attributes]) => `    <link ${attributes} href="${name}" />\n`);
page = page.replace("{{PNG_ICONS}}", () => icons.join(""));
const map: MapData = await Bun.file(from).json();
const { header, cells, beyond } = ink(map);
// Nothing in it can end the element that it's in.
page = page.replace('"{{HEADER}}"', () => JSON.stringify(header).replaceAll("<", "\\u003c"));
for (const [i, cell] of cells.entries()) {
  await Bun.write(join(inside, "cells", `${i}.json`), JSON.stringify(cell));
}
for (const file of [from, ...others, join(here, "icon.svg")]) {
  if (DATA.has(basename(file))) continue;
  const folder = LOADED.has(basename(file)) ? inside : out;
  await Bun.write(join(folder, basename(file)), Bun.file(file));
}
const forData = others.filter((file) => DATA.has(basename(file)));
if (forData.length) {
  const read = new Map<string, Uint8Array>();
  for (const file of forData) read.set(basename(file), await Bun.file(file).bytes());
  const missing = [...DATA].filter((name) => !read.has(name));
  if (missing.length) throw new Error(`the data also needs ${missing.join(" and ")}`);
  const geo: Geo = JSON.parse(new TextDecoder().decode(read.get("geo.json")));
  read.delete("geo.json");
  const documents = Bun.TOML.parse(
    await Bun.file(join(root, "data", "sources.toml")).text(),
  ) as Documents;
  await writeData(join(out, "data"), geo, read, documents, {
    website: SITE,
    version,
    commit,
    commit_date: commitDate,
    modified,
  });
}
await Bun.write(join(inside, "beyond.json"), JSON.stringify(beyond));
// The page only needs this part of the map's data, and only once there's a station to show.
await Bun.write(join(inside, "forecasts.json"), JSON.stringify(map.forecasts));
const inks = cells.flat();
const network = (system: RegExp): Network => {
  const its = inks.filter(({ lines, path }) => path && lines?.some((line) => system.test(line)));
  const isSign = ({ style }: Ink) => header.styles[style]?.fill !== undefined;
  return {
    parts: its.filter((ink) => !isSign(ink)).map(({ path = "", lines = [] }) => ({ path, lines })),
    signs: its
      .filter(isSign)
      .map(({ path = "", box, lines: [line = ""] = [] }) => ({ line, path, box })),
  };
};
await Bun.write(join(inside, "buses.json"), JSON.stringify(network(/^bus /)));
await Bun.write(join(inside, "rail.json"), JSON.stringify(network(/^(subway|lirr) /)));
const hash = new Bun.CryptoHasher("sha256").update(page);
for (const name of (await readdir(inside, { recursive: true })).sort()) {
  const file = Bun.file(join(inside, name));
  if (await file.exists()) hash.update(name).update(await file.arrayBuffer());
}
const folder = `files-${hash.digest("hex").slice(0, 12)}`;
await rename(inside, join(out, folder));
await Bun.write(join(out, "index.html"), page.replaceAll("{{FILES}}", folder));
