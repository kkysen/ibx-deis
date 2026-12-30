/**
 * `bun map/cli.ts map.json folder` draws the whole map, as three files:
 * `ibx-map.svg`, with its legends;
 * `squares.json`, the same in squares, to make a picture of it from;
 * and `plain.svg`, without the legends or what's too small to read on a small picture,
 * for the page to start from.
 */

import { join } from "node:path";
import { type LayerId, OFF_AT_FIRST } from "./layers.ts";
import type { MapData } from "./mapdata.ts";
import { render } from "./render.ts";
import { squares } from "./squares.ts";

const TOO_SMALL: readonly LayerId[] = ["labels", "option-1-names"];
const SQUARE = 1024; // map pixels

const [from, folder] = process.argv.slice(2);
if (!from || !folder) throw new Error("usage: bun map/cli.ts map.json folder");
const map: MapData = await Bun.file(from).json();
await Bun.write(join(folder, "ibx-map.svg"), render(map));
await Bun.write(join(folder, "squares.json"), JSON.stringify(squares(map, SQUARE)));
const hidden = new Set([...OFF_AT_FIRST, ...TOO_SMALL]);
await Bun.write(join(folder, "plain.svg"), render(map, { legends: false, hidden }));
