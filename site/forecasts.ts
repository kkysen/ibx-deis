/** Finds what the DEIS forecasts for a thing on the map. */

import type { LayerId } from "../map/layers.ts";
import type {
  Doorway,
  Forecasts,
  Load,
  Peak,
  Point,
  Station,
  Studied,
  Transfers,
  Use,
  Way,
  Year,
} from "../map/mapdata.ts";
import { isIn, lirrTitle } from "../map/place.ts";
import { routesIn } from "../map/tags.ts";
import type { Sign } from "./painter.ts";

/** What the tables are about: an IBX station, a subway or LIRR station, only one entrance of it, or the buses on a street. */
export type Subject =
  | { kind: "ibx"; name: string }
  | { kind: "subway"; name: string; studied: Studied }
  | { kind: "lirr"; name: string; riders: number }
  | { kind: "buses"; name: string; routes: readonly string[] }
  | { kind: "entrance"; name: string; studied: Studied; way: Way; certain: boolean };

const IBX: ReadonlySet<LayerId> = new Set<LayerId>([
  "ibx-stations",
  "platforms",
  "platform-dots",
  "estimated-platforms",
]);
const SUBWAY: ReadonlySet<LayerId> = new Set<LayerId>([
  "existing-boxes",
  "existing-platforms",
  "existing-subway-names",
]);
const LIRR: ReadonlySet<LayerId> = new Set<LayerId>(["existing-platforms", "existing-lirr-names"]);
const ENTRANCES: ReadonlySet<LayerId> = new Set<LayerId>([
  "existing-entrances",
  "existing-elevators",
]);

// Map pixels.
const STATION_REACH = 1000; // since some stations far apart have the same name
const DOORWAY_REACH = 40; // from an entrance to where its symbol was clicked

const far = ([x, y]: Point, [left, top]: Point): number => Math.hypot(x - left, y - top);

const nearest = <Thing>(things: readonly Thing[], distance: (thing: Thing) => number) =>
  things.reduce<Thing | undefined>(
    (a, b) => (a !== undefined && distance(a) <= distance(b) ? a : b),
    undefined,
  );

/** The bus routes or the rail lines on the map, each as every part that it runs on. */
export interface Network {
  parts: { path: string; lines: readonly string[] }[]; // as `Ink.lines` has them
  signs: (Sign & { line: string })[]; // with their names
}

/** Whether something in these layers could have tables. */
export const mayHaveTables = (layers: readonly LayerId[]): boolean =>
  layers.some(
    (id) =>
      IBX.has(id) || SUBWAY.has(id) || LIRR.has(id) || ENTRANCES.has(id) || id === "bus-routes",
  );

/** The bus routes to highlight for what the tables are about. */
export function busesOf({ near }: Pick<Forecasts, "near">, subject: Subject): readonly string[] {
  if (subject.kind === "ibx") return near[subject.name] ?? [];
  return subject.kind === "buses" ? subject.routes : [];
}

/**
 * What to show tables about, if there are any for what's at this point of the map.
 * It's `null` for an entrance that the DEIS has no numbers for, which has none to show at all.
 */
export function subjectOf(
  { title, layers }: { title: string; layers: readonly LayerId[] },
  spot: Point,
  { stations, lirr }: Pick<Forecasts, "stations" | "lirr">,
  ibx: readonly Station[],
): Subject | null | undefined {
  if (layers.some((id) => IBX.has(id))) {
    const station = nearest(ibx, ({ at }) => far(at, spot));
    return station && { kind: "ibx", name: station.name };
  }
  if (layers.includes("bus-routes")) return { kind: "buses", name: title, routes: routesIn(title) };
  if (layers.some((id) => LIRR.has(id))) {
    const found = lirr.find(({ name }) => title === lirrTitle(name));
    if (found) return { kind: "lirr", name: title, riders: found.riders };
  }
  const isEntrance = layers.some((id) => ENTRANCES.has(id));
  if (!isEntrance && !layers.some((id) => SUBWAY.has(id))) return undefined;
  const away = ({ at }: Studied) => Math.min(...at.map((each) => far(each, spot)));
  const named = stations.filter(({ names }) => names.some((name) => isIn(title, name)));
  const studied = nearest(named, away);
  const none = isEntrance ? null : undefined;
  if (!studied || away(studied) > STATION_REACH) return none;
  const { name } = studied;
  if (!isEntrance) return { kind: "subway", name, studied };
  const doorway = nearest(studied.doorways, ({ at }: Doorway) => far(at, spot));
  const way = studied.ways.find(({ code }) => code === doorway?.code);
  if (!layers.includes("existing-entrances") || !doorway || !way) return none;
  if (far(doorway.at, spot) > DOORWAY_REACH) return none;
  return { kind: "entrance", name, studied, way, certain: doorway.certain };
}

