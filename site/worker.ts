/** Paints tiles of the map, away from the page's own thread, so that the page never waits for it. */

import { type Box, touches } from "../map/boxes.ts";
import type { Header, Ink } from "../map/ink.ts";
import type { LayerId } from "../map/layers.ts";
import type { Point } from "../map/mapdata.ts";
import { type Found, Painter, type Shown } from "./painter.ts";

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
  points: Point[]; // in the order to try
}
export type Request = Start | TileJob | HoverJob;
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
      cell = fetch(new URL(`cells/${i}.json`, this.start.base)).then((found) => {
        if (!found.ok) throw new Error(`cells/${i}.json: ${found.status}`);
        return found.json();
      });
      cell.catch(() => this.#cells.delete(i)); // so that it's asked for again
      this.#cells.set(i, cell);
    }
    return cell;
  }

  async tile({ area, scale, size, hidden, within }: TileJob): Promise<ImageBitmap> {
    const [inks] = await Promise.all([this.#inks(area), this.#fonts]);
    const canvas = new OffscreenCanvas(...size);
    const context = canvas.getContext("2d", { alpha: false });
    if (!context) throw new Error("no canvas");
    this.#painter.paint(context, inks, area, scale, { hidden: new Set(hidden), within });
    return canvas.transferToImageBitmap();
  }

  async hover({ points, hidden, within }: HoverJob): Promise<Found | undefined> {
    const context = new OffscreenCanvas(1, 1).getContext("2d");
    const [xs, ys] = [points.map(([x]) => x), points.map(([, y]) => y)];
    const area: Box = [
      Math.min(...xs) - 1,
      Math.min(...ys) - 1,
      Math.max(...xs) + 1,
      Math.max(...ys) + 1,
    ];
    const inks = await this.#inks(area, true);
    if (!context) return undefined;
    const shown = { hidden: new Set(hidden), within };
    for (const point of points) {
      const found = this.#painter.at(context, inks, point, shown);
      if (found) return found;
    }
    return undefined;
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
  else void answer(data);
};
