/** Paints parts of the map on a canvas, and says what's at a point of it. */

import { type Box, inside, touches } from "../map/boxes.ts";
import type { Header, Ink, Style, Words } from "../map/ink.ts";
import type { LayerId } from "../map/layers.ts";
import type { Point } from "../map/mapdata.ts";
import { FONT } from "../map/text.ts";

const LEGIBLE = 3; // canvas pixels: smaller letters than this aren't drawn
const DECK = { size: 26, line: 3.5, color: "#ff8c00" }; // the hatching, as `DECK_PATTERN` has it

type Canvas = OffscreenCanvasRenderingContext2D;

/** What to show. */
export interface Shown {
  hidden: ReadonlySet<LayerId>;
  within?: Box | undefined; // the only part to show, without the labels that its edge cuts
}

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

  /** The hover text of what's on top at a point. */
  at(canvas: Canvas, inks: readonly Ink[], [x, y]: Point, shown: Shown): string | undefined {
    const { within } = shown;
    const at: Box = [x, y, x, y];
    if (within && !inside(at, within)) return undefined;
    const shows = this.#layersShown(shown);
    canvas.setTransform(1, 0, 0, 1, 0, 0);
    const touched = (ink: Ink): boolean => {
      const path = this.#path(ink);
      const { fill, evenodd, stroke, width = 1 } = this.header.styles[ink.style] ?? {};
      const [dx, dy] = ink.at ?? [0, 0];
      if (stroke) {
        canvas.lineWidth = width;
        canvas.setLineDash([]);
        if (canvas.isPointInStroke(path, x - dx, y - dy)) return true;
      }
      const rule = evenodd ? "evenodd" : "nonzero";
      return Boolean(
        fill && ink.hover !== "stroke" && canvas.isPointInPath(path, x - dx, y - dy, rule),
      );
    };
    const hit = inks.findLast(
      (ink) => ink.hover !== "none" && shows[ink.layers] && inside(at, ink.box) && touched(ink),
    );
    return hit?.title;
  }
}

function clip(canvas: Canvas, [left, top, right, bottom]: Box): void {
  canvas.beginPath();
  canvas.rect(left, top, right - left, bottom - top);
  canvas.clip();
}
