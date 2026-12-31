/** Finds room for the names that aren't printed on the DEIS maps. */

import { around, away, type Box, bounds, inside, overlap, touches } from "./boxes.ts";
import { rings } from "./cut.ts";
import { PLACE_NAME } from "./layers.ts";
import type { Label, MapData, Mark, Point, Shape, ShapeLayer, Station, Stop } from "./mapdata.ts";
import type { Measure } from "./text.ts";

export interface Placed {
  text: string;
  at: Point; // the middle of its box
  box: Box;
}

const WALL_NAME_SIZE = 26;
const BRIDGE_REACH = 24;

const MOVES: readonly Point[] = Array.from(
  { length: 25 * 25 },
  (_, i): Point => [Math.floor(i / 25) * 10 - 120, (i % 25) * 10 - 120],
).sort((a, b) => a[0] ** 2 + a[1] ** 2 - (b[0] ** 2 + b[1] ** 2));

/** Moves each name as little as it takes to clear the bridge marks and the other names. */
export function spread(
  names: readonly Mark[],
  bridges: readonly Point[],
  measure: Measure,
): Placed[] {
  const taken = bridges.map((at) => around(at, BRIDGE_REACH));
  return names.map(({ label: text = "", at: [x, y] }) => {
    const half = measure(text, WALL_NAME_SIZE) / 2 + 4;
    const boxAt = ([dx, dy]: Point): Box => [
      x + dx - half,
      y + dy - 15,
      x + dx + half,
      y + dy + 15,
    ];
    const clear = (move: Point) => !taken.some((other) => touches(boxAt(move), other));
    const [dx, dy] = MOVES.find(clear) ?? [0, 0];
    const box = boxAt([dx, dy]);
    taken.push(box);
    return { text, at: [x + dx, y + dy], box };
  });
}

const GAPS = [24, 34, 45, 60, 80, 100, 120, 145, 170, 200, 230];
const PARTS = [0, 0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875, 1];
const FAR = 150; // the cost of a pixel away from the station, where covering a square one costs 3

export interface Surroundings {
  page: Box;
  taken: readonly Box[];
  important?: readonly Box[]; // what a name has to stay off, if there is any other place for it
  dots: readonly Point[]; // small things a name shouldn't cover
  others: readonly Point[]; // the other stations
  platform?: readonly Point[]; // points along the edges of its platforms
}

/** The spot around a station that covers little, stays close, and is nearer to it than to any other. */
export function place(
  at: Point,
  [w, h]: Point,
  { page, taken, dots, others, important = [], platform = [] }: Surroundings,
): Box {
  const [x0, y0] = at;
  const reach = Math.max(...GAPS) + Math.max(w, h);
  const near = dots.filter(([x, y]) => Math.abs(x - x0) < reach && Math.abs(y - y0) < reach);
  const covers = taken.filter((other) => touches(other, around(at, reach)));
  const keepOff = important.filter((other) => touches(other, around(at, reach)));
  if (platform.length > 0) {
    return beside(at, [w, h], { page, taken, dots, others, important, platform });
  }
  // Farther away than this, a station can't be the nearest to any spot tried here.
  const rivals = others.filter((other) => Math.hypot(other[0] - x0, other[1] - y0) < 3 * reach);
  let best: Box = [x0, y0, x0 + w, y0 + h];
  let least = Infinity;
  for (const gap of GAPS) {
    for (const part of PARTS) {
      const corners: Point[] = [
        [x0 + gap, y0 - h * part],
        [x0 - w - gap, y0 - h * part],
        [x0 - w * part, y0 + gap],
        [x0 - w * part, y0 - h - gap],
      ];
      for (const [x, y] of corners) {
        const box: Box = [x, y, x + w, y + h];
        const covered = covers.reduce((sum, other) => sum + overlap(box, other), 0);
        const hides = keepOff.filter((other) => touches(box, other)).length;
        const offPage = w * h - overlap(box, page);
        const inside = near.filter(([a, b]) => a > x && a < x + w && b > y && b < y + h).length;
        const nearest = rivals.reduce((low, other) => Math.min(low, away(other, box)), Infinity);
        const rival = Math.max(0, away(at, box) + 25 - nearest);
        const leftOf = x < x0 - w * 0.9 ? 300 : 0;
        const cost =
          covered * 3 +
          hides * HIDES +
          offPage * 5 +
          inside * 2500 +
          gap * FAR +
          rival * 250 +
          leftOf;
        if (cost < least) [least, best] = [cost, box];
      }
    }
  }
  return best;
}

