/** The Temporal Separation Alternative: an outline around its stretch, and a labeled mark at each end. */

import { around, type Box, bounds } from "./boxes.ts";
import type { Point, Stretch } from "./mapdata.ts";
import type { Measure } from "./text.ts";

const REACH = 105; // from the line to its outline
const SIZE = 64;

export interface End {
  mark: readonly [Point, Point];
  lines: readonly { text: string; at: Point; box: Box }[];
  box: Box;
  taken: Box[]; // what it covers, without the empty corners of its box
}

const minus = (a: Point, b: Point): Point => [a[0] - b[0], a[1] - b[1]];
const unit = ([x, y]: Point): Point => [x / Math.hypot(x, y), y / Math.hypot(x, y)];

/** Douglas-Peucker: drops points that are within `tolerance` of the line without them. */
export function simplify(points: readonly Point[], tolerance: number): Point[] {
  const [first, last] = [points[0], points.at(-1)];
  if (!first || !last || points.length < 3) return [...points];
  const [dx, dy] = unit(minus(last, first));
  let [far, at] = [0, 0];
  points.forEach((point, i) => {
    const [x, y] = minus(point, first);
    const off = Math.abs(x * dy - y * dx);
    if (off > far) [far, at] = [off, i];
  });
  if (far <= tolerance) return [first, last];
  return [
    ...simplify(points.slice(0, at + 1), tolerance).slice(0, -1),
    ...simplify(points.slice(at), tolerance),
  ];
}

/** The line moved sideways by `reach`, with its corners mitered. */
function beside(points: readonly Point[], reach: number): Point[] {
  return points.map((point, i) => {
    const before = points[i - 1] ?? point;
    const after = points[i + 1] ?? point;
    const into = unit(minus(point === before ? after : point, point === before ? point : before));
    const out = unit(minus(point === after ? point : after, point === after ? before : point));
    const middle = unit([into[0] + out[0], into[1] + out[1]]);
    const miter = reach / (middle[0] * into[0] + middle[1] * into[1]);
    return [point[0] - middle[1] * miter, point[1] + middle[0] * miter];
  });
}

export function outline(stretch: Stretch): Point[] {
  const line = simplify(stretch.line, 1.5);
  return [...beside(line, REACH), ...beside(line, -REACH).reverse()];
}

export function ends({ line, starts, ends: finish }: Stretch, measure: Measure): End[] {
  const pairs: [Point | undefined, Point | undefined, string][] = [
    [line[0], line[1], starts],
    [line.at(-1), line.at(-2), finish],
  ];
  return pairs.flatMap(([at, next, street]) => {
    if (!at || !next) return [];
    const along = unit(minus(next, at));
    const up = along[0] < 0 ? 1 : -1;
    const across: Point = [-along[1] * up, along[0] * up];
    const foot: Point = [at[0] - across[0] * 150, at[1] - across[1] * 150];
    const top: Point = [at[0] + across[0] * 230, at[1] + across[1] * 230];
    const title = `${next[0] > at[0] ? "starts" : "ends"}: ${street}`;
    const lines = [
      { text: "Temporal Separation", at: [top[0], top[1] - 90] as const },
      { text: title, at: [top[0], top[1] - 22] as const },
    ].map(({ text, at: [x, y] }): End["lines"][number] => {
      const half = measure(text, SIZE) / 2 + 20;
      return { text, at: [x, y], box: [x - half, y - SIZE, x + half, y + 22] };
    });
    const half = Math.max(...lines.map(({ box }) => (box[2] - box[0]) / 2));
    const words: Box = [top[0] - half, top[1] - 90 - SIZE, top[0] + half, top[1]];
    const box = bounds([foot, [words[0], words[1]], [words[2], words[3]]]);
    const steps = Array.from({ length: 20 }, (_, i): Box => {
      const part = i / 19;
      const x = foot[0] + (top[0] - foot[0]) * part;
      return around([x, foot[1] + (top[1] - foot[1]) * part], 10);
    });
    return [{ mark: [foot, top], lines, box, taken: [words, ...steps] }];
  });
}
