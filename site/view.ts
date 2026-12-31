/** What the page shows, and how that's written in its address. */

import { type Box, inside } from "../map/boxes.ts";
import { OFF_AT_FIRST, SWITCHES, type SwitchId, switched } from "../map/layers.ts";
import type { MapData, Point, Station } from "../map/mapdata.ts";

export interface View {
  at: Point; // the middle
  span: number; // map pixels across the shorter side, so that a link suits any screen
}

/** What was clicked: the same spot finds the same thing again, on any screen. */
export interface Selected {
  at: Point;
  reach: number; // map pixels: how far from the spot it can be
}

export interface State {
  view?: View;
  station?: string;
  sheet?: true; // whether only the DEIS map around the station shows
  hidden: ReadonlySet<SwitchId>;
  selected?: Selected;
  detailed?: true; // whether the line stays as it is when zoomed far out, instead of being simplified
}

/** Rounded to what an address says, so that a link to it finds just what the click did. */
export const selectedAt = ([x, y]: Point, reach: number): Selected => {
  const round = (n: number) => Math.round(n * 10) / 10;
  return { at: [round(x), round(y)], reach: Math.max(0.1, round(reach)) };
};

export const HIDDEN_AT_FIRST: ReadonlySet<SwitchId> = new Set(
  SWITCHES.map((layer) => layer.id).filter((id) => OFF_AT_FIRST.has(id)),
);

/** The DEIS's two ways to reduce noise. They're for the same places, so at most one of them shows. */
export const OPTIONS = ["option-1", "option-2"] as const satisfies readonly SwitchId[];
export type Option = (typeof OPTIONS)[number];
export const isOption = (id: SwitchId): id is Option => OPTIONS.some((option) => option === id);

export const hiddenLayers = (hidden: ReadonlySet<SwitchId>) =>
  new Set([...hidden].flatMap(switched));

export const slug = (name: string): string =>
  name
    .toLowerCase()
    .replaceAll(/[^a-z0-9]+/g, "-")
    .replaceAll(/^-|-$/g, "");

export function toHash({ view, station, sheet, selected, hidden, detailed }: State): string {
  const parts: string[] = [];
  if (view) {
    parts.push(`view=${[...view.at, view.span].map((n) => Math.round(n)).join(",")}`);
  }
  if (station) parts.push(`station=${station}`);
  if (station && sheet) parts.push("sheet=1");
  if (selected) parts.push(`selected=${[...selected.at, selected.reach].join(",")}`);
  const ids = SWITCHES.map((layer) => layer.id);
  const hide = ids.filter((id) => hidden.has(id) && !HIDDEN_AT_FIRST.has(id));
  const show = ids.filter((id) => !hidden.has(id) && HIDDEN_AT_FIRST.has(id));
  if (hide.length) parts.push(`hide=${hide.join(",")}`);
  if (show.length) parts.push(`show=${show.join(",")}`);
  if (detailed) parts.push("detailed=1");
  return parts.join("&");
}

/** Reads an address. Anything in it that makes no sense is left out. */
export function fromHash(hash: string, stations: readonly Station[]): State {
  const given = new URLSearchParams(hash.replace(/^#/, ""));
  const named = (key: string) => new Set((given.get(key) ?? "").split(","));
  const [hide, show] = [named("hide"), named("show")];
  const ids = SWITCHES.map((layer) => layer.id);
  const state: State = {
    hidden: new Set(
      ids.filter(
        (id) =>
          hide.has(id) ||
          (HIDDEN_AT_FIRST.has(id) && !show.has(id)) ||
          // Links from when both options could show at once have only the second in them.
          (id === "option-1" && show.has("option-2")),
      ),
    ),
  };
  if (given.get("detailed") === "1") state.detailed = true;
  /** A point, and a size that's more than nothing. */
  const spot = (key: string): { at: Point; size: number } | undefined => {
    const [x, y, size] = (given.get(key) ?? "").split(",").map(Number);
    if (x === undefined || y === undefined || size === undefined) return undefined;
    return [x, y, size].every(Number.isFinite) && size > 0 ? { at: [x, y], size } : undefined;
  };
  const view = spot("view");
  if (view) state.view = { at: view.at, span: view.size };
  const selected = spot("selected");
  if (selected) state.selected = { at: selected.at, reach: selected.size };
  const station = stations.find(({ name }) => slug(name) === given.get("station"));
  if (station) {
    state.station = slug(station.name);
    if (given.get("sheet") === "1") state.sheet = true;
  }
  return state;
}

/** The stations in order along the line, from its south end: each is the nearest to the one before. */
export function alongLine(stations: readonly Station[]): Station[] {
  const left = [...stations].sort((a, b) => a.at[1] - b.at[1]);
  const ordered = left.splice(0, 1);
  for (let last = ordered[0]; last && left.length; last = ordered.at(-1)) {
    const [x, y] = last.at;
    const far = (station: Station) => Math.hypot(station.at[0] - x, station.at[1] - y);
    const next = left.reduce((a, b) => (far(b) < far(a) ? b : a));
    ordered.push(...left.splice(left.indexOf(next), 1));
  }
  return ordered.reverse();
}

/** The station nearest to the middle of a view that's zoomed in, if any station is on the screen. */
export function stationInView(
  { at: [x, y], span }: View,
  area: Box,
  stations: readonly Station[],
  widest: number, // map pixels across the shorter side that still count as zoomed in
): Station | undefined {
  if (span > widest) return undefined;
  const far = ({ at }: Station) => Math.hypot(at[0] - x, at[1] - y);
  return stations
    .filter(({ at }) => inside([...at, ...at], area))
    .reduce<Station | undefined>((a, b) => (a && far(a) <= far(b) ? a : b), undefined);
}

const middleOf = ([left, top, right, bottom]: Box): Point => [
  (left + right) / 2,
  (top + bottom) / 2,
];

/** The DEIS map that a station is nearest to the middle of. */
export function sheetOf({ at }: Station, sheets: readonly Box[]): Box | undefined {
  const far = (sheet: Box) => Math.hypot(at[0] - middleOf(sheet)[0], at[1] - middleOf(sheet)[1]);
  return sheets
    .filter((sheet) => inside([...at, ...at], sheet))
    .reduce<Box | undefined>((a, b) => (a && far(a) <= far(b) ? a : b), undefined);
}

/** The view that just fits a box in a window of some size. */
export function viewOf(box: Box, [wide, tall]: Point): View {
  const scale = Math.min(wide / (box[2] - box[0]), tall / (box[3] - box[1]));
  return { at: middleOf(box), span: Math.min(wide, tall) / scale };
}

export const toPixels = (map: Pick<MapData, "feet_per_pixel">, feet: number): number =>
  feet / map.feet_per_pixel;

/** The biggest picture of an area with this long side that a browser's canvas can hold. */
export function pictureSize(area: Box, longSide: number): [number, number] {
  const [width, height] = [area[2] - area[0], area[3] - area[1]];
  const scale = longSide / Math.max(width, height);
  return [Math.max(1, Math.round(width * scale)), Math.max(1, Math.round(height * scale))];
}

/** The longest round length that fits in some pixels, in feet or miles. */
export function scaleBar(feetPerPixel: number, room: number): { feet: number; miles?: number } {
  const round = (most: number): number => {
    const ten = 10 ** Math.floor(Math.log10(most));
    return (most >= 5 * ten ? 5 : most >= 2 * ten ? 2 : 1) * ten;
  };
  const feet = feetPerPixel * room;
  if (feet < 5280) return { feet: round(feet) };
  const miles = round(feet / 5280);
  return { feet: miles * 5280, miles };
}
