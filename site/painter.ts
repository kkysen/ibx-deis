/** Paints parts of the map on a canvas, and says what's at a point of it. */

import { type Box, bounds, inside, touches } from "../map/boxes.ts";
import { rings } from "../map/cut.ts";
import type { Header, Ink, Style, Words } from "../map/ink.ts";
import type { LayerId } from "../map/layers.ts";
import type { Point } from "../map/mapdata.ts";
import { FONT } from "../map/text.ts";

const LEGIBLE = 3; // canvas pixels: smaller letters than this aren't drawn
const DECK = { size: 26, line: 3.5, color: "#ff8c00" }; // the hatching, as `DECK_PATTERN` has it

const EDGE = { dark: "#000", light: "#fff", wide: 9, narrow: 5 }; // of an outline, in page pixels

type Canvas = OffscreenCanvasRenderingContext2D;

/** What to show. */
export interface Shown {
  hidden: ReadonlySet<LayerId>;
  within?: Box | undefined; // the only part to show, without the labels that its edge cuts
}

/** A sign on a line, such as the name of a bus route. */
export interface Sign {
  path: string; // around it
  box: Box;
}

/** One shape to outline, as what the pointer is on. */
export interface Outlined {
  path: string;
  at: readonly [number, number];
  line?: { color: string; width: number }; // if it's only a line, and not filled
  over?: Sign; // if it's a sign on lines, which they mustn't cover
  box?: Box; // around it, if that's known, so that it can be skipped where it doesn't show
}

/** What the pointer is on. */
export interface Found {
  title: string;
  layers: LayerId[]; // that it's in, from the outermost
  routes: readonly string[]; // the subway lines that stop at it
  lines: readonly string[]; // the whole lines that it's of
  shapes: Outlined[];
}

/** How much farther from the pointer the IBX can be than other things. */
export const IBX_REACH = 1.5;

/** Whether a point is on a line of lettering that isn't turned, and starts where it's drawn. */
function onWords({ at: [left, base] = [0, 0], words, box }: Ink, [x, y]: Point): boolean {
  if (!words) return false;
  if (words.length === undefined) return inside([x, y, x, y], box);
  const { size: tall, length = 0 } = words;
  const right = left + length;
  return x >= left && x <= right && y >= base - tall && y <= base + tall / 4;
}

/** Distances up to one, small first, so that the nearest thing is met before those farther away. */
const steps = (far: number): number[] =>
  Array.from({ length: STEPS }, (_, i) => (far * (i + 1)) / STEPS);
const STEPS = 8;

export class Painter {
  readonly #paths = new Map<Ink, Path2D>();
  readonly #widths = new Map<Ink, number>();
  readonly #decks = new Map<number, CanvasPattern | null>();

  constructor(private readonly header: Header) {}

