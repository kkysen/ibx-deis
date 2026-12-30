/**
 * Pans and zooms the map.
 *
 * Drawing its 30,000 shapes takes up to about 0.1 s, too long for every frame.
 * So a gesture only moves the finished drawing, and the map is drawn again at its new size once it stops,
 * or when it has gone past what was drawn. The drawing is bigger than the window, to leave some room for that.
 */

import { type Box, touches } from "../map/boxes.ts";
import type { Point } from "../map/mapdata.ts";
import type { View } from "./view.ts";

const OVERSCAN = 0.3; // of the window, on each side
const SETTLE = 140; // ms
const MOST = 6; // screen pixels per map pixel
const TAP = 8; // px
const LEGIBLE = 3; // px: smaller letters than this aren't drawn

/** Where the window's corner is on the map, and screen pixels per map pixel. */
interface Camera {
  left: number;
  top: number;
  scale: number;
}

export interface Events {
  moved: () => void; // on every frame of a gesture
  settled: () => void;
  tap: (at: Point, touch: boolean) => void;
  hover: (at: Point | undefined) => void;
  enter: () => void;
}

interface Culled {
  element: SVGElement;
  box: Box; // on the map
  size: number; // of its letters, on the map, or infinite if it has none
  shows: boolean;
}

export class Viewer {
  #camera: Camera = { left: 0, top: 0, scale: 1 };
  #drawn: Camera = { left: 0, top: 0, scale: 1 };
  #size: Point = [1, 1];
  #cover = { left: 0, bottom: 0 }; // how much of the window the panel covers
  #settle = 0;
  #frame = 0;
  #animation = 0;
  #pointers = new Map<number, Point>();
  /**
   * The lettering, and whatever else has a `transform` of its own.
   * Zoomed in, Chromium gives each turned element a layer of its own, even far outside the window,
   * and takes up to a second for a frame. So those outside are hidden.
   * Lettering too small to read is too, since laying it out is most of the time that the page takes to open.
   */
  readonly #culled: Culled[];
  #pressed: { at: Point; moved: boolean } | undefined;

