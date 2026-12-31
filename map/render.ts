/** Draws the map as SVG. */

import { around, type Box, bounds, inside, overlap, pathBox, touches } from "./boxes.ts";
import {
  BUS,
  DECK_PATTERN,
  DOOR_BACK,
  IBX_PINK,
  type KnownLayer,
  LAYERS,
  type LayerId,
  LIFT,
  LIRR,
  OFF_AT_FIRST,
  type Part,
  PLACE_BACK,
  PLACE_NAME,
  PLACES,
  SIDING,
  STAIRS,
} from "./layers.ts";
import { LEGEND_BOXES, legends } from "./legends.ts";
import {
  type MapData,
  type Mark,
  type MarkLayer,
  type PlaceKind,
  type Point,
  SHAPE_LAYERS,
  type Shape,
  type ShapeLayer,
  type Stretch,
} from "./mapdata.ts";
import {
  BULLET,
  BULLET_STEP,
  edges,
  isStationName,
  lirrStationOf,
  lirrTitle,
  PLACE_REACH,
  type PlacedName,
  type PlacedStop,
  placeNames,
  placeStops,
  platformSize,
  platformStation,
  STOP_LINE,
  STOP_SIZE,
  spread,
  stationOf,
} from "./place.ts";
import { type Attributes, attributes, type Element, serialize } from "./svg.ts";
import { routesIn, TAG, type Tag, tagsAlong } from "./tags.ts";
import { ends, outline } from "./temporal.ts";
import { boldWidth, FONT, type Measure } from "./text.ts";
import { stopKey, type Tied, type Ties, tiesOf } from "./ties.ts";
import { tiled } from "./tiles.ts";

export interface Options {
  /** The layers to hide. The others show. By default, those that the table hides at first. */
  hidden?: ReadonlySet<LayerId>;
  /** Keep hidden layers in the file, for something to show later. */
  keepHidden?: boolean;
  /** Draw only what's in this box, which becomes the picture's edge. */
  area?: Box;
  /** Hide everything outside this box, and the labels that its edge would cut. */
  within?: Box;
  /** Draw the clickable legends, which also keeps hidden layers. On by default. */
  legends?: boolean;
  /** Join shapes that look the same, for the page to draw faster. */
  joined?: boolean;
  /** The picture's size, if it isn't a tenth of the map's. */
  size?: readonly [number, number];
  /** CSS to include, such as an embedded font. */
  css?: string;
  /** Whose data this is, written in the bottom corner. */
  credit?: string;
  measure?: Measure;
}

/** Something to draw, and where it is, to know whether a crop includes it. */
export interface Item {
  element: Element;
  box: () => Box;
  label?: true; // which is no use cut in half
  routes?: readonly string[]; // the subway lines that stop at it
  lines?: readonly string[]; // the whole lines it's of, to highlight them: `bus B6`, `subway B`, or `lirr Main Line`
  of?: string; // the same for a label and what it names, to highlight them together
}

const label = (element: Element, box: Box): Item => ({ element, box: () => box, label: true });

const tied = (item: Item, of: string | undefined): Item => (of ? { ...item, of } : item);

const HALO: Attributes = {
  stroke: "#fff",
  "stroke-width": 7,
  "stroke-linejoin": "round",
  "paint-order": "stroke",
};
export const CROP_MARGIN = 20; // for the width of lines, which the boxes leave out

const path = (points: readonly Point[], close: boolean): string =>
  `M${points.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join("L")}${close ? "z" : ""}`;
const fixed = (value: number, digits = 0): number => Number(value.toFixed(digits));

const COLORS: Readonly<Record<string, string>> = {
  "#ee352e": "123",
  "#00933c": "456",
  "#b933ad": "7",
  "#0039a6": "ACE",
  "#ff6319": "BDFM",
  "#6cbe45": "G",
  "#996633": "JZ",
  "#a7a9ac": "L",
  "#fccc0a": "NQRW",
};
const SPOT = 40; // map pixels around a freight customer whose track isn't mapped
const LOOP = "Loop: "; // how the label of one of the curves starts
const STUDY_RADIUS = "Curve radius from the MTA's 2022 study";
export const routeColor = (route: string): string =>
  Object.keys(COLORS).find((color) => COLORS[color]?.includes(route)) ?? "#808183";

