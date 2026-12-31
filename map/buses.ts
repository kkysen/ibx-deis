/** Tags with the names of the bus routes on a street, repeated along it. */

import { type Box, touches } from "./boxes.ts";
import { rings } from "./cut.ts";
import type { Point, Shape } from "./mapdata.ts";
import type { Measure } from "./text.ts";

export interface BusTag {
  at: Point; // its middle, which is on the street
  rows: string[];
  size: readonly [number, number];
  title: string;
}

/** Map pixels. */
export const TAG = { font: 30, row: 34, side: 10, end: 5 };
const APART = 1300; // between tags with the same routes
const NEAR = 260; // between any tags
const STEP = 50; // between the places that a tag could go
const SHORTEST = 250; // a shorter piece of a street has no room for one
const PER_ROW = 3;
const CLEAR = 90; // from the middle of a tag to the tracks

/** The routes in the hover text of a street, like "B44, B44+, and Q53+ buses". */
const routesOf = (title: string): string[] => title.match(/[A-Z]+\d+\+?/g) ?? [];

/** Points along a line, from its middle out, so that a tag isn't at a corner if it can be helped. */
function along(line: readonly Point[]): Point[] {
  const out: Point[] = [];
  let left = STEP / 2;
  let length = 0;
  for (const [i, [x, y]] of line.entries()) {
    const last = line[i - 1];
    if (!last) continue;
    const far = Math.hypot(x - last[0], y - last[1]);
    length += far;
    let done = left;
    for (; done < far; done += STEP) {
      const part = done / far;
      out.push([last[0] + (x - last[0]) * part, last[1] + (y - last[1]) * part]);
    }
    left = done - far;
  }
  if (length < SHORTEST) return [];
  const middle = out.length / 2;
  return out
    .map((at, i) => ({ at, from: Math.abs(i - middle) }))
    .sort((a, b) => a.from - b.from)
    .map(({ at }) => at);
}

/** Which squares of a grid some lines are in or beside, to look up quickly what's close to them. */
function squaresNear(lines: readonly Shape[]): (at: Point) => boolean {
  const squares = new Set<string>();
  const square = ([x, y]: Point) => [Math.floor(x / CLEAR), Math.floor(y / CLEAR)] as const;
  for (const line of lines.flatMap(({ d }) => rings(d))) {
    for (const [i, [x, y]] of line.entries()) {
      const [ax, ay] = line[i - 1] ?? [x, y];
      const steps = Math.ceil(Math.hypot(x - ax, y - ay) / (CLEAR / 2)) || 1;
      for (let k = 0; k <= steps; k++) {
        const part = k / steps;
        const [column, row] = square([ax + (x - ax) * part, ay + (y - ay) * part]);
        for (const dx of [-1, 0, 1]) {
          for (const dy of [-1, 0, 1]) squares.add(`${column + dx} ${row + dy}`);
        }
      }
    }
  }
  return (at) => squares.has(square(at).join(" "));
}

export function busTags(
  streets: readonly Shape[],
  {
    tracks,
    taken,
    page: [wide, tall],
  }: { tracks: readonly Shape[]; taken: readonly Box[]; page: readonly [number, number] },
  measure: Measure,
): BusTag[] {
  const isByTracks = squaresNear(tracks);
  const tags: (BusTag & { box: Box })[] = [];
  for (const { d, title = "" } of streets) {
    const routes = routesOf(title);
    const rows = Array.from({ length: Math.ceil(routes.length / PER_ROW) }, (_, i) =>
      routes.slice(i * PER_ROW, (i + 1) * PER_ROW).join(", "),
    );
    const across = Math.max(...rows.map((row) => measure(row, TAG.font))) + 2 * TAG.side;
    const size = [across, rows.length * TAG.row + 2 * TAG.end] as const;
    for (const at of rings(d).flatMap(along)) {
      const [x, y] = at;
      const [half, high] = [size[0] / 2, size[1] / 2];
      const box: Box = [x - half, y - high, x + half, y + high];
      if (box[0] < 0 || box[1] < 0 || box[2] > wide || box[3] > tall || isByTracks(at)) continue;
      const crowded = tags.some((tag) => {
        const far = Math.hypot(tag.at[0] - x, tag.at[1] - y);
        return far < (tag.title === title ? APART : NEAR) || touches(tag.box, box);
      });
      if (crowded || taken.some((other) => touches(other, box))) continue;
      tags.push({ at, rows, size, title, box });
    }
  }
  return tags;
}
