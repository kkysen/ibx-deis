/** Paints tiles of the map, away from the page's own thread, so that the page never waits for it. */

import { around, type Box, touches } from "../map/boxes.ts";
import type { Header, Ink } from "../map/ink.ts";
import type { LayerId } from "../map/layers.ts";
import type { Point } from "../map/mapdata.ts";
import { file } from "./files.ts";
import { type Found, IBX_REACH, Painter, type Shown } from "./painter.ts";

export interface Start {
  kind: "start";
  header: Header;
  base: string; // the page's address, which the files are next to
  fonts: { weight: string; file: string }[];
}
interface Job extends Pick<Shown, "within"> {
  hidden: LayerId[];
}
export interface TileJob extends Job {
  kind: "tile";
  id: number;
  area: Box;
  scale: number;
  size: Point; // in pixels
}
export interface HoverJob extends Job {
  kind: "hover";
  id: number;
  at: Point;
  reach: number; // map pixels: how close a thing has to be
}
/** Gets ready for pointing at things in an area. */
export interface NearJob {
  kind: "near";
  area: Box;
}
export type Request = Start | TileJob | HoverJob | NearJob;
export type Reply =
  | { kind: "tile"; id: number; image: ImageBitmap }
  | { kind: "hover"; id: number; found: Found | undefined }
  | { kind: "failed"; id: number; error: string };

/** What a worker's own scope has that the page's types leave out. */
interface Scope {
  postMessage: (message: Reply, moved?: Transferable[]) => void;
  onmessage: ((event: MessageEvent<Request>) => void) | null;
  fonts: FontFaceSet;
}
const scope = self as unknown as Scope;

class Map2D {
  readonly #painter: Painter;
  readonly #cells = new Map<number, Promise<Ink[]>>();
  readonly #fonts: Promise<unknown>;

  constructor(private readonly start: Start) {
    this.#painter = new Painter(start.header);
    this.#fonts = Promise.all(
      start.fonts.map(async ({ weight, file }) => {
        const url = new URL(file, start.base).href;
        const font = new FontFace("Open Sans", `url(${url})`, { weight });
        scope.fonts.add(await font.load());
      }),
    );
  }

  /** Everything that reaches an area, or everything in the cells that do, in order. */
  async #inks(area: Box, all = false): Promise<Ink[]> {
    const needed = this.start.header.cells.flatMap((box, i) => (touches(box, area) ? [i] : []));
    const cells = await Promise.all(needed.map((i) => this.#cell(i)));
    const inks = cells.flat().filter((ink) => all || touches(ink.box, area));
    return inks.sort((a, b) => a.order - b.order);
  }

  #cell(i: number): Promise<Ink[]> {
    let cell = this.#cells.get(i);
    if (!cell) {
      cell = file(`cells/${i}.json`, this.start.base).then((found) => found.json());
      cell.catch(() => this.#cells.delete(i)); // so that it's asked for again
      this.#cells.set(i, cell);
    }
    return cell;
  }

  async tile({ area, scale, size, hidden, within }: TileJob): Promise<ImageBitmap> {
    const [inks] = await Promise.all([this.#inks(area), this.#fonts]);
    const canvas = new OffscreenCanvas(...size);
    // This keeps it off the GPU, which takes longer to paint so many shapes,
    // and can't show the page's own frames until it's done.
    const context = canvas.getContext("2d", { alpha: false, willReadFrequently: true });
    if (!context) throw new Error("no canvas");
    this.#painter.paint(context, inks, area, scale, { hidden: new Set(hidden), within });
    return canvas.transferToImageBitmap();
  }

  /** Loads what's in an area, or leaves that for when it's needed if it fails. */
  async near({ area }: NearJob): Promise<void> {
    await this.#inks(area, true).catch(() => undefined);
  }

  async hover({ at, reach, hidden, within }: HoverJob): Promise<Found | undefined> {
    const context = new OffscreenCanvas(1, 1).getContext("2d");
    const inks = await this.#inks(around(at, IBX_REACH * reach + 1), true);
    if (!context) return undefined;
    return this.#painter.named(context, inks, at, reach, { hidden: new Set(hidden), within });
  }
}

let map: Map2D | undefined;

async function answer(request: TileJob | HoverJob): Promise<void> {
  const { id } = request;
  try {
    if (!map) throw new Error("not started");
    if (request.kind === "hover") {
      scope.postMessage({ kind: "hover", id, found: await map.hover(request) });
    } else {
      const image = await map.tile(request);
      scope.postMessage({ kind: "tile", id, image }, [image]);
    }
  } catch (error) {
    scope.postMessage({ kind: "failed", id, error: String(error) });
  }
}

scope.onmessage = ({ data }) => {
  if (data.kind === "start") map = new Map2D(data);
  else if (data.kind === "near") void map?.near(data);
  else void answer(data);
};