  #path(ink: Ink): Path2D {
    let path = this.#paths.get(ink);
    if (!path) {
      path = new Path2D(ink.path);
      this.#paths.set(ink, path);
    }
    return path;
  }

  #layersShown({ hidden }: Shown): boolean[] {
    return this.header.layers.map((ids) => !ids.some((id) => hidden.has(id)));
  }

  /** Paints an area so that its corner is at the canvas's, from things in their order. */
  paint(canvas: Canvas, inks: readonly Ink[], area: Box, scale: number, shown: Shown): void {
    const shows = this.#layersShown(shown);
    const { within } = shown;
    const base = () => canvas.setTransform(scale, 0, 0, scale, -area[0] * scale, -area[1] * scale);
    canvas.setTransform(1, 0, 0, 1, 0, 0);
    canvas.fillStyle = "#fff";
    canvas.fillRect(0, 0, canvas.canvas.width, canvas.canvas.height);
    base();
    canvas.save();
    if (within) clip(canvas, within);
    let last = -1;
    for (const ink of inks) {
      if (!shows[ink.layers] || !touches(ink.box, area)) continue;
      const { words } = ink;
      if (words && words.size * scale < LEGIBLE) continue;
      if (within && words && !inside(ink.box, within)) continue;
      const style = this.header.styles[ink.style] ?? {};
      if (ink.style !== last) this.#dress(canvas, style, scale);
      last = ink.style;
      if (!words && !ink.at && !ink.clip) {
        this.#shape(canvas, style, this.#path(ink));
        continue;
      }
      canvas.save();
      if (ink.clip) clip(canvas, ink.box);
      if (ink.at) canvas.translate(...ink.at);
      if (words) this.#words(canvas, style, ink, words);
      else this.#shape(canvas, style, this.#path(ink));
      canvas.restore();
    }
    canvas.restore();
  }

  #dress(canvas: Canvas, style: Style, scale: number): void {
    if (style.fill) {
      canvas.fillStyle = style.fill === "deck" ? (this.#deck(canvas, scale) ?? "#fff") : style.fill;
    }
    if (!style.stroke) return;
    canvas.strokeStyle = style.stroke;
    canvas.lineWidth = style.width ?? 1;
    canvas.lineJoin = style.join ?? "miter";
    canvas.lineCap = style.cap ?? "butt";
    canvas.miterLimit = 4; // what SVG has if it isn't told
    canvas.setLineDash(style.dash ?? []);
  }

  #shape(
    canvas: Canvas,
    { fill, fillOpacity = 1, evenodd, stroke, strokeOpacity = 1 }: Style,
    path: Path2D,
  ): void {
    if (fill) {
      canvas.globalAlpha = fillOpacity;
      canvas.fill(path, evenodd ? "evenodd" : "nonzero");
    }
    if (stroke) {
      canvas.globalAlpha = strokeOpacity;
      canvas.stroke(path);
    }
    canvas.globalAlpha = 1;
  }

  /** Draws one line of text at the canvas's origin. */
  #words(
    canvas: Canvas,
    style: Style,
    ink: Ink,
    { text, size, bold, middle, length, angle }: Words,
  ): void {
    const font = `${bold ? "bold " : ""}${size}px ${FONT}`;
    if (canvas.font !== font) canvas.font = font;
    canvas.textAlign = middle ? "center" : "left";
    if (angle) canvas.rotate((angle * Math.PI) / 180);
    if (length !== undefined) {
      let width = this.#widths.get(ink);
      if (width === undefined) {
        width = canvas.measureText(text).width;
        this.#widths.set(ink, width);
      }
      canvas.scale(length / width, 1);
    }
    const fill = () => style.fill && canvas.fillText(text, 0, 0);
    if (!style.under) fill();
    if (style.stroke) canvas.strokeText(text, 0, 0);
    if (style.under) fill();
  }

  /** The hatching of decks, drawn sharp for a scale. */
  #deck(canvas: Canvas, scale: number): CanvasPattern | null {
    const side = Math.max(4, Math.round(DECK.size * scale));
    let pattern = this.#decks.get(side);
    if (pattern === undefined) {
      const tile = new OffscreenCanvas(side, side);
      const lines = tile.getContext("2d");
      if (!lines) return null;
      lines.fillStyle = DECK.color;
      lines.fillRect(0, 0, (DECK.line * side) / DECK.size, side);
      pattern = canvas.createPattern(tile, "repeat");
      pattern?.setTransform(new DOMMatrix().rotate(45).scale(DECK.size / side));
      this.#decks.set(side, pattern);
    }
    return pattern;
  }

  /**
   * What to name at a point: what's right under it, or else something close by.
   * The IBX can be a little farther away than the rest,
   * and shading only counts where there is nothing else, since it's under so much.
   * Areas can be on top of each other, so the smallest is the one that's named.
   */
  named(
    canvas: Canvas,
    inks: readonly Ink[],
    at: Point,
    reach: number, // map pixels
    shown: Shown,
  ): Found | undefined {
    const ibx = inks.filter(({ kind }) => kind === "ibx");
    const areas = inks.filter(({ kind }) => kind === "area");
    const others = inks.filter(({ kind }) => kind !== "area");
    const far = IBX_REACH * reach;
    const tries: [Ink[], number][] = [
      [others, 0],
      ...steps(far).map((near): [Ink[], number] => [ibx, near]),
      ...steps(reach).map((near): [Ink[], number] => [others, near]),
      ...[0, ...steps(reach)].map((near): [Ink[], number] => [areas, near]),
    ];
    for (const [among, near] of tries) {
      const found = this.#at(canvas, among, inks, at, near, shown);
      if (found) return found;
    }
    return undefined;
  }

  /** The topmost thing within some distance of a point, if that has any hover text. */
  #at(
    canvas: Canvas,
    inks: readonly Ink[],
    all: readonly Ink[], // which have the other parts of what's found
    [x, y]: Point,
    near: number,
    shown: Shown,
  ): Found | undefined {
    const { within } = shown;
    if (within && !inside([x, y, x, y], within)) return undefined;
    const at: Box = [x - near, y - near, x + near, y + near];
    const shows = this.#layersShown(shown);
    canvas.setTransform(1, 0, 0, 1, 0, 0);
    const touched = (ink: Ink, path = this.#path(ink)): boolean => {
      const { fill, evenodd, stroke, width = 1 } = this.header.styles[ink.style] ?? {};
      const [dx, dy] = ink.at ?? [0, 0];
      if (stroke || near) {
        // A line as wide as this holds just the points that are near enough.
        canvas.lineWidth = (stroke ? width : 0) + 2 * near;
        canvas.setLineDash([]);
        if (canvas.isPointInStroke(path, x - dx, y - dy)) return true;
      }
      const rule = evenodd ? "evenodd" : "nonzero";
      return Boolean(
        fill && ink.hover !== "stroke" && canvas.isPointInPath(path, x - dx, y - dy, rule),
      );
    };
    const isHit = (ink: Ink): boolean =>
      ink.hover !== "none" &&
      shows[ink.layers] === true &&
      touches(at, ink.box) &&
      (ink.hover === "words" ? near === 0 && onWords(ink, [x, y]) : touched(ink));
    // One path can have many areas, of which only those at the point count.
    const sizeAt = (ink: Ink): number =>
      Math.min(
        ...(ink.path ?? "")
          .split(/(?=M)/)
          .filter((part) => part && touched(ink, new Path2D(part)))
          .map((part) => size(bounds(rings(part).flat()))),
      );
    const hit =
      inks[0]?.kind === "area"
        ? inks
            .filter(isHit)
            .map((ink) => ({ ink, size: sizeAt(ink) }))
            .reduceRight<{ ink: Ink; size: number } | undefined>(
              (a, b) => (a && a.size <= b.size ? a : b),
              undefined,
            )?.ink
        : inks.findLast(isHit);
    if (!hit?.title) return undefined;
    const parts =
      hit.group === undefined
        ? [hit]
        : all.filter(({ group, layers }) => group === hit.group && shows[layers]);
    const own = parts.map((ink) => ({
      ink,
      outlined: this.#outlined(ink, (path) => touched(ink, path)),
    }));
    const hasLines = own.some(({ outlined }) => outlined.some(({ line }) => line));
    const shapes = own.flatMap(({ ink: { box, lines, at }, outlined }) =>
      outlined.map((each) => {
        const isSign = !at && !each.line && (hasLines || lines);
        return isSign ? { ...each, over: { path: each.path, box } } : each;
      }),
    );
    // The words of a label are all in the same frame.
    const frames = new Set(
      parts.filter(({ hover }) => hover === "words").map(({ box }) => frame(box)),
    );
    const labels = [...frames].map((path): Outlined => ({ path, at: [0, 0] }));
    const layers = this.header.layers[hit.layers] ?? [];
    const routes = parts.find((ink) => ink.routes)?.routes ?? [];
    return {
      title: hit.title,
      layers,
      routes,
      lines: hit.lines ?? [],
      shapes: [...shapes, ...labels],
    };
  }

  /** What to outline of a thing. Many that look the same can be in one path, so it's only a part. */
  #outlined(ink: Ink, touched: (path: Path2D) => boolean): Outlined[] {
    if (ink.path === undefined || ink.words) return [];
    const { fill, stroke, width = 1 } = this.header.styles[ink.style] ?? {};
    const all = ink.path.split(/(?=M)/);
    const its = all.filter((part) => touched(new Path2D(part)));
    const at = ink.at ?? ([0, 0] as const);
    const line = !fill && stroke ? { line: { color: stroke, width } } : {};
    if (ink.group !== undefined || all.length === 1) return [{ path: ink.path, at, ...line }];
    if (line.line) return [{ path: its.join(""), at, ...line }];
    // The smallest outline around the point is the shape's own, and those in it are its holes.
    const sizes = its.map((part) => ({ part, size: size(bounds(rings(part).flat())) }));
    const outer = sizes.sort((a, b) => a.size - b.size)[0]?.part;
    if (!outer) return [];
    const box = bounds(rings(outer).flat());
    const holes = all.filter((part) => part !== outer && inside(bounds(rings(part).flat()), box));
    return [{ path: [outer, ...holes].join(""), at }];
  }
}