function text(words: string, [x, y]: Point, more: Attributes = {}): Element {
  return { tag: "text", attributes: { x: fixed(x), y: fixed(y), ...more }, text: words };
}

/** A shape, with hover text only if it isn't the same as its layer's. */
const shape = (d: string, style: Attributes, title?: string, layerTitle?: string): Item => ({
  element: { tag: "path", attributes: { d, ...style }, title: title === layerTitle ? "" : title },
  box: () => pathBox(d),
});

function square({ at, title }: Mark, reach: number): Item {
  const [x, y] = [fixed(at[0] - reach, 1), fixed(at[1] - reach, 1)];
  const side = 2 * reach;
  return {
    element: { tag: "path", attributes: { d: `M${x} ${y}h${side}v${side}h-${side}z` }, title },
    box: () => around(at, reach),
  };
}

function dot({ at: [cx, cy], radius: r = 7, title }: Mark, style: Attributes = {}): Item {
  return {
    element: { tag: "circle", attributes: { cx, cy, r, ...style }, title },
    box: () => around([cx, cy], r),
  };
}

function bridge({ at, label = "", title, approximate }: Mark): Item {
  const diamond: Attributes = {
    d: "M0-26 26 0 0 26-26 0z",
    stroke: "#fff",
    "stroke-width": 4,
    ...(approximate && { "stroke-dasharray": "9 6" }),
  };
  return {
    element: {
      tag: "g",
      attributes: { transform: `translate(${at.map((n) => fixed(n)).join(" ")})` },
      title,
      children: [
        { tag: "path", attributes: diamond },
        { tag: "text", attributes: { y: 8, fill: "#fff" }, text: label },
      ],
    },
    box: () => around(at, 26),
  };
}

/** A way into a station: a square with a picture of it. */
const door = ({ at, title, routes = [] }: Mark, picture: Attributes): Item => ({
  routes,
  element: {
    tag: "g",
    attributes: { transform: `translate(${at.join(" ")})` },
    title,
    children: [
      { tag: "path", attributes: { d: DOOR_BACK } },
      { tag: "path", attributes: picture },
    ],
  },
  box: () => around(at, 10),
});

/** The data doesn't say what easements and station houses have, so those are only dots. */
const entrance = (mark: Mark): Item =>
  /: (Stair|Escalator)/.test(mark.title ?? "")
    ? door(mark, { d: STAIRS, fill: "none", "stroke-width": 2.6 })
    : { ...dot(mark), routes: mark.routes ?? [] };

/** About where a freight customer is, when its track isn't mapped. */
const spotOf = ({ at: [cx, cy], title }: Mark): Item => ({
  element: {
    tag: "circle",
    attributes: {
      cx,
      cy,
      r: SPOT,
      "fill-opacity": 0.15,
      stroke: SIDING,
      "stroke-width": 6,
      "stroke-dasharray": "14 9",
    },
    title,
  },
  box: () => around([cx, cy], SPOT),
});

/** A route's name on the line, in a box. */
function tag({ name, box }: Tag, color: string, title: string, line: string): Item {
  const [left, top, right, bottom] = box.map((n) => fixed(n)) as [number, number, number, number];
  const back = {
    d: `M${left} ${top}L${right} ${top}L${right} ${bottom}L${left} ${bottom}z`,
    fill: "#fff",
    stroke: color,
    "stroke-width": TAG.stroke,
  };
  const words = text(name, [(left + right) / 2, bottom - TAG.row * 0.24], {
    "font-size": TAG.font,
    "font-weight": "bold",
    "text-anchor": "middle",
    fill: color,
    stroke: "none",
  });
  return {
    element: { tag: "g", title, children: [{ tag: "path", attributes: back }, words] },
    box: () => box,
    label: true,
    lines: [line],
  };
}

const placeSign = (kind: PlaceKind, { at, title }: Mark): Item => ({
  element: {
    tag: "g",
    attributes: { transform: `translate(${at.map((n) => fixed(n)).join(" ")})` },
    title,
    children: [
      { tag: "path", attributes: { d: PLACE_BACK, stroke: "#fff", "stroke-width": 5 } },
      { tag: "path", attributes: { d: PLACES[kind].picture, fill: "#fff" } },
    ],
  },
  box: () => around(at, PLACE_REACH),
});

