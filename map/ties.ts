/** Which label is of which thing, so that both are highlighted together. */

import { rings } from "./cut.ts";
import type { MapData, Mark, Point, Shape } from "./mapdata.ts";
import { lirrStationOf, type PlacedStop, platformStation } from "./place.ts";

/** A shape, with the name of what it's part of, if that has a label. */
export interface Tied extends Shape {
  of?: string;
}

/** What each shape and wall name is part of. Not all of them have a label or are one. */
export type Ties = ReadonlyMap<Shape | Mark, string>;

// Map pixels: how far a label is from its thing at most.
const WALL_REACH = 60;
const SPEED_REACH = 400;
const STOP_REACH = 1000;

/** How far a point is from the line between two others. */
function fromLine([x, y]: Point, [ax, ay]: Point, [bx, by]: Point): number {
  const [dx, dy] = [bx - ax, by - ay];
  const along = ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy || 1);
  const t = Math.max(0, Math.min(1, along));
  return Math.hypot(x - ax - t * dx, y - ay - t * dy);
}

const fromPath = (at: Point, lines: readonly (readonly Point[])[]): number =>
  Math.min(
    ...lines.flatMap((line) => line.slice(1).map((end, i) => fromLine(at, line[i] ?? end, end))),
  );

function closest<Thing>(
  things: readonly Thing[],
  far: (thing: Thing) => number,
  reach: number,
): Thing | undefined {
  let [best, least]: [Thing | undefined, number] = [undefined, reach];
  for (const thing of things) {
    const distance = far(thing);
    if (distance < least) [best, least] = [thing, distance];
  }
  return best;
}

export const stopKey = ({ system, lines, at }: PlacedStop): string =>
  `${system} ${lines[0]?.text} ${at}`;

export function tiesOf(map: MapData, stops: readonly PlacedStop[]): Ties {
  const ties = new Map<Shape | Mark, string>();
  const shapes = (...names: (keyof MapData["shapes"])[]) =>
    names.flatMap((name) => map.shapes[name] ?? []);
  const named = (key: string, names: readonly Mark[], things: readonly Shape[], reach: number) => {
    const paths = things.map((thing, i) => ({ thing, i, lines: rings(thing.d) }));
    for (const name of names) {
      const found = closest(paths, ({ lines }) => fromPath(name.at, lines), reach);
      if (!found) continue;
      ties.set(name, `${key} ${found.i}`);
      ties.set(found.thing, `${key} ${found.i}`);
    }
  };
  for (const n of [1, 2] as const) {
    const walls = shapes(
      `option-${n}-deck`,
      `option-${n}-reflective`,
      `option-${n}-absorptive`,
      `option-${n}-cantilever`,
    );
    named(`option ${n}`, map.marks[`option-${n}-names`] ?? [], walls, WALL_REACH);
  }
  named("speed", map.marks["speed-limit"] ?? [], shapes("speed-limit"), SPEED_REACH);
  for (const platform of shapes("platforms", "platforms-estimated", "eny-platform")) {
    const station = platformStation(platform.d, map.stations);
    const stop = stops.find(({ system, at }) => system === "ibx" && at === station?.at);
    if (stop) ties.set(platform, stopKey(stop));
  }
  for (const platform of shapes("existing-platforms")) {
    const station = lirrStationOf(platform, map.stops);
    const stop = stops.find(({ system, at }) => system === "lirr" && at === station?.at);
    if (stop) ties.set(platform, stopKey(stop));
  }
  for (const outline of shapes("existing-boxes")) {
    const same = stops.filter(
      ({ system, lines }) => system !== "ibx" && lines[0]?.text === outline.title,
    );
    const [ring = []] = rings(outline.d);
    const box = ring.length ? ring : undefined;
    if (!box) continue;
    const stop = closest(same, ({ at }) => fromPath(at, [box]), STOP_REACH);
    if (stop) ties.set(outline, stopKey(stop));
  }
  const same = [
    ...shapes("bridges-replace", "bridges-parallel", "bridges-modify", "freight-sidings"),
    ...(
      ["bridges-replace", "bridges-parallel", "bridges-modify", "freight-customers"] as const
    ).flatMap((layer) => map.marks[layer] ?? []),
  ];
  for (const each of same) if (each.title) ties.set(each, each.title);
  return ties;
}