/** The subway stations beside an IBX station. */
export const beside = ({ stations }: Forecasts, ibx: string): Studied[] =>
  stations.filter((studied) => studied.ibx === ibx);

/** The bus routes near an IBX station, in the order that people expect: B6 and then B11. */
export function busesNear({ buses, near }: Forecasts, ibx: string): Load[] {
  return loadsOf(buses, near[ibx] ?? []);
}

export function loadsOf(buses: readonly Load[], names: readonly string[]): Load[] {
  const routes = new Set(names);
  return buses
    .filter(({ route }) => routes.has(route))
    .sort(
      (a, b) =>
        a.route.localeCompare(b.route, "en", { numeric: true }) ||
        a.direction.localeCompare(b.direction),
    );
}

export const trainsAt = ({ subway }: Forecasts, { routes }: Studied): Load[] =>
  routes.flatMap((route) => subway.filter((load) => load.route === route));

/** The two directions of one line at a station, as one row. */
export interface Change {
  studied: Studied;
  routes: readonly string[];
  north?: Transfers;
  south?: Transfers;
}

export function changesAt(stations: readonly Studied[]): Change[] {
  return stations.flatMap((studied) => {
    const rows = new Map<string, Change>();
    for (const transfers of studied.transfers) {
      const key = transfers.station;
      const row = rows.get(key) ?? { studied, routes: transfers.routes };
      rows.set(key, { ...row, [transfers.direction === "N" ? "north" : "south"]: transfers });
    }
    return [...rows.values()];
  });
}

/** How full a stair or row of turnstiles is, such as `39% A`. */
export const fullness = ({ ratio, grade }: Use): string => `${Math.round(ratio * 100)}% ${grade}`;

/** The pages of the PDF that some rows are from. */
export const pagesOf = (
  rows: readonly { pages: Partial<Record<Year, number>> }[],
  years: readonly Year[],
): number[] =>
  [...new Set(rows.flatMap(({ pages }) => years.flatMap((year) => pages[year] ?? [])))].sort(
    (a, b) => a - b,
  );

/** A year and a rush hour that there are numbers for. */
export interface When {
  year: Year;
  peak: Peak;
}

/** Which of the numbers show: at least one year, and one rush hour. */
export interface Chosen {
  years: readonly Year[];
  peaks: readonly Peak[];
}

/** Each year and rush hour that's chosen, in order. */
export const whensOf = ({ years, peaks }: Chosen): When[] =>
  years.flatMap((year) => peaks.map((peak) => ({ year, peak })));

/** Every value in order, with one of them turned on or off, though the last one stays on. */
export function toggled<Value>(
  all: readonly Value[],
  on: readonly Value[],
  value: Value,
): readonly Value[] {
  const next = all.filter((each) => on.includes(each) !== (each === value));
  return next.length ? next : on;
}

/** Both directions of each route together, in the order that the routes first come in. */
export function byRoute(loads: readonly Load[]): Load[][] {
  const routes = new Map<string, Load[]>();
  for (const load of loads) routes.set(load.route, [...(routes.get(load.route) ?? []), load]);
  return [...routes.values()];
}

/** The most riders of any of these, in any year, whichever ones show. */
export const mostRiders = (loads: readonly Load[]): number =>
  Math.max(
    0,
    ...loads.flatMap(({ riders }) =>
      Object.values(riders).flatMap((year) => Object.values(year).flat()),
    ),
  );
