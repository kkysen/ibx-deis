import type { Point } from "./mapdata.ts";

/** Left, top, right, and bottom. */
export type Box = readonly [number, number, number, number];

export const touches = (a: Box, b: Box): boolean =>
  a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3];

/** Whether a box is all inside another. */
export const inside = (a: Box, b: Box): boolean =>
  b[0] <= a[0] && b[1] <= a[1] && a[2] <= b[2] && a[3] <= b[3];

/** The part two boxes share, which has to be some. */
export const shared = (a: Box, b: Box): Box => [
  Math.max(a[0], b[0]),
  Math.max(a[1], b[1]),
  Math.min(a[2], b[2]),
  Math.min(a[3], b[3]),
];

/** The area two boxes share. */
export const overlap = (a: Box, b: Box): number =>
  Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0])) *
  Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));

/** How far a point is from a box. */
export const away = ([x, y]: Point, box: Box): number =>
  Math.hypot(Math.max(box[0] - x, x - box[2], 0), Math.max(box[1] - y, y - box[3], 0));

export const around = ([x, y]: Point, reach: number): Box => [
  x - reach,
  y - reach,
  x + reach,
  y + reach,
];

export function pathPoints(d: string): Point[] {
  const points: Point[] = [];
  let [x, y] = [0, 0];
  for (const [, command, body] of d.matchAll(/([A-Za-z])([^A-Za-z]*)/g)) {
    if (command === "z") continue;
    if (command !== "M" && command !== "L" && command !== "l") {
      throw new Error(`a path in the map data uses ${command}`);
    }
    const numbers = (body ?? "")
      .trim()
      .split(/[\s,]+/)
      .map(Number);
    for (let i = 0; i + 1 < numbers.length; i += 2) {
      const [a, b] = [numbers[i] ?? 0, numbers[i + 1] ?? 0];
      [x, y] = command === "l" ? [x + a, y + b] : [a, b];
      points.push([x, y]);
    }
  }
  return points;
}

export function bounds(points: readonly Point[]): Box {
  let [left, top, right, bottom] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const [x, y] of points) {
    left = Math.min(left, x);
    top = Math.min(top, y);
    right = Math.max(right, x);
    bottom = Math.max(bottom, y);
  }
  return [left, top, right, bottom];
}
