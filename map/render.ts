/** Draws the map as SVG. */

import { around, type Box, bounds, inside, overlap, pathPoints, touches } from "./boxes.ts";
import {
  DECK_PATTERN,
  type KnownLayer,
  LAYERS,
  type LayerId,
  OFF_AT_FIRST,
  type Part,
} from "./layers.ts";
import { LEGEND_BOXES, legends } from "./legends.ts";
import { type MapData, type Mark, type MarkLayer, type Point, SHAPE_LAYERS } from "./mapdata.ts";
import { BULLET, BULLET_STEP, type PlacedStop, placeStops, STOP_SIZE, spread } from "./place.ts";
import { type Attributes, attributes, type Element, type Hover, serialize } from "./svg.ts";
import { ends, outline } from "./temporal.ts";
import { boldWidth, FONT, type Measure } from "./text.ts";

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
  /** The picture's size, if it isn't a tenth of the map's. */
  size?: readonly [number, number];
  hover?: Hover;
  /** CSS to include, such as an embedded font. */
  css?: string;
  /** Whose data this is, written in the bottom corner. */
  credit?: string;
  measure?: Measure;
}

/** Something to draw, and where it is, to know whether a crop includes it. */
interface Item {
  element: Element;
  box: () => Box;
  label?: true; // which is no use cut in half
}

const label = (element: Element, box: Box): Item => ({ element, box: () => box, label: true });

const HALO: Attributes = {
  stroke: "#fff",
  "stroke-width": 7,
  "stroke-linejoin": "round",
  "paint-order": "stroke",
};
const CROP_MARGIN = 20; // for the width of lines, which the boxes leave out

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
const routeColor = (route: string): string =>
  Object.keys(COLORS).find((color) => COLORS[color]?.includes(route)) ?? "#808183";

function text(words: string, [x, y]: Point, more: Attributes = {}): Element {
  return { tag: "text", attributes: { x: fixed(x), y: fixed(y), ...more }, text: words };
}

