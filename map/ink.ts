/**
 * The map as a flat list of things to paint, for the page to draw on canvases.
 *
 * It comes from the same drawing as the SVG, with every style worked out.
 * It's split into cells by place, so that a view of one part needs only a few of them.
 */

import { type Box, inside } from "./boxes.ts";
import { cut } from "./cut.ts";
import type { KnownLayer, LayerId } from "./layers.ts";
import type { MapData, Station } from "./mapdata.ts";
import { type Drawn, drawn } from "./render.ts";
import type { Attributes, Element } from "./svg.ts";

const CELL = 3000; // map pixels
const OVERLAP = 2; // map pixels: how far the pieces of a shape reach over each other, to leave no seam
const PIECE = 30; // map pixels: how far a piece really goes, so that its cut edges are out of sight

export interface Style {
  fill?: string;
  fillOpacity?: number;
  evenodd?: true;
  stroke?: string;
  strokeOpacity?: number;
  width?: number;
  join?: CanvasLineJoin;
  cap?: CanvasLineCap;
  dash?: number[];
  under?: true; // whether the stroke is under the fill
}

/** One line of text. */
export interface Words {
  text: string;
  size: number;
  bold?: true;
  middle?: true; // whether it's centered on its point, instead of starting there
  length?: number; // to stretch or squeeze it to
  angle?: number;
}

/** Part of the IBX, which is easy to hit, or shading that covers a lot and so gives way to the rest. */
export type Kind = "ibx" | "area";

export interface Ink {
  order: number; // over everything with a lower one
  style: number;
  layers: number; // the place in `Header.layers` of the layers it's in
  box: Box; // with its stroke
  clip?: true; // whether it stops at its box, being a piece of something bigger
  at?: readonly [number, number]; // where the origin of its path or text is
  path?: string;
  words?: Words;
  title?: string;
  hover?: "none" | "stroke" | "words"; // what of it the pointer can hit, if not all that's painted
  kind?: Kind;
  routes?: readonly string[]; // the subway lines that stop at it
  lines?: readonly string[]; // the whole lines that it's of, as `Item.lines` has them
  group?: number; // things with the same one are parts of one, such as a station and its name
}

export interface Header {
  width: number;
  height: number;
  feet_per_pixel: number;
  stations: Station[];
  route: string; // path data of the IBX's tracks
  sheets: Box[];
  styles: Style[];
  layers: LayerId[][]; // hiding any one of a group hides what's in it
  cells: Box[]; // what each covers, with everything in it
}

/** These have no hover text, and would hide that of what's under them. */
const UNDER_THE_POINTER: ReadonlySet<LayerId> = new Set<LayerId>([
  "land",
  "ground",
  "streets",
  "water",
  "other-streets",
  "buildings",
  "existing-subway-names",
  "existing-lirr-names",
]);

const IBX: ReadonlySet<LayerId> = new Set<LayerId>([
  "ibx-tracks",
  "ibx-stations",
  "platforms",
  "platform-dots",
  "estimated-platforms",
  "ventilation",
  "substations",
  "study-tracks",
  "eny-tracks",
  "tunnel-tracks",
  "curve-radii",
]);

const AREAS: ReadonlySet<LayerId> = new Set<LayerId>([
  "parks",
  "park-dots",
  "yard",
  "industrial-zones",
  "property-full",
  "property-partial",
  "property-easement",
  "property-air",
  "eny-tunnel",
  "existing-boxes",
]);

const kindOf = (id: LayerId): Kind | undefined =>
  IBX.has(id) ? "ibx" : AREAS.has(id) ? "area" : undefined;

/** Together, these are the whole line. */
const ROUTE = ["ibx-tracks", "ibx-tracks-under", "study-tracks", "eny-tracks"] as const;

const DECK = "url(#deck)";

function styleOf(of: Attributes): Style {
  const number = (name: string) => (of[name] === undefined ? undefined : Number(of[name]));
  const fill = String(of.fill ?? "#000");
  const stroke = String(of.stroke ?? "none");
  const [fillOpacity, strokeOpacity] = [number("fill-opacity"), number("stroke-opacity")];
  return {
    ...(fill !== "none" && { fill: fill === DECK ? "deck" : fill }),
    ...(fill !== "none" && fillOpacity !== undefined && { fillOpacity }),
    ...(of["fill-rule"] === "evenodd" && { evenodd: true }),
    ...(stroke !== "none" && {
      stroke,
      width: number("stroke-width") ?? 1,
      join: String(of["stroke-linejoin"] ?? "miter") as CanvasLineJoin,
      cap: String(of["stroke-linecap"] ?? "butt") as CanvasLineCap,
      ...(strokeOpacity !== undefined && { strokeOpacity }),
      ...(of["stroke-dasharray"] && {
        dash: String(of["stroke-dasharray"]).split(" ").map(Number),
      }),
    }),
    ...(of["paint-order"] === "stroke" && { under: true }),
  };
}

