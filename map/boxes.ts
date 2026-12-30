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

/**
 * The box around a path.
 * It reads the text by hand, since the page needs it for every shape, and splitting it takes ten times longer.
 */
export function pathBox(d: string): Box {
  let [left, top, right, bottom] = [Infinity, Infinity, -Infinity, -Infinity];
  let [x, y] = [0, 0];
  let relative = false;
  let across = true; // whether the next number is an x
  let i = 0;
  while (i < d.length) {
    const code = d.charCodeAt(i);
    if (code > 57) {
      relative = code === 108; // l
      if (!relative && code !== 77 && code !== 76 && code !== 122) {
        throw new Error(`a path in the map data uses ${d[i]}`);
      }
      i++;
      continue;
    }
    if (code <= 32 || code === 44) {
      i++;
      continue;
    }
    let sign = 1;
    if (code === 45) {
      sign = -1;
      i++;
    }
    let value = 0;
    let place = 0;
    for (; i < d.length; i++) {
      const digit = d.charCodeAt(i) - 48;
      if (digit === -2) {
        place = 1;
      } else if (digit < 0 || digit > 9) {
        break;
      } else {
        value = value * 10 + digit;
        place *= 10;
      }
    }
    value = (sign * value) / (place || 1);
    if (across) {
      x = relative ? x + value : value;
    } else {
      y = relative ? y + value : value;
      left = Math.min(left, x);
      top = Math.min(top, y);
      right = Math.max(right, x);
      bottom = Math.max(bottom, y);
    }
    across = !across;
  }
  return [left, top, right, bottom];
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