const placeName = ({ text: words, box }: PlacedName): Item =>
  label(
    text(words, [box[0], box[1] + PLACE_NAME * 0.95], {
      textLength: fixed(box[2] - box[0]),
      lengthAdjust: "spacingAndGlyphs",
      ...HALO,
    }),
    box,
  );

function wallNames(
  map: MapData,
  layer: "option-1-names" | "option-2-names",
  ties: Ties,
  measure: Measure,
): Item[] {
  const bridges = (
    ["bridges-new", "bridges-replace", "bridges-parallel", "bridges-modify"] as const
  )
    .flatMap((kind) => map.marks[kind] ?? [])
    .map((mark) => mark.at);
  const names = map.marks[layer] ?? [];
  return spread(names, bridges, measure).map(({ text: name, at: [x, y], box }, i) => {
    const mark = names[i];
    return tied(label(text(name, [x, y + 9], HALO), box), mark && ties.get(mark));
  });
}

function deisLabels(map: MapData): Item[] {
  return map.labels.map(({ text: words, at: [x, y], angle, size, length, bold }) => {
    const turn = (angle * Math.PI) / 180;
    const end: Point = [x + length * Math.cos(turn), y + length * Math.sin(turn)];
    const [left, top, right, bottom] = bounds([[x, y], end]);
    return label(
      {
        tag: "text",
        attributes: {
          x,
          y,
          "font-size": size,
          textLength: length,
          lengthAdjust: "spacingAndGlyphs",
          transform: `rotate(${angle} ${x} ${y})`,
          ...(bold && { "font-weight": "bold" }),
        },
        text: words,
      },
      [left - size, top - size, right + size, bottom + size],
    );
  });
}

/** The color of the letter in a route's bullet. */
export const letterColor = (route: string): string => ("NQRW".includes(route) ? "#000" : "#fff");

/** A station's name, and the symbols of its trains, which are each of their own line. */
function stopName(stop: PlacedStop): Item[] {
  const { lines, system, routes, box } = stop;
  const whole = lines.map((line) => line.text).join(" ");
  // A subway station's outline has its name, and the others have none.
  const title = system === "subway" ? "" : whole;
  const [left, top] = box;
  const bullets = routes.map((route, i): { route: string; at: Point; parts: Element[] } => {
    const x = left + BULLET + i * BULLET_STEP;
    const y = top + lines.length * STOP_LINE + BULLET + 6;
    const color = system === "ibx" ? IBX_PINK : routeColor(route);
    const parts: Element[] = [
      {
        tag: "circle",
        attributes: { cx: fixed(x), cy: fixed(y), r: BULLET, fill: color, stroke: "none" },
      },
      text(route, [x, y + 16], {
        "font-size": 46,
        "text-anchor": "middle",
        fill: letterColor(route),
        stroke: "none",
      }),
    ];
    return { route, at: [x, y], parts };
  });
  const words = lines.map((line, i) =>
    text(line.text, [left, top + i * STOP_LINE + STOP_SIZE * 0.9], {
      textLength: fixed(line.width),
      lengthAdjust: "spacingAndGlyphs",
    }),
  );
  const isOwn = system === "subway"; // whether each symbol is of a line that's there today
  const inside = isOwn ? [] : bullets.flatMap(({ parts }) => parts);
  const name = tied(
    label({ tag: "g", title, children: [...words, ...inside] }, box),
    stopKey(stop),
  );
  const own = bullets.map(
    ({ route, at, parts }): Item => ({
      ...label({ tag: "g", title: `${route} train`, children: parts }, around(at, BULLET)),
      lines: [`subway ${route}`],
    }),
  );
  return isOwn ? [name, ...own] : [name];
}

interface PlacedCurve {
  items: Item[];
  box: Box;
}