const HIDES = 8000; // the cost of touching each important thing, or each bit of a long one
const CLEAR = 16; // between a platform and its name
const REACH = 160; // the farthest a name can be from its platform
const STEP = 8;
const ALONG = 25; // the cost of a pixel away from the middle of the station

/** The spot beside a station's platforms that covers little, and is close to them and to their middle. */
function beside(
  at: Point,
  [w, h]: Point,
  { page, taken, dots, others, important = [], platform = [] }: Surroundings,
): Box {
  const [left, top, right, bottom] = bounds(platform);
  const area: Box = [left - w - REACH, top - h - REACH, right + w + REACH, bottom + h + REACH];
  const covers = taken.filter((other) => touches(other, area));
  const keepOff = important.filter((other) => touches(other, area));
  const near = dots.filter(([x, y]) => inside([x, y, x, y], area));
  const rivals = others.filter((other) => away(other, area) < REACH);
  let best: Box = [right, top, right + w, top + h];
  let least = Infinity;
  // The nearest spots to the middle go first, so that most of the others are ruled out by their distance.
  const spots: { box: Box; along: number }[] = [];
  for (let x = area[0]; x <= right + REACH; x += STEP) {
    for (let y = area[1]; y <= bottom + REACH; y += STEP) {
      const along = Math.hypot(x + w / 2 - at[0], y + h / 2 - at[1]) * ALONG;
      spots.push({ box: [x, y, x + w, y + h], along });
    }
  }
  spots.sort((a, b) => a.along - b.along);
  for (const { box, along } of spots) {
    if (along >= least) break;
    const gap = platform.reduce((low, point) => Math.min(low, away(point, box)), Infinity);
    if (gap < CLEAR || gap > REACH) continue;
    let cost = along + (gap - CLEAR) * FAR;
    if (cost >= least) continue;
    cost += (w * h - overlap(box, page)) * 5;
    cost += keepOff.filter((other) => touches(box, other)).length * HIDES;
    if (cost >= least) continue;
    cost += covers.reduce((sum, other) => sum + overlap(box, other), 0) * 3;
    cost += near.filter(([x, y]) => inside([x, y, x, y], box)).length * 2500;
    const nearest = rivals.reduce((low, other) => Math.min(low, away(other, box)), Infinity);
    cost += Math.max(0, gap + 25 - nearest) * 250;
    if (cost < least) [least, best] = [cost, box];
  }
  return best;
}

const PLATFORM_STEP = 16;

/** Points along the edges of platforms, close enough together to stand for them. */
export function edges(paths: readonly string[]): Point[][] {
  return paths.flatMap(rings).map((ring) =>
    ring.flatMap(([x, y], i): Point[] => {
      const [a, b] = ring[(i + 1) % ring.length] ?? [x, y];
      const steps = Math.max(1, Math.ceil(Math.hypot(a - x, b - y) / PLATFORM_STEP));
      return Array.from(
        { length: steps },
        (_, j): Point => [x + ((a - x) * j) / steps, y + ((b - y) * j) / steps],
      );
    }),
  );
}

/** How far from a station's place on the map its platforms can be. */
const STATION_REACH = 1000; // since some stations far apart have the same name
const PLATFORM_REACH = { ibx: 160, subway: 100, lirr: 100 };

/** The station marker can be alongside the platform or near either end. */
function serves(outline: readonly Point[], [x, y]: Point, system: PlacedStop["system"]): boolean {
  return outline.some(([a, b]) => Math.hypot(x - a, y - b) < PLATFORM_REACH[system]);
}

export function platformStation(path: string, stations: readonly Station[]): Station | undefined {
  const outline = edges([path]).flat();
  const matches = stations.filter(({ at }) => serves(outline, at, "ibx"));
  return matches.length === 1 ? matches[0] : undefined;
}