/** A shape, with hover text only if it isn't the same as its layer's. */
const shape = (d: string, style: Attributes, title?: string, layerTitle?: string): Item => ({
  element: { tag: "path", attributes: { d, ...style }, title: title === layerTitle ? "" : title },
  box: () => bounds(pathPoints(d)),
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

const RING: Attributes = { stroke: "#000", "stroke-width": 2 };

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

function wallNames(map: MapData, layer: "option-1-names" | "option-2-names", measure: Measure) {
  const bridges = (
    ["bridges-new", "bridges-replace", "bridges-parallel", "bridges-modify"] as const
  )
    .flatMap((kind) => map.marks[kind] ?? [])
    .map((mark) => mark.at);
  return spread(map.marks[layer] ?? [], bridges, measure).map(({ text: name, at: [x, y], box }) =>
    label(text(name, [x, y + 9], HALO), box),
  );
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

function stopName({ name, width, routes, box }: PlacedStop): Item {
  const [left, top] = box;
  const bullets = routes.flatMap((route, i): Element[] => {
    const x = left + BULLET + i * BULLET_STEP;
    const y = top + STOP_SIZE * 1.15 + BULLET + 6;
    const color = routeColor(route);
    return [
      {
        tag: "circle",
        attributes: { cx: fixed(x), cy: fixed(y), r: BULLET, fill: color, stroke: "none" },
      },
      text(route, [x, y + 16], {
        "font-size": 46,
        "text-anchor": "middle",
        fill: "NQRW".includes(route) ? "#000" : "#fff",
        stroke: "none",
      }),
    ];
  });
  const words = text(name, [left, top + STOP_SIZE * 0.9], {
    textLength: fixed(width),
    lengthAdjust: "spacingAndGlyphs",
  });
  return label({ tag: "g", children: [words, ...bullets] }, box);
}

interface PlacedCurve {
  items: Item[];
  box: Box;
}

function curves(map: MapData, measure: Measure): PlacedCurve[] {
  return map.curves.map(({ lines, middle: [mx, my], text: words, offset, size }) => {
    const [x, y] = [mx + offset[0], my + offset[1]];
    const [w, h] = [measure(words, size) + size * 0.7, size * 1.45];
    const box: Box = [x - w / 2, y - h / 2, x + w / 2, y + h / 2];
    const [x0, y0, x1, y1] = box.map((n) => fixed(n));
    const near: Point = [
      Math.min(Math.max(mx, box[0]), box[2]),
      Math.min(Math.max(my, box[1]), box[3]),
    ];
    const style: Attributes = { fill: "none", "stroke-width": 12, "stroke-opacity": 0.85 };
    const tracks = lines.map((d) => shape(d, style, `Estimated radius: ${words}`));
    const leader = `M${near.map((n) => fixed(n)).join(" ")}L${fixed(mx)} ${fixed(my)}`;
    const callout: Element[] = [
      { tag: "path", attributes: { d: leader, "stroke-width": 5 } },
      {
        tag: "path",
        attributes: { d: `M${x0} ${y0}H${x1}V${y1}H${x0}z`, fill: "#fff", "stroke-width": 5 },
      },
      text(words, [x, y + size * 0.36], { "font-size": size, fill: "#000", stroke: "none" }),
    ];
    const labelBox = bounds([
      [box[0], box[1]],
      [box[2], box[3]],
      [mx, my],
    ]);
    return {
      items: [...tracks, ...callout.map((element) => label(element, labelBox))],
      box,
    };
  });
}

function temporal({ temporal_separation: stretch }: MapData, measure: Measure): Item[] {
  const title = `Temporal Separation Alternative: two tracks instead of three, from ${stretch.starts} to ${stretch.ends}`;
  const around = outline(stretch);
  const items: Item[] = [
    {
      element: {
        tag: "path",
        attributes: {
          d: path(around, true),
          fill: "#ff4d9d",
          "fill-opacity": 0.1,
          stroke: "#e0007a",
          "stroke-width": 14,
          "stroke-dasharray": "60 24",
          "pointer-events": "stroke",
        },
        title,
      },
      box: () => bounds(around),
    },
  ];
  for (const { mark, lines, box } of ends(stretch, measure)) {
    const style = { d: path(mark, false), fill: "none", stroke: "#e0007a", "stroke-width": 24 };
    items.push({ element: { tag: "path", attributes: style, title }, box: () => box });
    for (const { text: words, at } of lines) {
      items.push(label(text(words, at, HALO), box));
    }
  }
  const middle = stretch.line[Math.floor(stretch.line.length / 2)];
  if (middle) {
    const words = "Temporal Separation Alternative: two tracks";
    const at: Point = [middle[0], middle[1] - 260];
    const half = measure(words, 64) / 2;
    const box: Box = [at[0] - half, at[1] - 64, at[0] + half, at[1] + 20];
    items.push(label(text(words, at, HALO), box));
  }
  return items;
}

/** What a layer has besides shapes. */
function extras(map: MapData, withLegends: boolean, measure: Measure) {
  const marks = (layer: MarkLayer): Mark[] => map.marks[layer] ?? [];
  const curved = curves(map, measure);
  const reserved: Box[] = [
    ...(withLegends ? LEGEND_BOXES : []),
    ...curved.map((curve) => curve.box),
    ...ends(map.temporal_separation, measure).map((end) => end.box),
  ];
  // The DEIS legend covers a few stations, whose names would point at nothing.
  const covered = (at: Point) =>
    withLegends && LEGEND_BOXES.some((legend) => overlap(legend, around(at, 0.5)) > 0);
  const stops = placeStops(
    { ...map, stops: map.stops.filter((stop) => !covered(stop.at)) },
    reserved,
    measure,
  );
  const names = (system: "subway" | "lirr") =>
    stops.filter((stop) => stop.system === system).map(stopName);
  const items: Partial<Record<LayerId, Item[]>> = {
    moderate: marks("moderate").map((mark) => dot(mark, RING)),
    severe: marks("severe").map((mark) => dot(mark, RING)),
    labels: deisLabels(map),
    "existing-entrances": marks("existing-entrances").map((mark) => dot(mark)),
    "existing-elevators": marks("existing-elevators").map((mark) => square(mark, 7)),
    "existing-subway-names": names("subway"),
    "existing-lirr-names": names("lirr"),
    "speed-limit": marks("speed-limit").map(({ label: words = "", at }) =>
      label(text(words, at, { "text-anchor": "start", ...HALO }), [
        at[0],
        at[1] - 48,
        at[0] + measure(words, 48),
        at[1] + 10,
      ]),
    ),
    "option-1-names": wallNames(map, "option-1-names", measure),
    "option-2-names": wallNames(map, "option-2-names", measure),
    "temporal-separation": temporal(map, measure),
    "curve-radii": curved.flatMap((curve) => curve.items),
    staging: marks("staging").map((mark) => square(mark, 24)),
    "bridges-new": marks("bridges-new").map(bridge),
    "bridges-replace": marks("bridges-replace").map(bridge),
    "bridges-parallel": marks("bridges-parallel").map(bridge),
    "bridges-modify": marks("bridges-modify").map(bridge),
  };
  return items;
}

/** A layer's shapes, when the table doesn't say: those with its own name. */
const shapesOf = (id: LayerId): Part[] =>
  SHAPE_LAYERS.filter((name) => name === id).map((from) => ({ from }));

export function render(map: MapData, options: Options = {}): string {
  const {
    hidden = OFF_AT_FIRST,
    legends: withLegends = true,
    hover = "title",
    measure = boldWidth,
    within,
  } = options;
  const keepHidden = options.keepHidden || withLegends;
  const page: Box = [0, 0, map.width, map.height];
  const area = options.area ?? page;
  const width = area[2] - area[0];
  const height = area[3] - area[1];
  const [wide, tall] = options.size ?? [fixed(width / 10), fixed(height / 10)];
  const found = extras(map, withLegends, measure);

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
  const draw = (items: readonly Item[]): string =>
    items
      .filter(kept)
      .map(({ element, box, label: isLabel }) => {
        // For the page to know which labels an edge would cut.
        const spot = hover === "data" && isLabel && { "data-box": box().map(Math.round).join(" ") };
        const { attributes: own } = element;
        return `${serialize(spot ? { ...element, attributes: { ...own, ...spot } } : element, hover)}\n`;
      })
      .join("");

  const contents = ({ id, hover: layerHover, parts, passes }: KnownLayer): string => {
    const drawn = (parts ?? shapesOf(id)).map(({ from, style = {}, hover: partHover }) => {
      const shapes = map.shapes[from] ?? [];
      return draw(shapes.map(({ d, title = partHover }) => shape(d, style, title, layerHover)));
    });
    // Outlines printed around markers go over the markers.
    drawn.splice(1, 0, draw(found[id] ?? []));
    const body = drawn.join("");
    if (!passes) return body;
    const uses = passes.map((s) => `<use href="#building-shapes"${attributes(s)}/>\n`);
    return `<defs><g id="building-shapes">\n${body}</g></defs>\n${uses.join("")}`;
  };

  const layer = (of: KnownLayer): string => {
    const hides = hidden.has(of.id);
    if (hides && !keepHidden) return "";
    const inner = LAYERS.filter((other) => other.parent === of.id).map(layer);
    const attributesOf = {
      id: of.id,
      "inkscape:groupmode": "layer",
      "inkscape:label": of.name,
      ...of.style,
      ...(of.hover && hover === "data" && { "data-title": of.hover }),
      ...(hides && { display: "none" }),
    };
    const title =
      of.hover && hover === "title" ? serialize({ tag: "title", text: of.hover }, hover) : "";
    return `<g${attributes(attributesOf)}>\n${title}${contents(of)}${inner.join("")}</g>\n`;
  };

  const small = Math.min(width, height) * 0.018;
  const at: Point = [area[2] - small * 0.6, area[3] - small * 0.6];
  const creditStyle = { "font-size": fixed(small, 1), "text-anchor": "end", ...HALO };
  const credit = options.credit
    ? serialize(
        text(options.credit, at, { ...creditStyle, "stroke-width": fixed(small / 4, 1) }),
        hover,
      )
    : "";
  const clip = within
    ? `<clipPath id="within"><path d="M${within[0]} ${within[1]}H${within[2]}V${within[3]}H${within[0]}z"/></clipPath>`
    : "";
  return [
    `<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" viewBox="${area[0]} ${area[1]} ${width} ${height}" width="${wide}" height="${tall}" font-family="${FONT}">\n`,
    "<title>Interborough Express alignment, traced from DEIS Appendices 11C and 11E</title>\n",
    options.css ? `<style>${options.css}</style>\n` : "",
    `<defs>${DECK_PATTERN}${clip}</defs>\n`,
    `<path fill="#fff" d="M${area[0]} ${area[1]}h${width}v${height}h${-width}z"/>\n`,
    within ? '<g clip-path="url(#within)">\n' : "",
    ...LAYERS.filter((of) => !of.parent).map(layer),
    within ? "</g>\n" : "",
    withLegends ? legends(map, (id) => !hidden.has(id)) : "",
    credit,
    "</svg>\n",
  ].join("");
}
