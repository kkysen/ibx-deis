/**
 * Pans and zooms the map.
 *
 * Every frame puts together finished tiles, and once a gesture stops, tiles for just that scale are asked for.
 */

import type { Box } from "../map/boxes.ts";
import type { Point } from "../map/mapdata.ts";
import type { Overview } from "./overview.ts";
import { type Outlined, outline } from "./painter.ts";
import { type Camera, type Tiles, WHOLE } from "./tiles.ts";
import type { View } from "./view.ts";

const AHEAD = 0.5; // of the window: how far past its edges to have tiles ready
const SETTLE = 100; // ms
const MOST = 6; // screen pixels per map pixel
const TAP = 8; // px
const CAN_HOVER = matchMedia("(hover: hover)");

export interface Events {
  moved: () => void; // on every frame of a gesture
  settled: () => void;
  sharp: (ms: number) => void; // all drawn, and how long after it settled
  tap: (at: Point, touch: boolean) => void;
  hover: (at: Point | undefined) => void;
  enter: () => void;
  whole: () => void;
}

// How long after a tap its click can come, in milliseconds.
const CLICK_AFTER = 500;

/**
 * Drops the click that a browser sends just after a tap, if it isn't on the map.
 * What the tap opened can be under the finger by then, and would get the click.
 */
function keepClick(box: HTMLElement, tap: PointerEvent): void {
  const drop = (click: MouseEvent) => {
    if (click.timeStamp - tap.timeStamp > CLICK_AFTER) return;
    if (click.target instanceof Node && box.contains(click.target)) return;
    click.stopImmediatePropagation();
    click.preventDefault();
  };
  window.addEventListener("click", drop, { capture: true, once: true });
}

export class Viewer {
  #camera: Camera = { left: 0, top: 0, scale: 1 };
  #sharp = 0; // the scale that there are tiles just for
  #size: Point = [1, 1];
  #settle = 0;
  #waiting: number | undefined; // since when, if not all of it is sharp yet
  #frame = 0;
  #animation = 0;
  #going: View | undefined; // where it's moving to by itself
  #pointers = new Map<number, Point>();
  #pressed: { at: Point; moved: boolean } | undefined;

  #outlined: readonly Outlined[] = [];

  /** Where it's likely to go next, to have ready. */
  next: readonly View[] = [];

  readonly #canvas: CanvasRenderingContext2D;

  constructor(
    private readonly box: HTMLElement,
    canvas: HTMLCanvasElement,
    private readonly tiles: Tiles,
    private readonly overview: Overview,
    private readonly page: Point,
    private readonly events: Events,
  ) {
    const context = canvas.getContext("2d", { alpha: false });
    if (!context) throw new Error("no canvas");
    this.#canvas = context;
    this.#measure();
    this.#listen();
  }

  get middle(): Point {
    return [this.#size[0] / 2, this.#size[1] / 2];
  }

  get clearSize(): Point {
    return this.#size;
  }

  /** The visible map, including only the part above the phone's bottom sheet. */
  get area(): Box {
    return this.#around();
  }

  get scale(): number {
    return this.#camera.scale;
  }

  get camera(): Camera {
    return this.#camera;
  }

  get view(): View {
    return { at: this.#toMap(this.middle), span: Math.min(...this.clearSize) / this.scale };
  }

  get whole(): View {
    const [wide, tall] = this.clearSize;
    const scale = Math.min(wide / this.page[0], tall / this.page[1]);
    return { at: [this.page[0] / 2, this.page[1] / 2], span: Math.min(wide, tall) / scale };
  }

  /** Stops moving by itself. */
  #halt(): void {
    cancelAnimationFrame(this.#animation);
    this.#going = undefined;
  }

  show(view: View, smooth = true): void {
    this.#halt();
    const to = this.#cameraFor(view);
    if (!smooth || matchMedia("(prefers-reduced-motion: reduce)").matches) {
      this.#camera = to;
      this.#stop();
      return;
    }
    this.#going = view;
    // Where it's going is known already, so its tiles can be painted on the way.
    this.#sharp = to.scale * devicePixelRatio;
    this.#ask(to);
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
      else {
        this.#going = undefined;
        this.#stop();
      }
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
    const { canvas } = this.#canvas;
    const [wide, tall] = this.#size.map((side) => Math.round(side * devicePixelRatio));
    if (canvas.width === wide && canvas.height === tall) return;
    [canvas.width, canvas.height] = [wide ?? 1, tall ?? 1];
  }

  /** Zooms about a point of the screen, which stays where it is. */
  #zoomAt(at: Point, by: number, pan: Point = [0, 0]): void {
    const [x, y] = this.#toMap(at);
    const scale = this.#limit(this.#camera.scale * by);
    this.#move({ left: x - (at[0] + pan[0]) / scale, top: y - (at[1] + pan[1]) / scale, scale });
  }

  /** Keeps the middle of the window on the map. */
  #kept(camera: Camera): Camera {
    const [x, y] = this.middle;
    const keep = (corner: number, middle: number, side: number) =>
      Math.min(side, Math.max(0, corner + middle / camera.scale)) - middle / camera.scale;
    return {
      left: keep(camera.left, x, this.page[0]),
      top: keep(camera.top, y, this.page[1]),
      scale: camera.scale,
    };
  }