/** Whether hover text is of something in a station with this name. */
export const isIn = (title: string, name: string): boolean =>
  title === name || [":", " -", "/"].some((next) => title.startsWith(name + next));

/** The subway station that has an outline or a platform with some hover text. */
export function stationOf(
  title: string,
  outline: readonly Point[],
  stops: readonly Stop[],
): Stop | undefined {
  const far = ({ at: [x, y] }: Stop) =>
    Math.min(...outline.map(([a, b]) => Math.hypot(x - a, y - b)));
  return stops
    .filter(({ system, name }) => system === "subway" && isIn(title, name))
    .map((stop) => ({ stop, away: far(stop) }))
    .filter(({ away }) => away < STATION_REACH)
    .sort((a, b) => a.away - b.away)[0]?.stop;
}

const LIRR_REACH = 250; // from a station's marker to its platforms, some of which are farther along
const NUMBERED = /^Platform \w+$/; // names that don't say which station they're in

/** What an LIRR station is called, which keeps it apart from subway stations with the same name. */
export const lirrTitle = (name: string): string => `${name} (LIRR)`;

/** The LIRR station that a platform is in. Only the LIRR's have no station in their own names. */
export function lirrStationOf({ d, title = "" }: Shape, stops: readonly Stop[]): Stop | undefined {
  if (title && !NUMBERED.test(title)) return undefined;
  const lines = edges([d]).flat();
  const far = ({ at: [x, y] }: Stop) =>
    Math.min(...lines.map(([a, b]) => Math.hypot(x - a, y - b)));
  return stops
    .filter(({ system }) => system === "lirr")
    .map((stop) => ({ stop, away: far(stop) }))
    .filter(({ away }) => away < LIRR_REACH)
    .sort((a, b) => a.away - b.away)[0]?.stop;
}

/** About how long and wide a platform is, along its middle and across it, from its outline. */
export function platformSize(path: string): { length: number; width: number } {
  const [ring = []] = rings(path);
  let around = 0;
  let twice = 0;
  ring.forEach(([x, y], i) => {
    const [a, b] = ring[(i + 1) % ring.length] ?? [x, y];
    around += Math.hypot(a - x, b - y);
    twice += x * b - a * y;
  });
  // The length and width of a strip, even a bent one, add up to half its outline and multiply to its area.
  const half = around / 2;
  const length = (half + Math.sqrt(Math.max(0, half ** 2 - 2 * Math.abs(twice)))) / 2;
  return { length, width: half - length };
}

export const STOP_SIZE = 60;
export const STOP_LINE = STOP_SIZE * 1.15; // from one line of a name to the next
export const BULLET = 30; // radius
export const BULLET_STEP = 2 * BULLET + 8;

export interface PlacedStop {
  lines: readonly { text: string; width: number }[];
  system: "ibx" | "subway" | "lirr";
  routes: readonly string[];
  at: Point; // the station itself
  box: Box;
}

const OPTIONAL = "(Optional Station)";
const OWN_NAME_REACH = 250;
const SHORT: ReadonlyMap<string, string> = new Map([
  ["ave", "av"],
  ["avenue", "av"],
  ["avs", "av"],
  ["boulevard", "blvd"],
  ["east", "e"],
  ["street", "st"],
]);

const words = (text: string): string =>
  text
    .toLowerCase()
    .split(/[\s-]+/)
    .map((word) => SHORT.get(word) ?? word.replace(/^(\d+)(st|nd|rd|th)$/, "$1"))
    .join(" ");

/**
 * Whether a label from the DEIS is an IBX station's own small name, or a line of it.
 * Those are bold, and street names aren't, even when a street has the station's name.
 */
export function isStationName(label: Label, stations: readonly Station[]): boolean {
  const { text, at, angle, length, bold } = label;
  if (!bold) return false;
  const turn = (angle * Math.PI) / 180;
  const x = at[0] + (length / 2) * Math.cos(turn);
  const y = at[1] + (length / 2) * Math.sin(turn);
  return stations.some(
    (station) =>
      Math.hypot(x - station.at[0], y - station.at[1]) < OWN_NAME_REACH &&
      ` ${words(station.name)} station ${station.optional ? words(OPTIONAL) : ""} `.includes(
        ` ${words(text)} `,
      ),
  );
}

