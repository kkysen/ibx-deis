/** How long the map is looked at, at which zoom levels, and at which stations. Each change only costs a sum. */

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

/** The active seconds that had to do with a station. */
export interface StationTime {
  station: string;
  /** While it was the one chosen, even if the map was moved away from it. */
  selected_seconds: number;
  /** While it was the nearest to the middle of a map that was zoomed in. */
  middle_seconds: number;
}

/** What's being looked at. */
export interface Looking {
  level?: string | undefined;
  selected?: string | undefined;
  middle?: string | undefined;
}

const seconds = (ms: number): number => Math.round(ms / 100) / 10;

export class TimeAt {
  #last: number;
  #used: number;
  #visible = 0;
  #active = 0;
  #spent = {
    level: new Map<string, number>(),
    selected: new Map<string, number>(),
    middle: new Map<string, number>(),
  };

  constructor(
    now: number,
    private showing: boolean,
    private looking: Looking = {},
  ) {
    this.#last = now;
    this.#used = now;
  }

  /** Someone did something. */
  used(now: number): void {
    this.#add(now);
    this.#used = now;
  }

  /** Something else is being looked at. What isn't given stays the same. */
  looks(now: number, changes: Looking): void {
    this.#add(now);
    this.looking = { ...this.looking, ...changes };
  }

  shown(now: number, showing: boolean): void {
    this.#add(now);
    this.showing = showing;
    if (showing) this.#used = now;
  }

  /** What was spent since this was last asked, or nothing if nobody was looking. */
  take(now: number): { spent: Spent; stations: StationTime[] } | undefined {
    this.#add(now);
    const { level, selected, middle } = this.#spent;
    if (!level.size) return undefined;
    const most = [...level].reduce((a, b) => (b[1] > a[1] ? b : a));
    const spent: Spent = {
      visible_seconds: seconds(this.#visible),
      active_seconds: seconds(this.#active),
      zoom_seconds: Object.fromEntries([...level].map(([at, ms]) => [at, seconds(ms)])),
      zoom_most: most[0],
    };
    const stations = [...new Set([...selected.keys(), ...middle.keys()])].map((station) => ({
      station,
      selected_seconds: seconds(selected.get(station) ?? 0),
      middle_seconds: seconds(middle.get(station) ?? 0),
    }));
    this.#visible = 0;
    this.#active = 0;
    for (const each of [level, selected, middle]) each.clear();
    return { spent, stations };
  }

  #add(now: number): void {
    const active = Math.min(now, this.#used + IDLE) - this.#last;
    if (this.showing) {
      this.#visible += now - this.#last;
      if (active > 0 && this.looking.level !== undefined) {
        this.#active += active;
        for (const kind of ["level", "selected", "middle"] as const) {
          const at = this.looking[kind];
          const spent = this.#spent[kind];
          if (at !== undefined) spent.set(at, (spent.get(at) ?? 0) + active);
        }
      }
    }
    this.#last = now;
  }
}