  #move(camera: Camera): void {
    this.#camera = this.#kept(camera);
    clearTimeout(this.#settle);
    this.#settle = window.setTimeout(() => this.#stop(), SETTLE);
    this.redraw();
    this.events.moved();
  }

  /** Draws the next frame, as something in it changed. */
  redraw(): void {
    if (!this.#frame) this.#frame = requestAnimationFrame(() => this.#draw());
  }

  /** What's in the window, and some way past its edges. */
  #around(past = 0, { left, top, scale } = this.#camera): Box {
    const [wide, tall] = [this.#size[0] / scale, this.#size[1] / scale];
    return [
      left - wide * past,
      top - tall * past,
      left + wide * (1 + past),
      top + tall * (1 + past),
    ];
  }

  #draw(): void {
    cancelAnimationFrame(this.#frame);
    this.#frame = 0;
    const { left, top, scale } = this.#camera;
    const device = scale * devicePixelRatio;
    const sharp = this.tiles.draw(this.#canvas, { left, top, scale: device });
    this.overview.surroundings(this.#canvas, { left, top, scale: device });
    outline(this.#canvas, this.#outlined, { left, top, scale: device }, devicePixelRatio);
    this.overview.line(this.#canvas, { left, top, scale: device }, devicePixelRatio);
    const busy = String(!sharp);
    if (this.box.ariaBusy !== busy) this.box.ariaBusy = busy;
    if (sharp && this.#waiting !== undefined) {
      this.events.sharp(performance.now() - this.#waiting);
      this.#waiting = undefined;
      if (CAN_HOVER.matches) this.tiles.near(this.#around());
    }
    if (this.#going || device === this.#sharp) return;
    // Tiles for every scale on the way would never be done in time, but some near enough are.
    this.tiles.want([{ area: this.#around(), scale: 2 ** Math.round(Math.log2(device)) }]);
  }

  /** Makes everything sharp, and then gets ready for wherever the map may go next. */
  #stop(): void {
    clearTimeout(this.#settle);
    this.#sharp = this.#camera.scale * devicePixelRatio;
    this.#waiting = performance.now();
    this.#ask();
    this.#draw();
    this.events.moved();
    this.events.settled();
  }

  /** Asks for the tiles that a place needs. */
  #ask(camera = this.#camera): void {
    const scale = this.#sharp;
    const around = (past = 0) => this.#around(past, this.#kept(camera));
    this.tiles.want([
      { area: around(), scale },
      { area: [0, 0, ...this.page], scale: WHOLE },
      ...this.next.map((view) => {
        const there = this.#kept(this.#cameraFor(view));
        return { area: this.#around(0, there), scale: there.scale * devicePixelRatio };
      }),
      { area: around(AHEAD), scale },
      { area: around(), scale: 2 ** Math.round(Math.log2(scale) - 1) },
      { area: around(-0.25), scale: 2 ** Math.round(Math.log2(scale) + 1) },
    ]);
  }

  /** Outlines some shapes, in place of any others. */
  outline(shapes: readonly Outlined[]): void {
    const now = this.#outlined;
    const isSame = ({ path, at }: Outlined, i: number) =>
      path === now[i]?.path && at[0] === now[i].at[0] && at[1] === now[i].at[1];
    if (shapes.length === now.length && shapes.every(isSame)) return;
    this.#outlined = shapes;
    this.redraw();
  }

  /** Shows the map again after its layers changed. */
  refresh(): void {
    this.#stop();
  }

  toMap(at: Point): Point {
    return this.#toMap(at);
  }

  toScreen([x, y]: Point): Point {
    const { left, top, scale } = this.#camera;
    return [(x - left) * scale, (y - top) * scale];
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
        this.#halt();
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
      this.#halt();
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
        if (event.pointerType !== "mouse") keepClick(box, event);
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
        "0": this.events.whole,
        Enter: () => this.events.enter(),
      };
      const action = actions[event.key];
      if (!action) return;
      event.preventDefault();
      action();
    });
    new ResizeObserver(() => this.resize()).observe(box);
  }

  /** Keep the same place in view when a panel opens or the phone turns. */
  resize(): void {
    const { whole } = this;
    const going = this.#going;
    const view = going ?? this.view;
    const [width, height] = this.#size;
    this.#measure();
    if (width === this.#size[0] && height === this.#size[1]) return;
    const fitted =
      Math.abs(view.span - whole.span) < 1 &&
      Math.hypot(view.at[0] - whole.at[0], view.at[1] - whole.at[1]) < 1;
    this.show(fitted ? this.whole : view, going !== undefined);
  }
}
