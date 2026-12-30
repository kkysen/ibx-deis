/**
 * The map in squares, each a drawing of only what reaches it.
 * Drawing the whole map's pixels at once takes too much memory,
 * and giving every part of it the whole drawing takes most of the time.
 */

import { type Box, touches } from "./boxes.ts";
import { cut } from "./cut.ts";
import { DECK_PATTERN, OFF_AT_FIRST } from "./layers.ts";
import { LEGEND_BOXES, legends } from "./legends.ts";
import type { MapData } from "./mapdata.ts";
import { CROP_MARGIN, type Drawn, drawn, group, type Item, opening } from "./render.ts";

export interface Squares {
  size: number; // of the sides of a square
  width: number;
  height: number;
  drawings: Record<string, string>; // by column and row, without those that are blank
}

const LONG = 2; // squares: a filled shape longer than this is cut into pieces

/** The same items, with the biggest shape's pieces in place of it. */
function pieces(item: Item, size: number, filled: boolean): Item[] {
  const { element, box } = item;
  const [left, top, right, bottom] = box();
  const d = element.attributes?.d;
  if (!filled || typeof d !== "string" || Math.max(right - left, bottom - top) < LONG * size) {
    return [item];
  }
  return cut(d, size, 2 * CROP_MARGIN).map((piece) => ({
    element: { ...element, attributes: { ...element.attributes, d: piece.path } },
    // Every square has a piece of its own, so none is wanted beyond its edge.
    box: () => {
      const [x0, y0, x1, y1] = piece.box;
      const m = CROP_MARGIN + 1;
      return [x0 + m, y0 + m, x1 - m, y1 - m];
    },
  }));
}

const wholeFill = (style: Drawn["layer"]["style"] = {}): boolean =>
  style.fill !== undefined && style.fill !== "none" && style["fill-opacity"] === undefined;

class Sorted {
  readonly #squares = new Map<string, Drawn[]>();

  constructor(private readonly size: number) {}

  /** Puts a layer in every square that it reaches, with only what reaches it. */
  add(layers: readonly Drawn[]): void {
    for (const layer of layers) {
      for (const [key, found] of this.#split(layer)) {
        const square = this.#squares.get(key);
        if (square) square.push(found);
        else this.#squares.set(key, [found]);
      }
    }
  }

  get squares(): ReadonlyMap<string, readonly Drawn[]> {
    return this.#squares;
  }

  #split(whole: Drawn): Map<string, Drawn> {
    const out = new Map<string, Drawn>();
    const at = (key: string): Drawn => {
      const known = out.get(key);
      if (known) return known;
      const made: Drawn = { ...whole, items: [], inner: [] };
      out.set(key, made);
      return made;
    };
    const filled = wholeFill(whole.layer.style);
    for (const item of whole.items.flatMap((each) => pieces(each, this.size, filled))) {
      const [left, top, right, bottom] = item.box();
      const m = CROP_MARGIN;
      for (let x = this.#square(left - m); x <= this.#square(right + m); x++) {
        for (let y = this.#square(top - m); y <= this.#square(bottom + m); y++) {
          at(`${x} ${y}`).items.push(item);
        }
      }
    }
    for (const inner of whole.inner) {
      for (const [key, found] of this.#split(inner)) at(key).inner.push(found);
    }
    return out;
  }

  #square(at: number): number {
    return Math.floor(at / this.size);
  }
}

export function squares(map: MapData, size: number): Squares {
  const sorted = new Sorted(size);
  sorted.add(drawn(map).filter(({ hidden }) => !hidden));
  const { width, height } = map;
  const legend = legends(map, (id) => !OFF_AT_FIRST.has(id));
  const drawings: Record<string, string> = {};
  for (let x = 0; x * size < width; x++) {
    for (let y = 0; y * size < height; y++) {
      const area: Box = [x * size, y * size, (x + 1) * size, (y + 1) * size];
      const layers = sorted.squares.get(`${x} ${y}`) ?? [];
      const legendHere = LEGEND_BOXES.some((box) => touches(box, area));
      if (!layers.length && !legendHere) continue;
      drawings[`${x} ${y}`] = [
        opening(area, [size, size], `<defs>${DECK_PATTERN}</defs>\n`),
        ...layers.map(group),
        legendHere ? legend : "",
        "</svg>\n",
      ].join("");
    }
  }
  return { size, width, height, drawings };
}