const circle = (x: number, y: number, r: number): string =>
  `M${x - r} ${y}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0z`;

/** What the drawing says about where a thing goes: only these two forms are used. */
function placeOf(transform: string): { move?: [number, number]; angle?: number } {
  const [, kind, given = ""] = /^(translate|rotate)\(([^)]*)\)$/.exec(transform) ?? [];
  const [a = 0, b = 0] = given.split(" ").map(Number);
  if (kind === "translate") return { move: [a, b] };
  if (kind === "rotate") return { angle: a };
  throw new Error(`can't paint ${transform}`);
}

class Inks {
  readonly styles: Style[] = [];
  readonly layers: LayerId[][] = [];
  readonly all: Ink[] = [];
  readonly #known = new Map<string, number>();
  readonly #tied = new Map<string, number>(); // the group of each thing that has a label
  #groups = 0;

  add({ layer, items, inner }: Drawn, inherited: Attributes = {}, outer: LayerId[] = []): void {
    const attributes = { ...inherited, ...layer.style };
    const ids = [...outer, layer.id];
    const layers = this.layers.push(ids) - 1;
    for (const { element, box, of, routes, lines } of items) {
      const first = this.all.length;
      // The labels of radii have a frame, and what's of a whole line can be hit to highlight it.
      const framed = layer.id === "curve-radii" || layer.id === "pel";
      const named = (of !== undefined && !framed) || lines !== undefined;
      this.#element(element, attributes, box(), layer, layers, layer.hover, [0, 0], named);
      if (routes?.length) for (const each of this.all.slice(first)) each.routes = routes;
      if (lines?.length) for (const each of this.all.slice(first)) each.lines = lines;
      if (element.tag !== "g" && of === undefined) continue;
      const group = (of !== undefined && this.#tied.get(of)) || ++this.#groups;
      if (of !== undefined) this.#tied.set(of, group);
      for (const each of this.all.slice(first)) each.group = group;
    }
    for (const each of inner) this.add(each, attributes, ids);
  }

  /** Gives a label the hover text of what it names, if that's on the map. */
  name(): void {
    const titles = new Map<number, string>();
    for (const { group, title } of this.all) {
      if (group !== undefined && title && !titles.has(group)) titles.set(group, title);
    }
    for (const each of this.all) {
      const title = each.group === undefined ? undefined : titles.get(each.group);
      if (title && !each.title) each.title = title;
      if (!title && each.hover === "words") each.hover = "none"; // as nothing here has its name
    }
  }

  #style(of: Attributes): number {
    const style = styleOf(of);
    const key = JSON.stringify(style);
    const known = this.#known.get(key);
    if (known !== undefined) return known;
    this.#known.set(key, this.styles.length);
    return this.styles.push(style) - 1;
  }