/** A path around a label. */
const frame = ([left, top, right, bottom]: Box): string =>
  `M${left} ${top}L${right} ${top}L${right} ${bottom}L${left} ${bottom}z`;

const size = ([left, top, right, bottom]: Box): number => (right - left) * (bottom - top);

/** Finished paths, as whole lines are outlined again and again. */
const outlines = new Map<string, Path2D>();
const MOST_OUTLINES = 5000;

function pathOf(path: string): Path2D {
  let found = outlines.get(path);
  if (!found) {
    if (outlines.size >= MOST_OUTLINES) outlines.clear();
    found = new Path2D(path);
    outlines.set(path, found);
  }
  return found;
}

/** Outlines what the pointer is on, on a canvas whose corner is at a place on the map. */
export function outline(
  canvas: CanvasRenderingContext2D,
  shapes: readonly Outlined[],
  { left, top, scale }: { left: number; top: number; scale: number },
  pixel: number, // the canvas's pixels to one of the page's
): void {
  const near = pixel / scale; // map pixels to one of the page's
  // All of the edges go under all of the lines, so that lines that meet look like one.
  const strokes = [
    ({ line }: Outlined) => [EDGE.dark, (line?.width ?? 0) + EDGE.wide * near] as const,
    ({ line }: Outlined) => [EDGE.light, (line?.width ?? 0) + EDGE.narrow * near] as const,
    ({ line }: Outlined) => line && ([line.color, Math.max(line.width, 2 * near)] as const),
  ];
  const { width, height } = canvas.canvas;
  const seen: Box = [left, top, left + width / scale, top + height / scale];
  const shows = ({ path, at: [x, y], line, box }: Outlined): boolean => {
    if (!path || !box) return path !== "";
    const past = (line?.width ?? 0) + EDGE.wide * near;
    return touches(
      [box[0] + x - past, box[1] + y - past, box[2] + x + past, box[3] + y + past],
      seen,
    );
  };
  const paths = shapes.filter(shows).map((shape) => ({ shape, path: pathOf(shape.path) }));
  if (!paths.length) return;
  canvas.save();
  canvas.lineJoin = "round";
  canvas.lineCap = "round";
  const draw = (some: typeof paths) => {
    for (const strokeOf of strokes) {
      for (const { shape, path } of some) {
        const stroke = strokeOf(shape);
        if (!stroke) continue;
        const [x, y] = [shape.at[0] - left, shape.at[1] - top];
        canvas.setTransform(scale, 0, 0, scale, x * scale, y * scale);
        [canvas.strokeStyle, canvas.lineWidth] = stroke;
        canvas.stroke(path);
      }
    }
  };
  draw(paths.filter(({ shape }) => !shape.line && !shape.over));
  canvas.setTransform(scale, 0, 0, scale, -left * scale, -top * scale);
  // What's under two of the same sign would count as outside of both.
  const signs = new Set(
    shapes.flatMap(({ over }) => (over && touches(over.box, seen) ? [over.path] : [])),
  );
  if (signs.size) canvas.clip(new Path2D([frame(seen), ...signs].join("")), "evenodd");
  draw(paths.filter(({ shape }) => shape.over));
  draw(paths.filter(({ shape }) => shape.line));
  canvas.restore();
}

function clip(canvas: Canvas, [left, top, right, bottom]: Box): void {
  canvas.beginPath();
  canvas.rect(left, top, right - left, bottom - top);
  canvas.clip();
}