/** Places the IBX stations' names first, since they matter most, and then the other stops' names. */
export function placeStops(map: MapData, reserved: readonly Box[], measure: Measure): PlacedStop[] {
  // Staging areas and bridge marks are drawn above the names, so a name under one couldn't be read.
  const marked = (
    ["staging", "bridges-new", "bridges-replace", "bridges-parallel", "bridges-modify"] as const
  ).flatMap((layer) => (map.marks[layer] ?? []).map(({ at }) => around(at, BRIDGE_REACH)));
  const outlines = (...layers: ShapeLayer[]) =>
    edges(layers.flatMap((layer) => map.shapes[layer] ?? []).map(({ d }) => d));
  const proposed = outlines("platforms", "eny-platform", "platforms-estimated");
  const existing = outlines("existing-platforms");
  const platforms = [...proposed, ...existing];
  const important = [
    ...marked,
    ...platforms.flat().map((point) => around(point, PLATFORM_STEP / 2)),
    ...outlines("substations", "ventilation").map(bounds),
  ];
  const lots = outlines("property-full", "property-partial", "property-easement");
  const taken = [...reserved, ...lots.flat().map((point) => around(point, PLATFORM_STEP / 2))];
  for (const {
    bold,
    length,
    at: [x, y],
  } of map.labels) {
    if (bold) taken.push([x - 10, y - 45, x + length + 10, y + 15]);
  }
  const doors = [
    ...(map.marks["existing-entrances"] ?? []),
    ...(map.marks["existing-elevators"] ?? []),
  ];
  const dots = [...doors.map((door) => door.at), ...map.corridor];
  const page: Box = [0, 0, map.width, map.height];
  const stops = [
    ...map.stations.map(({ name, at, optional }) => ({
      names: optional ? [name, OPTIONAL] : [name],
      at,
      system: "ibx" as const,
      routes: ["X"],
    })),
    ...map.stops.map(({ name, at, system, routes }) => ({
      names: [system === "lirr" ? lirrTitle(name) : name],
      at,
      system,
      routes,
    })),
  ];
  return stops.map(({ names, system, routes, at }) => {
    const lines = names.map((text) => ({ text, width: measure(text, STOP_SIZE) }));
    const size: Point = [
      Math.max(...lines.map(({ width }) => width), routes.length * BULLET_STEP),
      lines.length * STOP_LINE + (routes.length ? 2 * BULLET + 12 : 0),
    ];
    const others = stops
      .map((stop) => stop.at)
      .filter((other) => Math.hypot(other[0] - at[0], other[1] - at[1]) > 1);
    const platform = (system === "ibx" ? proposed : existing)
      .filter((outline) => serves(outline, at, system))
      .flat();
    const box = place(at, size, { page, taken, dots, others, important, platform });
    taken.push(box);
    return { lines, system, routes, at, box };
  });
}

export const PLACE_REACH = 34; // from the middle of a point of interest's sign to its edge

export interface PlacedName {
  text: string;
  box: Box;
}

/** Room for the names of points of interest: `kinds` has the marks of each kind. */
export function placeNames(
  map: MapData,
  kinds: readonly (readonly Mark[])[],
  { signs, taken: already }: { signs: readonly Point[]; taken: readonly Box[] },
  measure: Measure,
): PlacedName[][] {
  const page: Box = [0, 0, map.width, map.height];
  const important = [...signs.map((at) => around(at, PLACE_REACH)), ...already];
  const labels = map.labels.map(({ at: [x, y], angle, length }): Box => {
    const turn = (angle * Math.PI) / 180;
    const [left, top, right, bottom] = bounds([
      [x, y],
      [x + length * Math.cos(turn), y + length * Math.sin(turn)],
    ]);
    return [left - 10, top - 30, right + 10, bottom + 10];
  });
  const taken = [...already, ...labels];
  return kinds.map((marks) =>
    marks.map(({ at, title = "", label: text = title }) => {
      const size: Point = [measure(text, PLACE_NAME), PLACE_NAME * 1.2];
      const others = signs.filter((sign) => sign !== at);
      const box = place(at, size, { page, taken, dots: map.corridor, others, important });
      taken.push(box);
      important.push(box);
      return { text, box };
    }),
  );
}
