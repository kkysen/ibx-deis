/**
 * What the map shows when it's zoomed out too far to read: the streets around it,
 * the route as one thick line, and the stations, which can be tapped.
 */

import { type Box, overlap } from "../map/boxes.ts";
import type { Header } from "../map/ink.ts";
import { IBX_PINK } from "../map/layers.ts";
import type { Point, Station } from "../map/mapdata.ts";
import { FONT } from "../map/text.ts";
import type { Shown } from "./painter.ts";
import type { Camera } from "./tiles.ts";
import { alongLine } from "./view.ts";

/** Page pixels per map pixel, below which the map's own tracks are too thin to see. */
const FAR = 0.05;
/** And below which its own station names are too small to read. */
const NAMES_FAR = 0.08;
/** Canvas pixels per map pixel between which the streets fade out, as they'd be a blur. */
const FADE = [0.08, 0.2] as const;
/** What `ibx_deis/context.py` draws. */
const CONTEXT = { margin: 5000, paper: "#e9eef3" };
const ROUTE = { width: 5, edge: 2 }; // page pixels
const DOT = { radius: 5, edge: 2.5 };
const NAME = { size: 12, gap: 5, edge: 3.5 };
const REACH = 22; // page pixels: how far from a station a finger can be

export class Overview {
  readonly #route: Path2D;
  readonly #page: Point;
  readonly #stations: readonly Station[];
  #context: ImageBitmap | undefined;
  #shown: Shown = { hidden: new Set() };
  #simple = true;

  constructor({ width, height, route, stations }: Header) {
    this.#page = [width, height];
    this.#route = new Path2D(route);
    this.#stations = alongLine(stations);
  }

  set context(image: ImageBitmap) {
    this.#context = image;
  }

  /** `simple` is whether to draw the route and its stations at all. */
  show(shown: Shown, simple: boolean): void {
    this.#shown = shown;
    this.#simple = simple;
  }

  /** Whether the stations show at some page pixels per map pixel. */
  #shows(scale: number): boolean {
    const { hidden, within } = this.#shown;
    return this.#simple && scale < NAMES_FAR && !within && !hidden.has("ibx-tracks");
  }

  /** The streets, wherever what's drawn is lighter than they are. */
  streets(canvas: CanvasRenderingContext2D, { left, top, scale }: Camera): void {
    const image = this.#context;
    const [full, gone] = FADE;
    const opacity = Math.min(1, (gone - scale) / (gone - full));
    if (!image || opacity <= 0 || this.#shown.within) return;
    const { margin, paper } = CONTEXT;
    const { width, height } = canvas.canvas;
    const x = Math.round((-margin - left) * scale); // or its edge would show
    const y = Math.round((-margin - top) * scale);
    const wide = Math.round((this.#page[0] + 2 * margin) * scale);
    const tall = Math.round((this.#page[1] + 2 * margin) * scale);
    canvas.save();
    canvas.globalAlpha = opacity;
    canvas.globalCompositeOperation = "darken";
    canvas.imageSmoothingQuality = "high";
    canvas.drawImage(image, x, y, wide, tall);
    canvas.beginPath();
    canvas.rect(0, 0, width, height);
    canvas.rect(x, y, wide, tall);
    canvas.fillStyle = paper;
    canvas.fill("evenodd");
    canvas.restore();
  }

  /** The route and its stations, where `pixel` is the canvas's pixels to one of the page's. */
  line(canvas: CanvasRenderingContext2D, { left, top, scale }: Camera, pixel: number): void {
    if (!this.#shows(scale / pixel)) return;
    canvas.save();
    canvas.lineJoin = "round";
    canvas.lineCap = "round";
    canvas.setTransform(scale, 0, 0, scale, -left * scale, -top * scale);
    const strokes = [
      ["#fff", ROUTE.width + 2 * ROUTE.edge],
      [IBX_PINK, ROUTE.width],
    ] as const;
    for (const [color, width] of scale / pixel < FAR ? strokes : []) {
      canvas.strokeStyle = color;
      canvas.lineWidth = (width * pixel) / scale;
      canvas.stroke(this.#route);
    }
    canvas.setTransform(pixel, 0, 0, pixel, 0, 0);
    const at = this.#places({ left, top, scale: scale / pixel });
    for (const [x, y] of at) {
      canvas.beginPath();
      canvas.arc(x, y, DOT.radius, 0, 2 * Math.PI);
      canvas.fillStyle = "#fff";
      canvas.fill();
      canvas.strokeStyle = IBX_PINK;
      canvas.lineWidth = DOT.edge;
      canvas.stroke();
    }
    this.#names(canvas, at, [canvas.canvas.width / pixel, canvas.canvas.height / pixel]);
    canvas.restore();
  }

  /** The station nearest to a point of the window, if one is near enough to mean. */
  stationAt([x, y]: Point, camera: Camera): Station | undefined {
    if (!this.#shows(camera.scale)) return undefined;
    let nearest: Station | undefined;
    let least = REACH;
    for (const [i, at] of this.#places(camera).entries()) {
      const far = Math.hypot(at[0] - x, at[1] - y);
      if (far > least) continue;
      [nearest, least] = [this.#stations[i], far];
    }
    return nearest;
  }

  #places({ left, top, scale }: Camera): Point[] {
    return this.#stations.map(({ at: [x, y] }) => [(x - left) * scale, (y - top) * scale]);
  }

  /** As many names as fit beside their stations without covering another, or a station. */
  #names(canvas: CanvasRenderingContext2D, at: readonly Point[], [wide, tall]: Point): void {
    canvas.font = `bold ${NAME.size}px ${FONT}`;
    canvas.textBaseline = "middle";
    canvas.textAlign = "left";
    canvas.lineWidth = NAME.edge;
    canvas.strokeStyle = "#fff";
    canvas.fillStyle = "#19243a";
    const taken = at.map(([x, y]): Box => {
      const reach = DOT.radius + DOT.edge;
      return [x - reach, y - reach, x + reach, y + reach];
    });
    const window: Box = [0, 0, wide, tall];
    // The ends of the line come first, as they say the most about where it goes.
    const ends = [0, at.length - 1];
    const order = [...new Set([...ends, ...at.keys()])];
    for (const i of order) {
      const place = at[i];
      const name = this.#stations[i]?.name;
      if (!place || !name) continue;
      const [x, y] = place;
      const width = canvas.measureText(name).width;
      const half = NAME.size * 0.65;
      const out = DOT.radius + NAME.gap;
      const spots: Box[] = [
        [x + out, y - half, x + out + width, y + half],
        [x - out - width, y - half, x - out, y + half],
        [x - width / 2, y + out, x + width / 2, y + out + 2 * half],
        [x - width / 2, y - out - 2 * half, x + width / 2, y - out],
      ];
      const free = spots.find(
        (spot) =>
          spot[0] >= window[0] &&
          spot[1] >= window[1] &&
          spot[2] <= window[2] &&
          spot[3] <= window[3] &&
          !taken.some((other) => overlap(other, spot) > 0),
      );
      if (!free) continue;
      taken.push(free);
      const middle = (free[1] + free[3]) / 2;
      canvas.strokeText(name, free[0], middle);
      canvas.fillText(name, free[0], middle);
    }
  }
}