function curves(map: MapData, source: "deis" | "study", measure: Measure): PlacedCurve[] {
  const listed = source === "deis" ? map.curves : map.study_curves;
  return listed.map(({ lines, middle: [mx, my], text: words, offset, size }, i) => {
    const [x, y] = [mx + offset[0], my + offset[1]];
    const [w, h] = [measure(words, size) + size * 0.7, size * 1.45];
    const box: Box = [x - w / 2, y - h / 2, x + w / 2, y + h / 2];
    const [x0, y0, x1, y1] = box.map((n) => fixed(n));
    const near: Point = [
      Math.min(Math.max(mx, box[0]), box[2]),
      Math.min(Math.max(my, box[1]), box[3]),
    ];
    const style: Attributes = { fill: "none", "stroke-width": 12, "stroke-opacity": 0.85 };
    const kind = source === "deis" ? "Curve radius" : STUDY_RADIUS;
    const radius = words.startsWith(LOOP)
      ? `Loop radius: ${words.slice(LOOP.length)}`
      : `${kind}: ${words}`;
    const tracks = lines.map((d) => shape(d, style, radius));
    const leader = `M${near.map((n) => fixed(n)).join(" ")}L${fixed(mx)} ${fixed(my)}`;
    const callout: Element[] = [
      { tag: "path", attributes: { d: leader, "stroke-width": 5 } },
      {
        tag: "path",
        attributes: { d: `M${x0} ${y0}H${x1}V${y1}H${x0}z`, fill: "#fff", "stroke-width": 5 },
      },
      text(words, [x, y + size * 0.36], { fill: "#000", stroke: "none" }),
    ];
    const labelBox = bounds([
      [box[0], box[1]],
      [box[2], box[3]],
      [mx, my],
    ]);
    return {
      items: [
        ...tracks,
        label({ tag: "g", attributes: { "font-size": size }, children: callout }, labelBox),
      ].map((item) => tied(item, `${source} curve ${i}`)),
      box,
    };
  });
}

function temporal({ temporal_separation: stretch }: MapData, measure: Measure): Item[] {
  const title =
    `Temporal Separation Alternative: just 2 tracks instead of 3, from ${stretch.starts} to ${stretch.ends}. ` +
    "The main plan has 2 IBX tracks and 1 freight track, while under this alternative, one track would be permanently for the IBX, while the other track would be used by the IBX from 5 AM to 1 AM, and then by freight from 1 AM to 5 AM. The IBX would be single-tracked here overnight, running every 15 minutes. This would avoid replacing 16 bridges and modifying 2 more on a stretch few freight trains use. FRA approval would be needed.";
  const around = outline(stretch);
  const items: Item[] = [
    {
      element: {
        tag: "path",
        attributes: {
          d: path(around, true),
          fill: "#ff4d9d",
          "fill-opacity": 0.06,
          stroke: "#e0007a",
          "stroke-width": 4,
          "stroke-dasharray": "18 9",
          "pointer-events": "stroke",
        },
        title,
      },
      box: () => bounds(around),
    },
  ];
  for (const { mark, lines, box } of ends(stretch, measure)) {
    const style = { d: path(mark, false), fill: "none", stroke: "#e0007a", "stroke-width": 6 };
    items.push({ element: { tag: "path", attributes: style, title }, box: () => box });
    // Each line has a box of its own, since the pointer is on its words anywhere in that.
    for (const { text: words, at, box: around } of lines) {
      items.push(label(text(words, at, HALO), around));
    }
  }
  const { words, at, box } = stretchName(stretch, measure);
  items.push(label(text(words, at, HALO), box));
  return items.map((item) => tied(item, "temporal"));
}

/** The name of the stretch, above its middle. */
function stretchName({ line }: Stretch, measure: Measure): { words: string; at: Point; box: Box } {
  const [x, y] = line[Math.floor(line.length / 2)] ?? [0, 0];
  const words = "Temporal Separation Alternative: two tracks";
  const half = measure(words, 64) / 2;
  return { words, at: [x, y - 260], box: [x - half, y - 324, x + half, y - 240] };
}