  constructor(
    private readonly box: HTMLElement,
    private readonly svg: SVGSVGElement,
    private readonly page: Point,
    private readonly events: Events,
  ) {
    svg.style.transformOrigin = "0 0";
    svg.setAttribute("preserveAspectRatio", "none");
    this.#culled = [
      ...svg.querySelectorAll<SVGElement>("text[data-box], g[data-box], [data-spot]"),
    ].map((element) => {
      const [left = 0, top = 0, right = 0, bottom = 0] = (
        element.dataset.box ??
        element.dataset.spot ??
        ""
      )
        .split(" ")
        .map(Number);
      const size = element.closest("[font-size]")?.getAttribute("font-size") ?? Infinity;
      element.style.display = "none";
      return { element, box: [left, top, right, bottom], size: Number(size), shows: false };
    });
    this.#measure();
    this.#draw(false);
    this.#listen();
  }

  /** The part of the window that the panel doesn't cover, in screen pixels. */
  get #clear(): Box {
    return [this.#cover.left, 0, this.#size[0], this.#size[1] - this.#cover.bottom];
  }

  get middle(): Point {
    const [left, top, right, bottom] = this.#clear;
    return [(left + right) / 2, (top + bottom) / 2];
  }

  get clearSize(): Point {
    const [left, top, right, bottom] = this.#clear;
    return [right - left, bottom - top];
  }

  /** The part of the map to save. A sheet over the bottom is only there for now, so it doesn't count. */
  get area(): Box {
    return [...this.#toMap([this.#cover.left, 0]), ...this.#toMap(this.#size)];
  }

  get scale(): number {
    return this.#camera.scale;
  }

  get view(): View {
    return { at: this.#toMap(this.middle), span: Math.min(...this.clearSize) / this.scale };
  }

  get whole(): View {
    const [wide, tall] = this.clearSize;
    const scale = Math.min(wide / this.page[0], tall / this.page[1]);
    return { at: [this.page[0] / 2, this.page[1] / 2], span: Math.min(wide, tall) / scale };
  }

  cover(left: number, bottom: number): void {
    this.#cover = { left, bottom };
    this.events.settled();
  }

  show(view: View, smooth = true): void {
    cancelAnimationFrame(this.#animation);
    const to = this.#cameraFor(view);
    if (!smooth || matchMedia("(prefers-reduced-motion: reduce)").matches) {
      this.#camera = to;
      this.#draw();
      return;
    }
    const from = this.#camera;
    const middle = this.middle;
    const start = this.#toMap(middle);
    const began = performance.now();
    const step = (now: number) => {
      const part = Math.min(1, (now - began) / 350);
      const eased = 1 - (1 - part) ** 3;
      const scale = from.scale * (to.scale / from.scale) ** eased;
      // Moves evenly on the screen while the scale changes.
      const same = Math.abs(to.scale / from.scale - 1) < 1e-3;
      const gone = same ? eased : (1 / from.scale - 1 / scale) / (1 / from.scale - 1 / to.scale);
      const x = start[0] + (view.at[0] - start[0]) * gone;
      const y = start[1] + (view.at[1] - start[1]) * gone;
      this.#move({ left: x - middle[0] / scale, top: y - middle[1] / scale, scale });
      if (part < 1) this.#animation = requestAnimationFrame(step);
    };
    this.#animation = requestAnimationFrame(step);
  }

  zoom(by: number, smooth = true): void {
    const { at, span } = this.view;
    this.show({ at, span: span / by }, smooth);
  }

  #cameraFor({ at, span }: View): Camera {
    const scale = this.#limit(Math.min(...this.clearSize) / span);
    const [x, y] = this.middle;
    return { left: at[0] - x / scale, top: at[1] - y / scale, scale };
  }

  #limit(scale: number): number {
    const least = Math.min(...this.clearSize) / this.whole.span / 1.5;
    return Math.min(MOST, Math.max(least, scale));
  }

  #toMap([x, y]: Point): Point {
    const { left, top, scale } = this.#camera;
    return [left + x / scale, top + y / scale];
  }

  #measure(): void {
    const { width, height } = this.box.getBoundingClientRect();
    this.#size = [Math.max(1, width), Math.max(1, height)];
  }

  /** Zooms about a point of the screen, which stays where it is. */
  #zoomAt(at: Point, by: number, pan: Point = [0, 0]): void {
    const [x, y] = this.#toMap(at);
    const scale = this.#limit(this.#camera.scale * by);
    this.#move({ left: x - (at[0] + pan[0]) / scale, top: y - (at[1] + pan[1]) / scale, scale });
  }

  #move(camera: Camera): void {
    // The middle of the window stays on the map.
    const [x, y] = this.middle;
    const keep = (corner: number, middle: number, side: number) =>
      Math.min(side, Math.max(0, corner + middle / camera.scale)) - middle / camera.scale;
    this.#camera = {
      left: keep(camera.left, x, this.page[0]),
      top: keep(camera.top, y, this.page[1]),
      scale: camera.scale,
    };
    clearTimeout(this.#settle);
    this.#settle = window.setTimeout(() => this.#draw(), SETTLE);
    if (!this.#frame) this.#frame = requestAnimationFrame(() => this.#follow());
  }

  /** Moves the finished drawing to match the camera. */
  #follow(): void {
    this.#frame = 0;
    const [wide, tall] = this.#size;
    const by = this.#camera.scale / this.#drawn.scale;
    const left = (this.#drawn.left - this.#camera.left) * this.#camera.scale;
    const top = (this.#drawn.top - this.#camera.top) * this.#camera.scale;
    const right = left + wide * (1 + 2 * OVERSCAN) * by;
    const bottom = top + tall * (1 + 2 * OVERSCAN) * by;
    const short = left > 0 || top > 0 || right < wide || bottom < tall;
    if (short || by > 4) {
      this.#draw(false);
    } else {
      this.svg.style.willChange = "transform";
      this.svg.style.transform = `translate(${left}px, ${top}px) scale(${by})`;
    }
    this.events.moved();
  }

  #draw(settled = true): void {
    const [wide, tall] = this.#size;
    const { left, top, scale } = this.#camera;
    this.#drawn = {
      left: left - (wide * OVERSCAN) / scale,
      top: top - (tall * OVERSCAN) / scale,
      scale,
    };
    const [w, h] = [wide * (1 + 2 * OVERSCAN), tall * (1 + 2 * OVERSCAN)];
    this.svg.setAttribute("width", String(w));
    this.svg.setAttribute("height", String(h));
    const { left: x, top: y } = this.#drawn;
    this.svg.setAttribute("viewBox", `${x} ${y} ${w / scale} ${h / scale}`);
    this.svg.style.transform = `translate(${-wide * OVERSCAN}px, ${-tall * OVERSCAN}px)`;
    this.#cull([x, y, x + w / scale, y + h / scale]);
    if (!settled) return;
    clearTimeout(this.#settle);
    this.svg.style.willChange = "";
    this.events.moved();
    this.events.settled();
  }

  #cull(area: Box): void {
    const least = LEGIBLE / this.#drawn.scale;
    for (const culled of this.#culled) {
      const shows = culled.size > least && touches(culled.box, area);
      if (shows === culled.shows) continue;
      culled.shows = shows;
      culled.element.style.display = shows ? "" : "none";
    }
  }

  #at(event: MouseEvent): Point {
    const { left, top } = this.box.getBoundingClientRect();
    return [event.clientX - left, event.clientY - top];
  }

  #listen(): void {
    const { box } = this;
    box.addEventListener(
      "wheel",
      (event) => {
        event.preventDefault();
        cancelAnimationFrame(this.#animation);
        const lines = event.deltaMode === WheelEvent.DOM_DELTA_LINE ? 30 : 1;
        // A trackpad's pinch comes as a wheel with Ctrl held, in much smaller steps.
        const speed = event.ctrlKey ? 0.01 : 0.002;
        const by = Math.max(-0.7, Math.min(0.7, -event.deltaY * lines * speed));
        this.#zoomAt(this.#at(event), Math.exp(by));
      },
      { passive: false },
    );
    box.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      cancelAnimationFrame(this.#animation);
      box.setPointerCapture(event.pointerId);
      const at = this.#at(event);
      this.#pointers.set(event.pointerId, at);
      this.#pressed = { at, moved: this.#pointers.size > 1 };
    });
    box.addEventListener("pointermove", (event) => {
      const at = this.#at(event);
      const before = this.#pointers.get(event.pointerId);
      if (!before) {
        if (event.pointerType === "mouse") this.events.hover(at);
        return;
      }
      const pressed = this.#pressed;
      if (pressed && !pressed.moved) {
        if (Math.hypot(at[0] - pressed.at[0], at[1] - pressed.at[1]) < TAP) return;
        pressed.moved = true;
        this.events.hover(undefined);
      }
      const other = [...this.#pointers].find(([id]) => id !== event.pointerId)?.[1];
      this.#pointers.set(event.pointerId, at);
      if (!other) {
        this.#zoomAt(before, 1, [at[0] - before[0], at[1] - before[1]]);
        return;
      }
      const apart = (point: Point) => Math.hypot(point[0] - other[0], point[1] - other[1]);
      const halfway = (point: Point): Point => [
        (point[0] + other[0]) / 2,
        (point[1] + other[1]) / 2,
      ];
      const [from, to] = [halfway(before), halfway(at)];
      const by = apart(at) / Math.max(1, apart(before));
      this.#zoomAt(from, by, [to[0] - from[0], to[1] - from[1]]);
    });
    const lift = (event: PointerEvent) => {
      if (!this.#pointers.delete(event.pointerId) || this.#pointers.size) return;
      const pressed = this.#pressed;
      this.#pressed = undefined;
      if (event.type === "pointerup" && pressed && !pressed.moved) {
        this.events.tap(this.#at(event), event.pointerType !== "mouse");
      }
    };
    box.addEventListener("pointerup", lift);
    box.addEventListener("pointercancel", lift);
    box.addEventListener("pointerleave", (event) => {
      // A finger leaves as soon as it lifts, just after the tap that asked for the tooltip.
      if (event.pointerType === "mouse") this.events.hover(undefined);
    });
    box.addEventListener("dblclick", (event) => {
      const [x, y] = this.#toMap(this.#at(event));
      const [mx, my] = this.#toMap(this.middle);
      const { span } = this.view;
      this.show({ at: [(x + mx) / 2, (y + my) / 2], span: span / 2 });
    });
    box.addEventListener("keydown", (event) => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const step = event.shiftKey ? 300 : 80;
      const actions: Record<string, () => void> = {
        ArrowLeft: () => this.#zoomAt([0, 0], 1, [step, 0]),
        ArrowRight: () => this.#zoomAt([0, 0], 1, [-step, 0]),
        ArrowUp: () => this.#zoomAt([0, 0], 1, [0, step]),
        ArrowDown: () => this.#zoomAt([0, 0], 1, [0, -step]),
        "+": () => this.zoom(1.5, false),
        "=": () => this.zoom(1.5, false),
        "-": () => this.zoom(1 / 1.5, false),
        "0": () => this.show(this.whole),
        Enter: () => this.events.enter(),
      };
      const action = actions[event.key];
      if (!action) return;
      event.preventDefault();
      action();
    });
    new ResizeObserver(() => {
      const { view } = this;
      this.#measure();
      this.#camera = this.#cameraFor(view);
      this.#draw();
    }).observe(box);
  }
}
