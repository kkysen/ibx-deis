/**
 * What the page is used for, sent to PostHog without its own script or cookies.
 *
 * Each browser gets a random ID, to count visitors and who comes back, and each time the page loads gets one too.
 */

import { type Spent, type StationTime, TimeAt, zoomLevel } from "./time-at.ts";

const ENDPOINT = "https://us.i.posthog.com/batch/";
/** This is public, since it can only send events. Other sites use the same project, so `site` tells them apart. */
const TOKEN = "phc_yeU63ZoiN2rE5nwYzRF5RTS4moUiCStTsYjqxck4G4sA";
const SITE = "ibx-deis";
/** The only host that anything is sent from. */
const HOST = "kkysen.github.io";
/** Every site on that host shares the same storage. */
const VISITOR = "ibx-deis:visitor";
const DELAY = 3000; // ms, so that a few clicks in a row are one request
const REPORT = 30_000; // ms between reports of the time spent, as some phones close pages without a word
const LONGEST = 120; // letters of a hover text, enough to tell what it's about

interface Loads {
  loads: number;
  load_mean_ms: number;
  load_max_ms: number;
}

/** Every event, and all that's sent with it. */
export interface Events {
  $pageview: {
    $referrer: string;
    $referring_domain: string;
    station: string | undefined;
    has_view: boolean;
  };
  /** The first time that the map was all sharp. */
  map_ready: { ms: number; dom_ready_ms: number | undefined };
  map_clicked: {
    hit: "station" | "shape" | "nothing";
    title: string | undefined;
    x: number;
    y: number;
    touch: boolean;
  };
  station_chosen: { station: string; from: "map" | "panel" };
  layers_changed: { layers: readonly string[]; on: boolean };
  control_used: { control: Control; on?: boolean };
  /** The panel, which on a phone is what the buttons at the bottom open. */
  section_opened: { section: string };
  /** The tables of a station or an entrance, by what they're about, and which numbers they show. */
  ridership_shown: { about: string; entrance: boolean };
  ridership_changed: { years: readonly string[]; peaks: readonly string[] };
  picture_saved: { format: string; long_side: number | undefined; ok: boolean; ms: number };
  link_clicked: { href: string };
  time_spent: Spent & Partial<Loads>;
  /** One for each station, as PostHog can add up a number by station but not the parts of a list. */
  station_time: StationTime;
}

export type Control = "zoom_in" | "zoom_out" | "whole_line" | "sheet_only" | "simplified";

type Json = Record<string, unknown>;

/** Not for tests, copies run locally, or anyone whose browser asks not to be tracked. */
const allowed =
  location.hostname === HOST &&
  !navigator.webdriver &&
  navigator.doNotTrack !== "1" &&
  !("globalPrivacyControl" in navigator && navigator.globalPrivacyControl);

function visitorId(): string {
  const id = crypto.randomUUID();
  try {
    const saved = localStorage.getItem(VISITOR);
    if (saved !== null) return saved;
    localStorage.setItem(VISITOR, id);
  } catch {
    // Some browsers keep nothing for private windows.
  }
  return id;
}

/** By how it's held and pointed at, as a tablet can say that it's a computer. */
function device(): "Mobile" | "Tablet" | "Desktop" {
  if (!matchMedia("(pointer: coarse)").matches) return "Desktop";
  return Math.min(screen.width, screen.height) < 600 ? "Mobile" : "Tablet";
}

const visitor = allowed ? visitorId() : "";
const session = allowed ? crypto.randomUUID() : "";
let queue: Json[] = [];
let timer: number | undefined;
let level: string | undefined;
let loads: number[] = [];
let ready = false;
const time = new TimeAt(performance.now(), document.visibilityState === "visible");

function flush(): void {
  clearTimeout(timer);
  timer = undefined;
  if (!queue.length) return;
  const batch = queue;
  queue = [];
  fetch(ENDPOINT, {
    method: "POST",
    body: JSON.stringify({ api_key: TOKEN, batch }),
    keepalive: true, // so that it's still sent as the page closes
  }).catch(() => {
    // It's offline or blocked, which is fine.
  });
}