/** What a layer has besides shapes. */
function extras(map: MapData, withLegends: boolean, measure: Measure) {
  const marks = (layer: MarkLayer): Mark[] => map.marks[layer] ?? [];
  const curved = curves(map, "deis", measure);
  const studied = curves(map, "study", measure);
  const reserved: Box[] = [
    ...(withLegends ? LEGEND_BOXES : []),
    ...[...curved, ...studied].map((curve) => curve.box),
    ...ends(map.temporal_separation, measure).flatMap((end) => end.taken),
    stretchName(map.temporal_separation, measure).box,
  ];
  // The DEIS legend covers a few stations, whose names would point at nothing.
  const covered = (at: Point) =>
    withLegends && LEGEND_BOXES.some((legend) => overlap(legend, around(at, 0.5)) > 0);
  // The stations' big names replace the DEIS's small ones.
  const labels = map.labels.filter((own) => !isStationName(own, map.stations));
  const stops = placeStops(
    { ...map, labels, stops: map.stops.filter((stop) => !covered(stop.at)) },
    reserved,
    measure,
  );
  const ties = tiesOf(map, stops);
  const kinds = Object.keys(PLACES) as PlaceKind[];
  const near = kinds.map((kind) => ({
    kind,
    places: marks(`places-${kind}`).filter(({ at }) => !covered(at)),
  }));
  const signs = near.flatMap(({ places }) => places.map(({ at }) => at));
  // Libraries are many, and their names mostly only say that they're libraries.
  const named = near.filter(({ kind }) => kind !== "library");
  const placed = placeNames(
    { ...map, labels },
    named.map(({ places }) => places),
    { signs, taken: [...reserved, ...stops.map(({ box }) => box)] },
    measure,
  );
  const customers = marks("freight-customers");
  const taken = [
    ...reserved,
    ...stops.map(({ box }) => box),
    ...placed.flat().map(({ box }) => box),
  ];
  const beside = (named: Mark[]): PlacedName[] => {
    const signs = named.map(({ at }) => at);
    const found = placeNames({ ...map, labels }, [named], { signs, taken }, measure).flat();
    taken.push(...found.map(({ box }) => box));
    return found;
  };
  const customerNames = beside(customers);
  const own = deisLabels({ ...map, labels });
  const shapesIn = (...names: ShapeLayer[]) => names.flatMap((name) => map.shapes[name] ?? []);
  const signsTaken = [...signs, ...customers.map(({ at }) => at)].map((at) =>
    around(at, PLACE_REACH),
  );
  const places = {
    taken: [...taken, ...signsTaken, ...own.map(({ box }) => box())],
    page: [map.width, map.height] as const,
  };
  const lirrTags = tagsAlong(
    shapesIn("existing-lirr", "existing-lirr-under").map(({ d, routes = [] }) => ({
      d,
      names: routes,
    })),
    { ...places, apart: 2200, tracks: [] },
    measure,
  );
  const busTags = tagsAlong(
    shapesIn("bus-routes").map(({ d, title = "" }) => ({ d, names: routesIn(title) })),
    {
      ...places,
      apart: 1300,
      taken: [...places.taken, ...lirrTags.map(({ box }) => box)],
      tracks: shapesIn("ibx-tracks", "ibx-tracks-under"),
    },
    measure,
  );
  const placeItems = (kind: PlaceKind): Item[] => [
    ...(near.find((each) => each.kind === kind)?.places ?? []).map((mark, i) =>
      tied(placeSign(kind, mark), `${kind} ${i}`),
    ),
    ...(placed[named.findIndex((each) => each.kind === kind)] ?? []).map((name, i) =>
      tied(placeName(name), `${kind} ${i}`),
    ),
  ];
  const names = (system: PlacedStop["system"]) =>
    stops.filter((stop) => stop.system === system).flatMap(stopName);
  const items: Partial<Record<LayerId, Item[]>> = {
    moderate: marks("moderate").map((mark) => dot(mark)),
    severe: marks("severe").map((mark) => dot(mark)),
    labels: own,
    "existing-entrances": marks("existing-entrances").map(entrance),
    "existing-elevators": marks("existing-elevators").map((mark) =>
      door(mark, { d: LIFT, fill: "#fff", stroke: "none" }),
    ),
    "existing-subway-names": names("subway"),
    "existing-lirr-names": [
      ...names("lirr"),
      ...lirrTags.map((each) => tag(each, LIRR, `LIRR ${each.name}`, `lirr ${each.name}`)),
    ],
    "ibx-stations": names("ibx"),
    "speed-limit": marks("speed-limit").map((mark) => {
      const { label: words = "", at } = mark;
      const box: Box = [at[0], at[1] - 48, at[0] + measure(words, 48), at[1] + 10];
      const name = text(words, at, { "text-anchor": "start", ...HALO });
      return tied(label(name, box), ties.get(mark));
    }),
    "option-1-names": wallNames(map, "option-1-names", ties, measure),
    "option-2-names": wallNames(map, "option-2-names", ties, measure),
    "temporal-separation": temporal(map, measure),
    "curve-radii": curved.flatMap((curve) => curve.items),
    pel: studied.flatMap((curve) => curve.items),
    "freight-customers": customers.flatMap((mark, i): Item[] => {
      const name = customerNames[i];
      const items = [
        ...(mark.approximate ? [spotOf(mark)] : []),
        ...(name ? [placeName(name)] : []),
      ];
      return items.map((item) => tied(item, ties.get(mark)));
    }),
    "bus-routes": busTags.map((each) =>
      tag(each, BUS.color, `${each.name} bus`, `bus ${each.name}`),
    ),
    "places-ferry": placeItems("ferry"),
    "places-hospital": placeItems("hospital"),
    "places-college": placeItems("college"),
    "places-library": placeItems("library"),
    "places-museum": placeItems("museum"),
    "places-shopping": placeItems("shopping"),
    staging: marks("staging").map((mark) => square(mark, 24)),
    "bridges-new": marks("bridges-new").map(bridge),
    "bridges-replace": marks("bridges-replace").map((mark) => tied(bridge(mark), ties.get(mark))),
    "bridges-parallel": marks("bridges-parallel").map((mark) => tied(bridge(mark), ties.get(mark))),
    "bridges-modify": marks("bridges-modify").map((mark) => tied(bridge(mark), ties.get(mark))),
  };
  return { items, ties };
}

