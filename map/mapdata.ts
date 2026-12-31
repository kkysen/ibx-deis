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
  "other-lines",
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
  "existing-boxes",
  "existing-platforms",
  "existing-subway",
  "existing-subway-under",
  "existing-lirr",
  "existing-lirr-under",
  "industrial-zones",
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
}

export interface Mark {
  at: Point;
  title?: string;
  label?: string;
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
  temporal_separation: Stretch;
  corridor: Point[];
}