export function capture<Name extends keyof Events>(event: Name, properties: Events[Name]): void {
  if (!allowed) return;
  queue.push({
    event,
    distinct_id: visitor,
    timestamp: new Date().toISOString(),
    properties: {
      site: SITE,
      $session_id: session,
      $process_person_profile: false, // only count visitors, without a profile of each
      $current_url: location.origin + location.pathname,
      $host: location.host,
      $pathname: location.pathname,
      $raw_user_agent: navigator.userAgent,
      $device_type: device(),
      $viewport_width: innerWidth,
      $viewport_height: innerHeight,
      zoom: level,
      ...properties,
    },
  });
  timer ??= window.setTimeout(flush, DELAY);
}

/** The map now shows this many feet in each pixel of the screen. */
export function zoomed(feetPerPixel: number): void {
  if (!allowed) return;
  level = zoomLevel(feetPerPixel);
  time.looks(performance.now(), { level });
}

/** This is the station that's chosen now, if any is. */
export function stationSelected(selected: string | undefined): void {
  if (allowed) time.looks(performance.now(), { selected });
}

/** This is the station in the middle of the map now, if it's zoomed in on one. */
export function stationInMiddle(middle: string | undefined): void {
  if (allowed) time.looks(performance.now(), { middle });
}

/** The map took this long to be sharp after it last moved. */
export function drawn(ms: number): void {
  if (!allowed) return;
  loads.push(ms);
  if (ready) return;
  ready = true;
  const [opening] = performance.getEntriesByType("navigation");
  capture("map_ready", {
    ms: Math.round(performance.now()),
    dom_ready_ms:
      opening instanceof PerformanceNavigationTiming
        ? Math.round(opening.domContentLoadedEventEnd)
        : undefined,
  });
}

export function mapClicked(
  at: readonly [number, number],
  touch: boolean,
  hit: Events["map_clicked"]["hit"],
  title?: string,
): void {
  const [x, y] = at.map(Math.round);
  capture("map_clicked", { hit, title: title?.slice(0, LONGEST), x: x ?? 0, y: y ?? 0, touch });
}

/** Which layers were turned on, and which off. */
export function layersChanged(before: ReadonlySet<string>, after: ReadonlySet<string>): void {
  const on = [...before].filter((id) => !after.has(id));
  const off = [...after].filter((id) => !before.has(id));
  if (on.length) capture("layers_changed", { layers: on, on: true });
  if (off.length) capture("layers_changed", { layers: off, on: false });
}

function report(): void {
  const taken = time.take(performance.now());
  if (!taken) return;
  const { spent, stations } = taken;
  const total = loads.reduce((a, b) => a + b, 0);
  capture("time_spent", {
    ...spent,
    ...(loads.length && {
      loads: loads.length,
      load_mean_ms: Math.round(total / loads.length),
      load_max_ms: Math.round(Math.max(...loads)),
    }),
  });
  for (const each of stations) capture("station_time", each);
  loads = [];
}

function leave(): void {
  time.shown(performance.now(), false);
  report();
  flush();
}

/** Starts counting, if it's allowed. */
export function startAnalytics(opened: { station: string | undefined; has_view: boolean }): void {
  if (!allowed) return;
  capture("$pageview", {
    $referrer: document.referrer || "$direct",
    $referring_domain: URL.parse(document.referrer)?.host || "$direct",
    ...opened,
  });
  for (const type of ["pointerdown", "pointermove", "wheel", "keydown"] as const) {
    const used = () => time.used(performance.now());
    window.addEventListener(type, used, { passive: true, capture: true });
  }
  document.addEventListener("click", ({ target }) => {
    const link = target instanceof Element ? target.closest<HTMLAnchorElement>("a[href]") : null;
    if (link) capture("link_clicked", { href: link.href });
  });
  setInterval(report, REPORT);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") leave();
    else time.shown(performance.now(), true);
  });
  window.addEventListener("pagehide", leave);
}