/** A layer's shapes, when the table doesn't say: those with its own name. */
const shapesOf = (id: LayerId): Part[] =>
  SHAPE_LAYERS.filter((name) => name === id).map((from) => ({ from }));

/** A layer with everything in it, from the bottom up. The layers inside it are above its own items. */
export interface Drawn {
  layer: KnownLayer;
  hidden: boolean;
  items: Item[];
  inner: Drawn[];
}

const LEGENDS = true; // whether they're drawn, if the options don't say

/** Every layer to draw, without those that are hidden and not to be kept. */
export function drawn(map: MapData, options: Options = {}): Drawn[] {
  const { hidden = OFF_AT_FIRST, legends = LEGENDS, measure = boldWidth, within } = options;
  const keepHidden = options.keepHidden || legends;
  const page: Box = [0, 0, map.width, map.height];
  const area = options.area ?? page;
  const { items: found, ties } = extras(map, legends, measure);

  const crops = options.area !== undefined || within !== undefined;
  const reach = within ?? page;
  const kept = ({ box, label: isLabel }: Item): boolean => {
    if (!crops) return true;
    if (within && isLabel && !inside(box(), within)) return false;
    const [left, top, right, bottom] = box();
    const m = CROP_MARGIN;
    const grown: Box = [left - m, top - m, right + m, bottom + m];
    return touches(grown, area) && touches(grown, reach);
  };

  const linesAt = (
    from: ShapeLayer,
    { d, title = "", routes = [] }: Shape,
  ): Pick<Item, "routes" | "lines"> => {
    if (from === "bus-routes") return { lines: routesIn(title).map((route) => `bus ${route}`) };
    if (from === "existing-lirr" || from === "existing-lirr-under") {
      return { lines: routes.map((route) => `lirr ${route}`) };
    }
    if (from === "existing-subway" || from === "existing-subway-under") {
      return { routes, lines: routes.map((route) => `subway ${route}`) };
    }
    if (from !== "existing-boxes" && from !== "existing-platforms") return {};
    const stop = stationOf(title, edges([d]).flat(), map.stops);
    return stop ? { routes: stop.routes } : {};
  };
  const contents = ({ id, hover: layerHover, parts }: KnownLayer): Item[] => {
    const [first = [], ...rest] = (parts ?? shapesOf(id)).map(
      ({ from, style = {}, hover: partHover }) => {
        let all: Tied[] = (map.shapes[from] ?? []).map((each) => {
          const of = ties.get(each);
          return of ? { ...each, of } : each;
        });
        if (from === "platforms") {
          all = all.map((platform) => {
            const station = platformStation(platform.d, map.stations);
            if (!station || platform.title) return platform;
            const { length, width } = platformSize(platform.d);
            const long = 5 * Math.round((length * map.feet_per_pixel) / 5);
            const wide = Math.round(width * map.feet_per_pixel);
            const size = `~${long} ft long, ~${wide} ft wide`;
            return { ...platform, title: `IBX platform at ${station.name} (${size})` };
          });
        }
        if (from === "existing-platforms") {
          all = all.map((platform) => {
            const station = lirrStationOf(platform, map.stops);
            return station ? { ...platform, title: lirrTitle(station.name) } : platform;
          });
        }
        const shapes = options.joined ? tiled(all) : all;
        return shapes.map((each) => {
          const { d, title = partHover, of } = each;
          return tied({ ...shape(d, style, title, layerHover), ...linesAt(from, each) }, of);
        });
      },
    );
    return [first, found[id] ?? [], ...rest].flat().filter(kept);
  };

  const inLayer = (parent: LayerId | undefined): Drawn[] =>
    LAYERS.filter((layer) => layer.parent === parent)
      .filter(({ id }) => keepHidden || !hidden.has(id))
      .map((layer) => ({
        layer,
        hidden: hidden.has(layer.id),
        items: contents(layer),
        inner: inLayer(layer.id),
      }));
  return inLayer(undefined);
}

