/** How long the map is looked at, and at which zoom levels. Each change of scale only costs a sum. */

const IDLE = 30_000; // ms: how long after the last touch, key, or movement someone still counts as looking

/** A scale's zoom level: how many feet of the map a screen pixel covers, to the nearest power of 2. */
export const zoomLevel = (feetPerPixel: number): string =>
  String(2 ** Math.round(Math.log2(feetPerPixel)));

export interface Spent {
  visible_seconds: number;
  active_seconds: number;
  /** The active seconds at each zoom level. */
  zoom_seconds: Record<string, number>;
  /** The level that most of them were at. */
  zoom_most?: string;
}

const seconds = (ms: number): number => Math.round(ms / 100) / 10;

export class TimeAt {
  #last: number;
  #used: number;
  #visible = 0;
  #active = new Map<string, number>();

  constructor(
    now: number,
    private showing: boolean,
    private level?: string,
  ) {
    this.#last = now;
    this.#used = now;
  }

  /** Someone did something. */
  used(now: number): void {
    this.#add(now);
    this.#used = now;
  }

  zoomed(now: number, level: string): void {
    if (level === this.level) return;
    this.#add(now);
    this.level = level;
  }

  shown(now: number, showing: boolean): void {
    this.#add(now);
    this.showing = showing;
    if (showing) this.#used = now;
  }

  /** What was spent since this was last asked, or nothing if nobody was looking. */
  take(now: number): Spent | undefined {
    this.#add(now);
    if (!this.#active.size) return undefined;
    const most = [...this.#active].reduce((a, b) => (b[1] > a[1] ? b : a));
    const spent: Spent = {
      visible_seconds: seconds(this.#visible),
      active_seconds: seconds([...this.#active.values()].reduce((a, b) => a + b)),
      zoom_seconds: Object.fromEntries([...this.#active].map(([at, ms]) => [at, seconds(ms)])),
      zoom_most: most[0],
    };
    this.#visible = 0;
    this.#active.clear();
    return spent;
  }

  #add(now: number): void {
    const active = Math.min(now, this.#used + IDLE) - this.#last;
    if (this.showing) {
      this.#visible += now - this.#last;
      if (active > 0 && this.level !== undefined) {
        this.#active.set(this.level, (this.#active.get(this.level) ?? 0) + active);
      }
    }
    this.#last = now;
  }
}
