/** `bun site/build.ts [file ...]` builds the page into `site/dist/`, next to copies of the files. */

import { rm } from "node:fs/promises";
import { basename, join } from "node:path";
import { escapeXml } from "../map/svg.ts";
import * as words from "./strings.ts";

const here = import.meta.dir;
const out = join(here, "dist");
await rm(out, { recursive: true, force: true });
await Bun.build({
  entrypoints: [join(here, "main.ts"), join(here, "style.css")],
  outdir: out,
  target: "browser",
  minify: true,
  publicPath: "./",
  naming: { entry: "[name].[ext]", asset: "[name].[ext]" },
});
const fill = { TITLE: words.TITLE, DESCRIPTION: words.DESCRIPTION, NO_SCRIPT: words.NO_SCRIPT };
let page = await Bun.file(join(here, "index.html")).text();
for (const [name, text] of Object.entries(fill))
  page = page.replaceAll(`{{${name}}}`, escapeXml(text));
await Bun.write(join(out, "index.html"), page);
for (const file of process.argv.slice(2)) {
  await Bun.write(join(out, basename(file)), Bun.file(file));
}
