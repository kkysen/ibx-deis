// Written by `python -m ibx_deis.schema` from `ibx_deis/mapdata.py`. Don't edit.
/**
 * The map as data: what the Python half of the build makes, and the TypeScript half draws.
 *
 * Everything is in map pixels, with y pointing down.
 * Nothing here says how a thing looks: colors, line widths, symbols, and the legend are all in `map/`.
 * `python -m ibx_deis.schema` writes these types as TypeScript.
 */

export type Point = [number, number];

export const SHAPE_LAYERS = [
  "land",
  "other-streets",
  "water",
  "ground",
  "streets",
  "parks",
  "yard",
  "buildings",
  "platforms",
  "platforms-estimated",
  "park-dots",
  "vibration-impacts",
  "noise-impacts",
  "study-area",
  "freight-tracks",
  "freight-tracks-under",
  "ibx-tracks",
  "ibx-tracks-under",
  "platform-dots",
  "ventilation",
  "substations",
  "no-impact",
  "moderate",
  "severe",
  "indoor",
  "property-full",
  "property-partial",
  "property-easement",
  "property-air",
  "tunnel-works",
  "tunnel-buildings",
  "tunnel-tracks",
  "study-tracks",
  "study-freight",
  "pel-tracks",
  "pel-platforms",
  "pel-curve-radii",
  "eny-tunnel",
  "eny-tunnel-walls",
  "eny-tracks",
  "eny-freight",
  "eny-platform",
  "speed-limit",
  "curve-radii",
  "option-1-deck",
  "option-1-reflective",
  "option-1-absorptive",
  "option-1-cantilever",
  "option-2-deck",
  "option-2-reflective",
  "option-2-absorptive",
  "option-2-cantilever",
  "bridges-replace",
  "bridges-parallel",
  "bridges-modify",
  "existing-boxes",
  "existing-platforms",
  "existing-subway",
  "existing-subway-under",
  "existing-lirr",
  "existing-lirr-under",
  "industrial-zones",
  "freight-sidings",
  "bus-routes",
] as const;
export type ShapeLayer = (typeof SHAPE_LAYERS)[number];

export const MARK_LAYERS = [
  "moderate",
  "severe",
  "staging",
  "bridges-new",
  "bridges-replace",
  "bridges-parallel",
  "bridges-modify",
  "option-1-names",
  "option-2-names",
  "speed-limit",
  "existing-entrances",
  "existing-elevators",
  "freight-customers",
  "places-ferry",
  "places-hospital",
  "places-college",
  "places-library",
  "places-museum",
  "places-shopping",
] as const;
export type MarkLayer = (typeof MARK_LAYERS)[number];

export const PLACE_KINDS = [
  "ferry",
  "hospital",
  "college",
  "library",
  "museum",
  "shopping",
] as const;
export type PlaceKind = (typeof PLACE_KINDS)[number];

/** A shape or line, as SVG path data. Holes count as holes (`fill-rule="evenodd"`). */
export interface Shape {
  d: string;
  title?: string;
  approximate?: boolean;
  routes?: string[];
}

export interface Mark {
  at: Point;
  title?: string;
  label?: string;
  routes?: string[];
  radius?: number;
  approximate?: boolean;
}

/** A name printed on the DEIS maps, placed to fit the lettering it replaces. */
export interface Label {
  text: string;
  at: Point;
  angle: number;
  size: number;
  length: number;
  bold: boolean;
}

/** A proposed IBX station. */
export interface Station {
  name: string;
  at: Point;
  optional: boolean;
}

/** An existing station. */
export interface Stop {
  name: string;
  at: Point;
  system: "subway" | "lirr";
  routes: string[];
}

export interface Curve {
  lines: string[];
  middle: Point;
  text: string;
  offset: Point;
  size: number;
}

/** The part of the line that a proposal covers. */
export interface Stretch {
  line: Point[];
  starts: string;
  ends: string;
}

export const YEARS = [
  "2035",
  "2050",
] as const;
export type Year = (typeof YEARS)[number];

export const PEAKS = [
  "am",
  "pm",
] as const;
export type Peak = (typeof PEAKS)[number];

/** The most people on a bus or subway line at once, in one direction, over a peak hour. */
export interface Load {
  route: string;
  direction: "N" | "S" | "E" | "W";
  riders: Partial<Record<Year, Partial<Record<Peak, [number, number]>>>>;
  pages: Partial<Record<Year, number>>;
}

/** People changing between the IBX and one subway line's station in a peak hour. */
export interface Transfers {
  station: string;
  routes: string[];
  direction: "N" | "S";
  riders: Partial<Record<Year, Partial<Record<Peak, number>>>>;
  pages: Partial<Record<Year, number>>;
}

/** How busy a stair or a row of turnstiles is in the busiest 15 minutes of a peak hour. */
export interface Use {
  ins: number;
  outs: number;
  ratio: number;
  grade: string;
}

/** A stair, an escalator, or a row of turnstiles, by the MTA's code for it. */
export interface Way {
  code: string;
  leads?: string;
  kind: "stairs" | "escalator" | "turnstiles";
  today?: Partial<Record<Peak, Use>>;
  without: Partial<Record<Year, Partial<Record<Peak, Use>>>>;
  built: Partial<Record<Year, Partial<Record<Peak, Use>>>>;
  pages: Partial<Record<Year, number>>;
}

/** An entrance whose stair is one that the DEIS counted. */
export interface Doorway {
  at: Point;
  code: string;
  certain: boolean;
}

/** An existing subway station that the DEIS has forecasts for. */
export interface Studied {
  name: string;
  names: string[];
  at: Point[];
  routes: string[];
  ibx: string;
  weekday: number;
  transfers: Transfers[];
  ways: Way[];
  doorways: Doorway[];
}

/** An LIRR station that the DEIS has ridership for, though no forecasts. */
export interface LirrRiders {
  name: string;
  riders: number;
}

/** What the DEIS expects of buses and the subway, without the IBX and with it. */
export interface Forecasts {
  stations: Studied[];
  lirr: LirrRiders[];
  subway: Load[];
  buses: Load[];
  near: Partial<Record<string, string[]>>;
}

export interface MapData {
  width: number;
  height: number;
  feet_per_pixel: number;
  shapes: Partial<Record<ShapeLayer, Shape[]>>;
  marks: Partial<Record<MarkLayer, Mark[]>>;
  labels: Label[];
  stations: Station[];
  sheets: [number, number, number, number][];
  stops: Stop[];
  curves: Curve[];
  study_curves: Curve[];
  temporal_separation: Stretch;
  corridor: Point[];
  forecasts: Forecasts;
}
