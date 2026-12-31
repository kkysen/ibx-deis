/**
 * The map as painted tiles, put together on one canvas for every frame.
 *
 * Workers paint the tiles. A frame only copies those that are finished, stretched to fit if they are for another scale,
 * so moving the map takes the same short time however much is on it.
 */

import { type Box, touches } from "../map/boxes.ts";
import type { Header } from "../map/ink.ts";
import type { Point } from "../map/mapdata.ts";
import { FILES } from "./files.ts";
import type { Found, Shown } from "./painter.ts";
import type { HoverJob, NearJob, Reply, Start, TileJob } from "./worker.ts";

const TILE = 512; // screen pixels
const WORKERS = 4;
const AT_ONCE = 2; // tiles for a worker to have, so that it never waits for the next one
const KEPT = 40e6; // screen pixels of finished tiles, 4 bytes each

/** Screen pixels per map pixel of the picture of the whole map, which is always kept. */
export const WHOLE = 1 / 16;

/** What the window shows, in the screen's own pixels. */
export interface Camera {
  left: number; // where the window's corner is on the map
  top: number;
  scale: number;
}

interface Tile {
  image: CanvasImageSource;
  area: Box; // on the map
  pixels: number;
  used: number; // the last frame that drew it
  close: () => void;
}
type Levels = Map<string, { scale: number; tiles: Map<string, Tile> }>;

interface Wanted {
  key: string;
  scale: number;
  area: Box;
  size: Point;
}

const levelKey = (scale: number) => scale.toPrecision(12);

/** The tiles of a page that an area touches, nearest to its middle first. */
export function tilesIn(area: Box, scale: number, page: Point): Wanted[] {
  const side = TILE / scale;
  const last = (length: number) => Math.ceil(length / side) - 1;
  const [x0, y0] = [
    Math.max(0, Math.floor(area[0] / side)),
    Math.max(0, Math.floor(area[1] / side)),
  ];
  const x1 = Math.min(last(page[0]), Math.ceil(area[2] / side) - 1);
  const y1 = Math.min(last(page[1]), Math.ceil(area[3] / side) - 1);
  const [mx, my] = [(area[0] + area[2]) / 2 / side - 0.5, (area[1] + area[3]) / 2 / side - 0.5];
  const found: { tile: Wanted; far: number }[] = [];
  for (let x = x0; x <= x1; x++) {
    for (let y = y0; y <= y1; y++) {
      const [left, top] = [x * side, y * side];
      const right = Math.min(page[0], left + side);
      const bottom = Math.min(page[1], top + side);
      found.push({
        tile: {
          key: `${x} ${y}`,
          scale,
          area: [left, top, right, bottom],
          size: [
            Math.ceil((right - left) * scale - 1e-6),
            Math.ceil((bottom - top) * scale - 1e-6),
          ],
        },
        far: Math.hypot(x - mx, y - my),
      });
    }
  }
  return found.sort((a, b) => a.far - b.far).map(({ tile }) => tile);
}

interface Events {
  finished: () => void; // there's something new to draw
  failed: () => void;
}

export class Tiles {
  readonly #workers: { worker: Worker; busy: number }[];
  /** Says what the pointer is on, and never paints, as the pointer would have to wait for that. */
  readonly #pointer: Worker;
  #shown: Shown = { hidden: new Set() };
  #levels: Levels = new Map();
  /** The finished tiles from before the layers changed, to show until there are new ones. */
  #before: Levels | undefined;
  #version = 0;
  #queue: Wanted[] = [];
  readonly #painting = new Map<number, { wanted: Wanted; version: number }>();
  readonly #asking = new Map<number, (found: Found | undefined) => void>();
  readonly #failed = new Set<string>();
  #job = 0;
  #frame = 0;
  #size: Point = [1, 1]; // of the window
  readonly #page: Point;