  #element(
    element: Element,
    inherited: Attributes,
    box: Box,
    layer: KnownLayer,
    layers: number,
    hover: string | undefined,
    from: readonly [number, number] = [0, 0],
    named = false, // whether its words can be hit, being the name of something
  ): void {
    const own = element.attributes ?? {};
    const all: Attributes = { ...inherited, ...own };
    const title = element.title || hover;
    const { move = [0, 0], angle } = own.transform ? placeOf(String(own.transform)) : {};
    const [x, y] = [from[0] + move[0], from[1] + move[1]];
    if (element.tag === "g") {
      for (const child of element.children ?? []) {
        // The letter in a route's bullet can't be hit, but the bullet around it can.
        const letter = child.tag === "text" && child.attributes?.textLength === undefined;
        this.#element(child, all, box, layer, layers, title, [x, y], named && !letter);
      }
      return;
    }
    const isText = element.tag === "text";
    const kind = kindOf(layer.id);
    const style = this.#style(all);
    const reach = (this.styles[style]?.width ?? 0) / 2;
    const at = isText ? [x + Number(own.x ?? 0), y + Number(own.y ?? 0)] : [x, y];
    const [left, top, right, bottom] = box;
    const paths: Record<string, () => string> = {
      path: () => String(own.d),
      circle: () => circle(Number(own.cx), Number(own.cy), Number(own.r)),
    };
    const path = paths[element.tag]?.();
    if (!isText && path === undefined) throw new Error(`can't paint <${element.tag}>`);
    const size = Math.max(right - left, bottom - top);
    const { fill, fillOpacity, dash } = this.styles[style] ?? {};
    if (path !== undefined && size > 2 * CELL && fill && !fillOpacity && !dash) {
      for (const piece of cut(path, CELL, PIECE)) {
        const [x0, y0, x1, y1] = piece.box;
        this.all.push({
          order: this.all.length,
          style,
          layers,
          box: [x0 - OVERLAP, y0 - OVERLAP, x1 + OVERLAP, y1 + OVERLAP],
          clip: true,
          path: piece.path,
          ...(kind && { kind }),
          ...(title && { title }),
          ...(UNDER_THE_POINTER.has(layer.id) && { hover: "none" as const }),
        });
      }
      return;
    }
    this.all.push({
      order: this.all.length,
      style,
      layers,
      box: [
        Math.floor(left - reach),
        Math.floor(top - reach),
        Math.ceil(right + reach),
        Math.ceil(bottom + reach),
      ],
      ...((at[0] || at[1]) && { at: [at[0] ?? 0, at[1] ?? 0] as const }),
      ...(path !== undefined && { path }),
      ...(isText && {
        words: {
          text: element.text ?? "",
          size: Number(all["font-size"] ?? 16),
          ...(all["font-weight"] === "bold" && { bold: true }),
          ...(all["text-anchor"] === "middle" && { middle: true }),
          ...(own.textLength !== undefined && { length: Number(own.textLength) }),
          ...(angle && { angle }),
        },
      }),
      ...(title && { title }),
      ...(((!named && (isText || UNDER_THE_POINTER.has(layer.id))) ||
        all["pointer-events"] === "none") && {
        hover: "none" as const,
      }),
      ...(isText && named && { hover: "words" as const }),
      ...(kind && { kind }),
      ...(own["pointer-events"] === "stroke" && { hover: "stroke" as const }),
    });
  }
}

/** A track or bus route that goes on past the edge of the map's page, where only the surroundings are. */
export type Beyond = Pick<Ink, "style" | "layers"> & { path: string };

const ONWARD: ReadonlySet<LayerId> = new Set<LayerId>([
  "existing-subway",
  "existing-subway-under",
  "existing-lirr",
  "existing-lirr-under",
  "bus-routes",
]);

/** The whole map with every layer, as a header and the cells it lists, and what's past its edges. */
export function ink(map: MapData): { header: Header; cells: Ink[][]; beyond: Beyond[] } {
  const inks = new Inks();
  for (const each of drawn(map, { legends: false, keepHidden: true, joined: true })) inks.add(each);
  inks.name();
  const cells = new Map<string, Ink[]>();
  const groups = new Map<number, Ink[]>(); // the cell that each is in, all together
  for (const each of inks.all) {
    const others = each.group === undefined ? undefined : groups.get(each.group);
    if (others) {
      others.push(each);
      continue;
    }
    const [left, top, right, bottom] = each.box;
    const key = `${Math.floor((left + right) / 2 / CELL)} ${Math.floor((top + bottom) / 2 / CELL)}`;
    const cell = cells.get(key) ?? [];
    cell.push(each);
    cells.set(key, cell);
    if (each.group !== undefined) groups.set(each.group, cell);
  }
  const all = [...cells.values()];
  const page: Box = [0, 0, map.width, map.height];
  const beyond = inks.all.flatMap(({ path, box, style, layers }): Beyond[] => {
    const goesOn = inks.layers[layers]?.some((id) => ONWARD.has(id));
    return path && goesOn && !inside(box, page) ? [{ path, style, layers }] : [];
  });
  return {
    beyond,
    cells: all,
    header: {
      width: map.width,
      height: map.height,
      feet_per_pixel: map.feet_per_pixel,
      stations: map.stations,
      route: ROUTE.flatMap((name) => map.shapes[name] ?? [])
        .map(({ d }) => d)
        .join(""),
      sheets: map.sheets,
      styles: inks.styles,
      layers: inks.layers,
      cells: all.map((cell) => {
        const side = (i: 0 | 1 | 2 | 3) => cell.map(({ box }) => box[i]);
        return [
          Math.min(...side(0)),
          Math.min(...side(1)),
          Math.max(...side(2)),
          Math.max(...side(3)),
        ];
      }),
    },
  };
}
