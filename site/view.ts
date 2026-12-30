/** What the page shows, and how that's written in its address. */

import type { Box } from "../map/boxes.ts";
import { OFF_AT_FIRST, SWITCHES, type SwitchId, switched } from "../map/layers.ts";
import type { MapData, Point, Station } from "../map/mapdata.ts";

export interface View {
  at: Point; // the middle
  span: number; // map pixels across the shorter side, so that a link suits any screen
}

export interface State {
  view?: View;
  station?: string;
  within?: number; // feet around the station, if only it shows
  hidden: ReadonlySet<SwitchId>;
}

export const RADII = [1000, 2000, 4000] as const;
export const DEFAULT_RADIUS = 2000;

export const HIDDEN_AT_FIRST: ReadonlySet<SwitchId> = new Set(
  SWITCHES.map((layer) => layer.id).filter((id) => OFF_AT_FIRST.has(id)),
);

export const hiddenLayers = (hidden: ReadonlySet<SwitchId>) =>
  new Set([...hidden].flatMap(switched));

export const slug = (name: string): string =>
  name
    .toLowerCase()
    .replaceAll(/[^a-z0-9]+/g, "-")
    .replaceAll(/^-|-$/g, "");

export function toHash({ view, station, within, hidden }: State): string {
  const parts: string[] = [];
  if (view) {
    parts.push(`view=${[...view.at, view.span].map((n) => Math.round(n)).join(",")}`);
  }
  if (station) parts.push(`station=${station}`);
  if (station && within) parts.push(`within=${within}`);
  const ids = SWITCHES.map((layer) => layer.id);
  const hide = ids.filter((id) => hidden.has(id) && !HIDDEN_AT_FIRST.has(id));
  const show = ids.filter((id) => !hidden.has(id) && HIDDEN_AT_FIRST.has(id));
  if (hide.length) parts.push(`hide=${hide.join(",")}`);
  if (show.length) parts.push(`show=${show.join(",")}`);
  return parts.join("&");
}

/** Reads an address. Anything in it that makes no sense is left out. */
export function fromHash(hash: string, stations: readonly Station[]): State {
  const given = new URLSearchParams(hash.replace(/^#/, ""));
  const named = (key: string) => new Set((given.get(key) ?? "").split(","));
  const [hide, show] = [named("hide"), named("show")];
  const ids = SWITCHES.map((layer) => layer.id);
  const state: State = {
    hidden: new Set(ids.filter((id) => hide.has(id) || (HIDDEN_AT_FIRST.has(id) && !show.has(id)))),
  };
  const [x, y, span] = (given.get("view") ?? "").split(",").map(Number);
  if (x !== undefined && y !== undefined && span !== undefined) {
    if ([x, y, span].every(Number.isFinite) && span > 0) state.view = { at: [x, y], span };
  }
  const station = stations.find(({ name }) => slug(name) === given.get("station"));
  if (station) {
    state.station = slug(station.name);
    const within = RADII.find((radius) => String(radius) === given.get("within"));
    if (within) state.within = within;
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

export const toPixels = (map: MapData, feet: number): number => feet / map.feet_per_pixel;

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
