/**
 * What the map shows when it's zoomed out too far to read: the streets around it,
 * the route as one thick line, and the stations, which can be tapped.
 */

import { type Box, overlap } from "../map/boxes.ts";
import type { Beyond, Header } from "../map/ink.ts";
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
/** Around the map's page, on every side: what `ibx_deis/geometry.py` calls the same. */
const MARGIN = 5000;
const LAND = "#e9eef3"; // as in `map/layers.ts`, for what's past the picture too
const ROUTE = { width: 5, edge: 2 }; // page pixels
const DOT = { radius: 5, edge: 2.5 };
const NAME = { size: 12, gap: 5, edge: 3.5 };
const REACH = 22; // page pixels: how far from a station a finger can be

export class Overview {
  readonly #route: Path2D;
  readonly #page: Point;
  readonly #stations: readonly Station[];
  readonly #header: Pick<Header, "styles" | "layers">;
  #context: ImageBitmap | undefined;
  #tracks: { path: Path2D; of: Beyond }[] = [];
  #shown: Shown = { hidden: new Set() };
  #simple = true;

  constructor({ width, height, route, stations, styles, layers }: Header) {
    this.#header = { styles, layers };
    this.#page = [width, height];
    this.#route = new Path2D(route);
    this.#stations = alongLine(stations);
  }

  set context(image: ImageBitmap) {
    this.#context = image;
  }

  /** The existing tracks that go on past the page. */
  set tracks(tracks: readonly Beyond[]) {
    this.#tracks = tracks.map((of) => ({ path: new Path2D(of.path), of }));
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

  /** The streets and tracks past the edges of the page, which has its own. */
  surroundings(canvas: CanvasRenderingContext2D, { left, top, scale }: Camera): void {
    if (this.#shown.within) return;
    // As the tiles round them, so that there's no seam.
    const x = Math.round(-left * scale);
    const y = Math.round(-top * scale);
    const [wide, tall] = [this.#page[0] * scale, this.#page[1] * scale];
    const past = MARGIN * scale;
    const { width, height } = canvas.canvas;
    const right = x + Math.round(wide);
    const bottom = y + Math.round(tall);
    // One plain rectangle at a time, as cutting a hole for the page takes longer than all the rest of a frame.
    const strips: Box[] = [
      [0, 0, width, Math.min(height, y)],
      [0, Math.max(0, bottom), width, height],
      [0, Math.max(0, y), Math.min(width, x), Math.min(height, bottom)],
      [Math.max(0, right), Math.max(0, y), width, Math.min(height, bottom)],
    ];
    for (const strip of strips) {
      if (strip[2] <= strip[0] || strip[3] <= strip[1]) continue;
      this.#past(canvas, strip, [x, y], [wide, tall], past, { left, top, scale });
    }
  }

  /** One rectangle of what's past the page. */
  #past(
    canvas: CanvasRenderingContext2D,
    strip: Box,
    [x, y]: Point,
    [wide, tall]: Point,
    past: number,
    { left, top, scale }: Camera,
  ): void {
    const { hidden } = this.#shown;
    canvas.save();
    canvas.beginPath();
    canvas.rect(strip[0], strip[1], strip[2] - strip[0], strip[3] - strip[1]);
    canvas.clip();
    if (this.#context && !hidden.has("other-streets")) {
      canvas.fillStyle = LAND;
      canvas.fillRect(0, 0, canvas.canvas.width, canvas.canvas.height);
      canvas.imageSmoothingQuality = "high";
      canvas.drawImage(this.#context, x - past, y - past, wide + 2 * past, tall + 2 * past);
    }
    // They end where the streets do.
    canvas.beginPath();
    canvas.rect(x - past, y - past, wide + 2 * past, tall + 2 * past);
    canvas.clip();
    canvas.setTransform(scale, 0, 0, scale, -left * scale, -top * scale);
    for (const { path, of } of this.#tracks) {
      if (this.#header.layers[of.layers]?.some((id) => hidden.has(id))) continue;
      const {
        stroke,
        width = 1,
        join,
        cap,
        dash,
        strokeOpacity = 1,
      } = this.#header.styles[of.style] ?? {};
      if (!stroke) continue;
      canvas.strokeStyle = stroke;
      canvas.globalAlpha = strokeOpacity;
      canvas.lineWidth = width;
      canvas.lineJoin = join ?? "miter";
      canvas.lineCap = cap ?? "butt";
      canvas.setLineDash(dash ?? []);
      canvas.stroke(path);
    }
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