export function group({ layer, hidden, items, inner }: Drawn): string {
  const attributesOf = {
    id: layer.id,
    "inkscape:groupmode": "layer",
    "inkscape:label": layer.name,
    ...layer.style,
    ...(hidden && { display: "none" }),
  };
  const title = layer.hover ? serialize({ tag: "title", text: layer.hover }) : "";
  const contents = items.map(({ element }) => `${serialize(element)}\n`).join("");
  return `<g${attributes(attributesOf)}>\n${title}${contents}${inner.map(group).join("")}</g>\n`;
}

/** The start of a file that shows an area. */
export function opening(area: Box, [wide, tall]: readonly [number, number], defs = ""): string {
  const [left, top] = area;
  const [width, height] = [area[2] - left, area[3] - top];
  return [
    `<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" viewBox="${left} ${top} ${width} ${height}" width="${wide}" height="${tall}" font-family="${FONT}">\n`,
    "<title>Interborough Express alignment, traced from DEIS Appendices 11C and 11E</title>\n",
    defs,
    `<path fill="#fff" d="M${left} ${top}h${width}v${height}h${-width}z"/>\n`,
  ].join("");
}

export function render(map: MapData, options: Options = {}): string {
  const { hidden = OFF_AT_FIRST, legends: withLegends = LEGENDS, within } = options;
  const area = options.area ?? [0, 0, map.width, map.height];
  const width = area[2] - area[0];
  const height = area[3] - area[1];
  const [wide, tall] = options.size ?? [fixed(width / 10), fixed(height / 10)];

  const small = Math.min(width, height) * 0.018;
  const at: Point = [area[2] - small * 0.6, area[3] - small * 0.6];
  const creditStyle = { "font-size": fixed(small, 1), "text-anchor": "end", ...HALO };
  const credit = options.credit
    ? serialize(text(options.credit, at, { ...creditStyle, "stroke-width": fixed(small / 4, 1) }))
    : "";
  const clip = within
    ? `<clipPath id="within"><path d="M${within[0]} ${within[1]}H${within[2]}V${within[3]}H${within[0]}z"/></clipPath>`
    : "";
  const css = options.css ? `<style>${options.css}</style>\n` : "";
  return [
    opening(area, [wide, tall], `${css}<defs>${DECK_PATTERN}${clip}</defs>\n`),
    within ? '<g clip-path="url(#within)">\n' : "",
    ...drawn(map, options).map(group),
    within ? "</g>\n" : "",
    withLegends ? legends(map, (id) => !hidden.has(id)) : "",
    credit,
    "</svg>\n",
  ].join("");
}