  constructor(
    header: Header,
    fonts: Start["fonts"],
    private readonly events: Events,
  ) {
    this.#page = [header.width, header.height];
    const count = Math.max(1, Math.min(WORKERS, (navigator.hardwareConcurrency || 2) - 1));
    const begin = (its: Start["fonts"], by?: number): Worker => {
      const worker = new Worker(new URL("worker.js", FILES), { type: "module" });
      worker.onmessage = ({ data }: MessageEvent<Reply>) => this.#receive(data, by);
      const start: Start = { kind: "start", header, base: FILES, fonts: its };
      worker.postMessage(start);
      return worker;
    };
    this.#workers = Array.from({ length: count }, (_, by) => ({
      worker: begin(fonts, by),
      busy: 0,
    }));
    this.#pointer = begin([]);
  }

  /** Whether everything in the window is as sharp as it gets. */
  get sharp(): boolean {
    return this.#queue.length === 0 && this.#painting.size === 0;
  }

  show(shown: Shown): void {
    // Tiles that were still coming in are no better than those that they were for.
    const covered = this.#levels.size > 0;
    if (covered) {
      this.#drop(this.#before);
      this.#before = this.#levels;
    }
    this.#levels = new Map();
    this.#shown = shown;
    this.#version++;
    this.#queue = [];
    this.#failed.clear();
  }

  /** Takes a finished picture of the whole map with the layers that show now. */
  whole(image: ImageBitmap): void {
    const [wide, tall] = this.#page;
    const pixels = image.width * image.height;
    this.#add(WHOLE, "whole", {
      image,
      area: [0, 0, wide, tall],
      pixels,
      used: 0,
      close: () => image.close(),
    });
    this.events.finished();
  }

  #add(scale: number, key: string, tile: Tile): void {
    const at = levelKey(scale);
    let level = this.#levels.get(at);
    if (!level) {
      level = { scale, tiles: new Map() };
      this.#levels.set(at, level);
    }
    level.tiles.set(key, tile);
  }

  #has({ scale, key }: Wanted): boolean {
    const tiles = this.#levels.get(levelKey(scale))?.tiles;
    return tiles !== undefined && (tiles.has(key) || tiles.has("whole"));
  }

  /** Asks for the tiles of these areas, the most wanted first, in place of any asked for before. */
  want(areas: readonly { area: Box; scale: number }[]): void {
    const painting = new Set(
      [...this.#painting.values()]
        .filter(({ version }) => version === this.#version)
        .map(({ wanted }) => `${wanted.scale} ${wanted.key}`),
    );
    this.#queue = [];
    for (const { area, scale } of areas) {
      for (const tile of tilesIn(area, Math.max(WHOLE, scale), this.#page)) {
        const name = `${tile.scale} ${tile.key}`;
        if (this.#has(tile) || painting.has(name) || this.#failed.has(name)) continue;
        painting.add(name);
        this.#queue.push(tile);
      }
    }
    this.#send();
  }

  #send(): void {
    for (let busy = 0; busy < AT_ONCE; busy++) {
      for (const each of this.#workers) {
        if (each.busy > busy) continue;
        const wanted = this.#queue.shift();
        if (!wanted) return;
        const id = this.#job++;
        const { area, scale, size } = wanted;
        const { hidden, within } = this.#shown;
        const job: TileJob = { kind: "tile", id, area, scale, size, hidden: [...hidden], within };
        each.busy++;
        each.worker.postMessage(job);
        this.#painting.set(id, { wanted, version: this.#version });
      }
    }
  }

  #receive(reply: Reply, by?: number): void {
    if (reply.kind === "hover") {
      this.#asking.get(reply.id)?.(reply.found);
      this.#asking.delete(reply.id);
      return;
    }
    const job = this.#painting.get(reply.id);
    if (reply.kind === "failed") {
      console.error(reply.error);
      this.events.failed();
      this.#asking.get(reply.id)?.(undefined);
      this.#asking.delete(reply.id);
      if (job) this.#failed.add(`${job.wanted.scale} ${job.wanted.key}`);
    }
    if (!job) return;
    this.#painting.delete(reply.id);
    const worker = by === undefined ? undefined : this.#workers[by];
    if (worker) worker.busy--;
    if (reply.kind === "tile") {
      const { image } = reply;
      if (job.version === this.#version) {
        const { scale, key, area } = job.wanted;
        const pixels = image.width * image.height;
        this.#add(scale, key, {
          image,
          area,
          pixels,
          used: this.#frame,
          close: () => image.close(),
        });
      } else {
        image.close();
      }
    }
    this.#send();
    this.events.finished();
  }

  /** What's within `reach` map pixels of a point on the map, if it has any hover text. */
  hover(at: Point, reach: number): Promise<Found | undefined> {
    const id = this.#job++;
    const { hidden, within } = this.#shown;
    const job: HoverJob = { kind: "hover", id, at, reach, hidden: [...hidden], within };
    this.#pointer.postMessage(job);
    return new Promise((resolve) => this.#asking.set(id, resolve));
  }

  /** Gets ready for the pointer to be in an area. */
  near(area: Box): void {
    const job: NearJob = { kind: "near", area };
    this.#pointer.postMessage(job);
  }

  /** Draws one frame, and returns whether it's as sharp as the screen. */
  draw(canvas: CanvasRenderingContext2D, camera: Camera): boolean {
    this.#frame++;
    this.#size = [canvas.canvas.width, canvas.canvas.height];
    const [wide, tall] = this.#size;
    const { left, top, scale } = camera;
    const seen: Box = [left, top, left + wide / scale, top + tall / scale];
    canvas.fillStyle = "#fff";
    canvas.fillRect(0, 0, wide, tall);
    canvas.imageSmoothingQuality = scale < WHOLE ? "high" : "low";
    const now = this.#nearest(this.#levels, seen, scale);
    if (now.covers) {
      this.#drop(this.#before);
      this.#before = undefined;
    } else if (this.#before) {
      for (const tile of this.#nearest(this.#before, seen, scale).tiles) copy(canvas, tile, camera);
    }
    for (const tile of now.tiles) {
      tile.used = this.#frame;
      copy(canvas, tile, camera);
    }
    this.#forget();
    return now.sharp;
  }

  /** The tiles that make the sharpest picture of an area, in the order to draw them. */
  #nearest(
    levels: Levels,
    seen: Box,
    scale: number,
  ): { tiles: Tile[]; covers: boolean; sharp: boolean } {
    const far = (each: number) => {
      const by = Math.log2(each / Math.max(WHOLE, scale));
      return by < 0 ? -2 * by : by; // too small a picture looks worse than one that's too big
    };
    const tiles: Tile[] = [];
    for (const level of [...levels.values()].sort((a, b) => far(a.scale) - far(b.scale))) {
      const needed = tilesIn(seen, level.scale, this.#page);
      const whole = level.tiles.get("whole");
      const here = whole ? [whole] : needed.flatMap(({ key }) => level.tiles.get(key) ?? []);
      tiles.unshift(...here);
      if (whole || here.length === needed.length) {
        return { tiles, covers: true, sharp: level.scale > scale * 0.999 };
      }
    }
    return { tiles, covers: false, sharp: false };
  }

  /** Lets go of the tiles that were drawn the longest ago, once there are too many. */
  #forget(): void {
    const all = [...this.#levels.values()]
      .filter(({ scale }) => scale !== WHOLE)
      .flatMap(({ tiles }) => [...tiles].map(([key, tile]) => ({ tiles, key, tile })));
    let pixels = all.reduce((sum, { tile }) => sum + tile.pixels, 0);
    const most = Math.max(KEPT, 6 * this.#size[0] * this.#size[1]);
    if (pixels <= most) return;
    for (const { tiles, key, tile } of all.sort((a, b) => a.tile.used - b.tile.used)) {
      if (pixels <= most || tile.used === this.#frame) break;
      pixels -= tile.pixels;
      tile.close();
      tiles.delete(key);
    }
    for (const [key, { tiles }] of this.#levels) if (!tiles.size) this.#levels.delete(key);
  }

  #drop(levels: Levels | undefined): void {
    for (const { tiles } of levels?.values() ?? []) for (const tile of tiles.values()) tile.close();
  }
}

/** Neighbors round their shared edge the same way, so there's no seam between them. */
function copy(canvas: CanvasRenderingContext2D, { image, area }: Tile, camera: Camera): void {
  const { left, top, scale } = camera;
  const [wide, tall] = [canvas.canvas.width, canvas.canvas.height];
  const seen: Box = [left, top, left + wide / scale, top + tall / scale];
  if (!touches(area, seen)) return;
  const x0 = Math.round((area[0] - left) * scale);
  const y0 = Math.round((area[1] - top) * scale);
  const x1 = Math.round((area[2] - left) * scale);
  const y1 = Math.round((area[3] - top) * scale);
  if (x1 > x0 && y1 > y0) canvas.drawImage(image, x0, y0, x1 - x0, y1 - y0);
}
