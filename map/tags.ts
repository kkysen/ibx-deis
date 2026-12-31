/** Tags with the names of the routes on a line, such as a street with buses, repeated along it. */

import { type Box, touches } from "./boxes.ts";
import { rings } from "./cut.ts";
import type { Point, Shape } from "./mapdata.ts";
import type { Measure } from "./text.ts";

/** One route's tag. Those of routes that share a line are beside each other. */
export interface Tag {
  name: string;
  box: Box;
}

export interface Named {
  d: string;
  names: readonly string[];
}

/** The routes in the hover text of a street with buses, such as `B6 and B44+ buses`. */
export const routesIn = (title: string): string[] => title.match(/[A-Z]+\d+\+?/g) ?? [];

/** Map pixels. */
export const TAG = { font: 30, row: 42, side: 9, stroke: 3 };
const GAP = 7; // between the tags of one line
const NEAR = 260; // between tags of different lines
const STEP = 50; // between the places that a tag could go
const SHORTEST = 250; // a shorter piece of a line has no room for one
const PER_ROW = 3;
const CLEAR = 90; // from the middle of a tag to the tracks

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

/** The tags of one line, around 0,0. */
function arranged(names: readonly string[], measure: Measure): Tag[] {
  const rows = Array.from({ length: Math.ceil(names.length / PER_ROW) }, (_, i) =>
    names.slice(i * PER_ROW, (i + 1) * PER_ROW),
  );
  const tall = rows.length * (TAG.row + GAP) - GAP;
  return rows.flatMap((row, i) => {
    const sizes = row.map((name) => measure(name, TAG.font) + 2 * TAG.side);
    let left = -(sizes.reduce((a, b) => a + b) + GAP * (row.length - 1)) / 2;
    const top = i * (TAG.row + GAP) - tall / 2;
    return row.map((name, k) => {
      const right = left + (sizes[k] ?? 0);
      const box: Box = [left, top, right, top + TAG.row];
      left = right + GAP;
      return { name, box };
    });
  });
}

export interface Around {
  apart: number; // between tags of the same routes
  tracks: readonly Shape[]; // to keep clear of
  taken: readonly Box[];
  page: readonly [number, number];
}

export function tagsAlong(
  lines: readonly Named[],
  { apart, tracks, taken, page: [wide, tall] }: Around,
  measure: Measure,
): Tag[] {
  const isByTracks = squaresNear(tracks);
  const placed: { at: Point; key: string; box: Box; tags: Tag[] }[] = [];
  for (const { d, names } of lines) {
    if (!names.length) continue;
    const key = names.join();
    const tags = arranged(names, measure);
    const half = Math.max(...tags.map(({ box }) => box[2]));
    const high = Math.max(...tags.map(({ box }) => box[3]));
    for (const at of rings(d).flatMap(along)) {
      const [x, y] = at;
      const box: Box = [x - half, y - high, x + half, y + high];
      if (box[0] < 0 || box[1] < 0 || box[2] > wide || box[3] > tall || isByTracks(at)) continue;
      const crowded = placed.some((other) => {
        const far = Math.hypot(other.at[0] - x, other.at[1] - y);
        return far < (other.key === key ? apart : NEAR) || touches(other.box, box);
      });
      if (crowded || taken.some((other) => touches(other, box))) continue;
      const moved = tags.map(
        ({ name, box: [a, b, c, e] }): Tag => ({
          name,
          box: [a + x, b + y, c + x, e + y],
        }),
      );
      placed.push({ at, key, box, tags: moved });
    }
  }
  return placed.flatMap(({ tags }) => tags);
}
