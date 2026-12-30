/**
 * Joins shapes that look the same into fewer, bigger ones, one tile of the map at a time.
 * The page draws much faster with a thousand elements than with 30,000,
 * and tiles let it skip those outside the window.
 */

import { type Box, pathBox, touches } from "./boxes.ts";
import type { Shape } from "./mapdata.ts";

const TILE = 1500; // map pixels

interface Pile {
  paths: string[];
  boxes: Box[];
}

/** The same drawing. Shapes that overlap stay apart, in order, since joined ones cut holes in each other. */
export function tiled(shapes: readonly Shape[]): Shape[] {
  const tiles = new Map<string, { title: string | undefined; piles: Pile[] }>();
  for (const { d, title } of shapes) {
    const box = pathBox(d);
    const x = Math.floor((box[0] + box[2]) / 2 / TILE);
    const y = Math.floor((box[1] + box[3]) / 2 / TILE);
    const key = `${x} ${y} ${title ?? ""}`;
    let tile = tiles.get(key);
    if (!tile) {
      tile = { title, piles: [] };
      tiles.set(key, tile);
    }
    // Above the last pile with something under it.
    const { piles } = tile;
    const at = piles.findLastIndex((pile) => pile.boxes.some((other) => touches(box, other))) + 1;
    const pile = piles[at];
    if (pile) {
      pile.paths.push(d);
      pile.boxes.push(box);
    } else {
      piles.push({ paths: [d], boxes: [box] });
    }
  }
  return [...tiles.values()].flatMap(({ title, piles }) =>
    piles.map(({ paths }) => ({ d: paths.join(""), ...(title && { title }) })),
  );
}
