/** Cuts one huge shape into pieces, so that drawing a part of the map needs only a part of the shape. */

import { type Box, bounds, touches } from "./boxes.ts";
import type { Point } from "./mapdata.ts";

type Ring = Point[];

/** The rings of a path in the map data, which has only `M`, `l`, `L`, and `z`. */
export function rings(d: string): Ring[] {
  return d
    .split("M")
    .slice(1)
    .map((part) => {
      let relative = false;
      let [x, y] = [0, 0];
      const ring: Ring = [];
      for (const run of part.match(/[lL]|[^lLz]+/g) ?? []) {
        if (run === "l" || run === "L") {
          relative = run === "l";
          continue;
        }
        const numbers = run.trim().split(/\s+/).map(Number);
        for (let i = 0; i + 1 < numbers.length; i += 2) {
          const [a = 0, b = 0] = [numbers[i], numbers[i + 1]];
          [x, y] = relative ? [x + a, y + b] : [a, b];
          ring.push([x, y]);
        }
      }
      return ring;
    });
}

/** The part of a ring on one side of a line across an axis. */
function half(ring: Ring, axis: 0 | 1, edge: number, above: boolean): Ring {
  const kept = (point: Point) => (above ? point[axis] >= edge : point[axis] <= edge);
  const out: Ring = [];
  let last = ring.at(-1);
  for (const point of ring) {
    if (last && kept(last) !== kept(point)) {
      const part = (edge - last[axis]) / (point[axis] - last[axis]);
      out.push([last[0] + (point[0] - last[0]) * part, last[1] + (point[1] - last[1]) * part]);
    }
    if (kept(point)) out.push(point);
    last = point;
  }
  return out;
}

const number = (value: number) => Number(value.toFixed(1));

/** The part of a filled path in each square of a grid that it reaches, grown by a margin. */
export function cut(d: string, size: number, margin: number): { box: Box; path: string }[] {
  const pieces = new Map<string, { box: Box; path: string }>();
  for (const ring of rings(d)) {
    const [left, top, right, bottom] = bounds(ring);
    for (let i = Math.floor(left / size); i <= Math.floor(right / size); i++) {
      for (let j = Math.floor(top / size); j <= Math.floor(bottom / size); j++) {
        const box: Box = [i * size, j * size, (i + 1) * size, (j + 1) * size];
        const m = margin;
        const grown: Box = [box[0] - m, box[1] - m, box[2] + m, box[3] + m];
        if (!touches([left - m, top - m, right + m, bottom + m], grown)) continue;
        let part = half(half(ring, 0, grown[0], true), 0, grown[2], false);
        part = half(half(part, 1, grown[1], true), 1, grown[3], false);
        if (part.length < 3) continue;
        const path = `M${part.map(([x, y]) => `${number(x)} ${number(y)}`).join("L")}z`;
        const key = `${i} ${j}`;
        const piece = pieces.get(key);
        if (piece) piece.path += path;
        else pieces.set(key, { box, path });
      }
    }
  }
  return [...pieces.values()];
}
