/** `bun map/cli.ts map.json ibx-map.svg` draws the whole map with its legends. */

import type { MapData } from "./mapdata.ts";
import { render } from "./render.ts";

const [from, to] = process.argv.slice(2);
if (!from || !to) throw new Error("usage: bun map/cli.ts map.json ibx-map.svg");
const map: MapData = await Bun.file(from).json();
const bytes = await Bun.write(to, render(map));
console.log(`${to}: ${(bytes / 1e6).toFixed(1)} MB`);
