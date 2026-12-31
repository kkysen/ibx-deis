import { type Box, pathBox, shared, touches } from "../map/boxes.ts";
import type { Header } from "../map/ink.ts";
import { BUS, LIRR, type SwitchId } from "../map/layers.ts";
import type { Forecasts, MapData, Point, Station } from "../map/mapdata.ts";
import { render, routeColor } from "../map/render.ts";
import { FONT } from "../map/text.ts";
import {
  capture,
  drawn,
  layersChanged,
  mapClicked,
  startAnalytics,
  stationInMiddle,
  stationSelected,
  zoomed,
} from "./analytics.ts";
import { button, iconButton, make } from "./dom.ts";
import { file, newerFiles, switchTo } from "./files.ts";
import { busesOf, mayHaveTables, type Network, type Subject, subjectOf } from "./forecasts.ts";
import { Overview } from "./overview.ts";
import type { Found, Outlined } from "./painter.ts";
import { type Format, Panel } from "./panel.ts";
import { download, FONTS, fontCss, svgBlob, toPng } from "./save.ts";
import * as words from "./strings.ts";
import { Tiles } from "./tiles.ts";
import { Tooltip } from "./tooltip.ts";
import {
  alongLine,
  fromHash,
  HIDDEN_AT_FIRST,
  hiddenLayers,
  pictureSize,
  type Selected,
  type State,
  scaleBar,
  selectedAt,
  sheetOf,
  slug,
  stationInView,
  toHash,
  toPixels,
  type View,
  viewOf,
} from "./view.ts";
import { Viewer } from "./viewer.ts";

const STATION_FEET = 1600; // across the shorter side, when a station is chosen
const NEAR_FEET = 5280; // across the shorter side, up to which the map is zoomed in on a station

/** How long the pointer has to stay on a thing before its tables show, in milliseconds. */
const PREVIEW_AFTER = 150;

/** How a whole line is highlighted. */
function styleOf(line: string): { color: string; width: number } {
  if (line.startsWith("bus ")) return BUS;
  const color = line.startsWith("subway ") ? routeColor(line.slice("subway ".length)) : LIRR;
  return { color, width: 4.5 };
}

/** Bus routes or rail lines, with a box around each part. */
interface Lines extends Network {
  parts: (Network["parts"][number] & { box: Box })[];
}

/** The map itself, which only saving a picture needs. */
async function wholeMap(): Promise<MapData> {
  return (await file("map.json")).json();
}

function start(
  map: Header,
  box: HTMLElement,
  main: HTMLElement,
  opened: Promise<string | undefined>,
): void {
  const canvas = make("canvas", { aria: { hidden: "true" } });
  box.append(canvas);
  const tiles = new Tiles(map, FONTS, {
    finished: () => viewer.redraw(),
    failed: () => {
      status.hidden = false;
      void newerFiles().then((newest) => newest && switchTo(newest));
    },
  });
  const overview = new Overview(map);
  const status = make("p", { id: "loading", role: "status", hidden: true }, words.LOAD_FAILED);
  const update = make(
    "div",
    { className: "update", role: "status", hidden: true },
    words.NEW_VERSION,
    button(words.RELOAD, () => location.reload()),
  );
  const checkVersion = async () => {
    if (document.visibilityState === "visible" && (await newerFiles())) update.hidden = false;
  };
  const stations = alongLine(map.stations);
  const tooltip = new Tooltip(box);
  let state = fromHash(location.hash, stations);
  let written = 0;

  const stationNow = () => stations.find(({ name }) => slug(name) === state.station);
  /** The only part of the map to show, if not all of it does. */
  const within = (): Box | undefined => {
    const station = state.sheet && stationNow();
    return station ? sheetOf(station, map.sheets) : undefined;
  };
  /** What saving a picture saves: what's on the screen, without any blank edges. */
  const onScreen = (): Box => {
    const around = within();
    return around && touches(around, viewer.area) ? shared(around, viewer.area) : viewer.area;
  };

  const bar = make("div", { className: "scale" });
  const drawBar = () => {
    const { feet, miles } = scaleBar(map.feet_per_pixel / viewer.scale, 140);
    bar.textContent = miles ? words.MILES(miles) : words.FEET(feet);
    bar.style.width = `${toPixels(map, feet) * viewer.scale}px`;
  };

  /** Says in the address what shows, once it has stayed the same for a moment. */
  const write = () => {
    clearTimeout(written);
    // Safari refuses more than 100 changes to the address in 30 seconds.
    written = window.setTimeout(() => history.replaceState(null, "", `#${toHash(state)}`), 300);
  };

  let forecasts: Promise<Forecasts> | undefined;
  let loaded: Forecasts | undefined;
  const loadForecasts = (): Promise<Forecasts> => {
    forecasts ??= file("forecasts.json")
      .then((found): Promise<Forecasts> => found.json())
      .then((all) => {
        loaded = all;
        return all;
      });
    forecasts.catch(() => {
      forecasts = undefined; // so that it's asked for again
    });
    return forecasts;
  };
  const networks = new Map<string, Promise<Lines>>();
  const network = async (name: "buses" | "rail"): Promise<Lines> => {
    const load = async (): Promise<Lines> => {
      const { parts, signs }: Network = await (await file(`${name}.json`)).json();
      return { parts: parts.map((part) => ({ ...part, box: pathBox(part.path) })), signs };
    };
    const asked = networks.get(name) ?? load();
    networks.set(name, asked);
    return asked.catch(() => {
      networks.delete(name); // so that it's asked for again
      return { parts: [], signs: [] };
    });
  };
  /** The whole of some bus routes or rail lines, unless they're hidden. */
  const pathsOf = async (lines: readonly string[]): Promise<Outlined[]> => {
    const wanted = new Set(lines);
    const hidden = hiddenLayers(state.hidden);
    const named = (start: string) => lines.some((line) => line.startsWith(start));
    const has = [
      ...(named("bus ") && !hidden.has("bus-routes") ? [network("buses")] : []),
      ...(named("subway ") || named("lirr ") ? [network("rail")] : []),
    ];
    return (await Promise.all(has)).flatMap(({ parts, signs }): Outlined[] => [
      ...parts.flatMap(({ path, lines: its, box }): Outlined[] => {
        const line = its.find((each) => wanted.has(each));
        return line ? [{ path, at: [0, 0], line: styleOf(line), box }] : [];
      }),
      ...signs.map(({ line, ...over }): Outlined => {
        return { path: wanted.has(line) ? over.path : "", at: [0, 0], over };
      }),
    ]);
  };
  let prepared = false;
  /** Loads what pointing at things needs, once the map itself has all that it does. */
  const prepare = () => {
    if (prepared || !matchMedia("(hover: hover)").matches) return;
    prepared = true;
    const buses = hiddenLayers(state.hidden).has("bus-routes") ? [] : [network("buses")];
    void Promise.allSettled([loadForecasts(), network("rail"), ...buses]);
  };
  let buses: readonly Outlined[] = [];
  let pointed: readonly Outlined[] = [];
  let through: readonly Outlined[] = []; // the whole lines of what's pointed at
  let followed = ""; // which lines those are
  const draw = () => viewer.outline([...buses, ...through, ...pointed]);
  /** Outlines what's pointed at or selected, with the whole lines it's of. */
  const outline = (found?: Pick<Found, "shapes" | "lines">) => {
    pointed = found?.shapes ?? [];
    const lines = found?.lines ?? [];
    const now = lines.join();
    if (now !== followed) {
      followed = now;
      through = [];
      if (now) {
        void pathsOf(lines).then((paths) => {
          if (now !== followed) return;
          through = paths;
          draw();
        });
      }
    }
    draw();
  };
  /** Outlines the bus routes that the tables are about. */
  const outlineBuses = async (routes: readonly string[]) => {
    const now = tables;
    const paths = await pathsOf(routes.map((route) => `bus ${route}`));
    if (now !== tables) return;
    buses = paths;
    draw();
  };
  /** What's pointed at, if it has tables. They show in place of the others for as long as it is. */
  let preview: Subject | undefined;
  let waiting = 0;
  const keyOf = (subject: Subject | undefined) =>
    JSON.stringify(
      subject && [subject.kind, subject.name, subject.kind === "entrance" && subject.way.code],
    );
  /** Waits a moment, so that what the pointer only passes over doesn't flash by. */
  const previewSoon = (subject: Subject | undefined) => {
    clearTimeout(waiting);
    waiting = window.setTimeout(() => {
      const next = panel.navigation.shows("stations") ? subject : undefined;
      if (keyOf(next) === keyOf(preview)) return;
      preview = next;
      void showTables();
    }, PREVIEW_AFTER);
  };
  const endPreview = () => {
    clearTimeout(waiting);
    preview = undefined;
  };
  let tables = 0;
  let about = "";
  let counted = "";
  let hasTables = false; // whether what's selected does
  /** Shows the tables of what's selected, or else of the station that's chosen. Says if there are any. */
  const showTables = async (): Promise<boolean> => {
    const now = ++tables;
    const thing = selected;
    const station = stationNow();
    if (!thing && !station && !preview) {
      hasTables = false;
      about = "";
      panel.ridership.clear();
      void outlineBuses([]);
      return false;
    }
    try {
      const all = await loadForecasts();
      if (now !== tables) return false;
      const own = thing && subjectOf(thing, thing.spot, all, stations);
      const chosen: Subject | undefined = station && { kind: "ibx", name: station.name };
      const subject = preview ?? (own === undefined ? chosen : own);
      hasTables = Boolean(own);
      follow();
      void outlineBuses(subject ? busesOf(all, subject) : []);
      if (!subject) {
        about = "";
        panel.ridership.clear();
        return false;
      }
      const next = keyOf(subject);
      if (next !== about) {
        about = next;
        panel.ridership.show(all, subject);
      }
      if (next !== counted && !preview) {
        counted = next;
        capture("ridership_shown", { about: subject.name, entrance: subject.kind === "entrance" });
      }
      return hasTables;
    } catch {
      if (now === tables) {
        about = "";
        panel.ridership.clear(words.RIDERSHIP_FAILED);
      }
      return false;
    }
  };

  let asked = 0;
  let pointing = 0;
  /** What was clicked, and where on the map. It stays until something else is, or it's dismissed. */
  let selected: (Pick<Found, "title" | "layers" | "routes"> & { spot: Point }) | undefined;
  let selecting = false; // while what was clicked isn't known yet
  let next: Point | undefined; // where the pointer has gone since what's being looked up
  let looking = false;
  /** Shows what's under the pointer. It can move faster than that's found, so only its last place counts. */
  const point = async (at: Point) => {
    next = at;
    if (looking) return;
    looking = true;
    try {
      while (next) {
        const now: Point = next;
        next = undefined;
        await lookAt(now);
      }
    } finally {
      looking = false;
    }
  };
  /** Stops looking up what was under the pointer. */
  const unpoint = () => {
    pointing++;
    next = undefined;
  };
  /** Shows what's at a point of the window, unless the pointer has left by the time that's known. */
  const lookAt = async (at: Point) => {
    const [ask, before] = [pointing, asked];
    const isOld = () => ask !== pointing || before !== asked;
    const spot = viewer.toMap(at);
    const found = await tiles.hover(spot, 5 / viewer.scale);
    if (isOld()) return;
    if (!found?.title) {
      previewSoon(undefined);
      if (!selected) hideTooltip();
      return;
    }
    const { title, routes, layers } = found;
    const may = mayHaveTables(layers);
    if (may && !loaded) {
      // It's named without waiting for them, and looked up again once they're there.
      void loadForecasts().then(
        () => {
          if (!isOld()) void point(next ?? at);
        },
        () => undefined,
      );
    }
    const subject = may && loaded ? subjectOf(found, spot, loaded, stations) : undefined;
    previewSoon(subject ?? undefined);
    if (selected) return;
    outline(found);
    tooltip.show(title, next ?? at, { routes, forecasts: subject ? clickHint() : undefined });
  };
  /** Says that a click shows forecasts, unless the panel shows them already. */
  const clickHint = () => (panel.navigation.shows("stations") ? undefined : "click");
  /** Selects what's at a spot of the map, and gives its title. */
  const select = async (spot: Selected, otherwise?: string) => {
    const ask = ++asked;
    endPreview();
    selecting = true;
    const found = await tiles.hover(spot.at, spot.reach);
    if (ask !== asked) return found?.title;
    hideTooltip();
    if (!found?.title) {
      if (otherwise) tooltip.show(otherwise, viewer.toScreen(spot.at));
      return undefined;
    }
    const { title, layers, routes } = found;
    selected = { title, layers, routes, spot: spot.at };
    state = { ...state, selected: spot };
    write();
    outline(found);
    follow();
    const own = asked;
    void showTables().then((any) => any && own === asked && openTables(spot.at));
    return title;
  };
  /** Opens the panel at the tables, and keeps what they're about in what's left of the window. */
  const openTables = (spot: Point) => {
    if (panel.navigation.shows("stations")) return;
    panel.navigation.show("stations");
    viewer.resize();
    const [x, y] = viewer.toScreen(spot);
    const inside = x > 0 && y > 0 && x < box.clientWidth && y < box.clientHeight;
    if (!inside) viewer.show({ ...viewer.view, at: spot });
  };
  /** What a touch or click at a point of the window can select. */
  const under = (at: Point, reach: number): Selected =>
    selectedAt(viewer.toMap(at), reach / viewer.scale);
  /** Keeps the tooltip of what's selected beside it, for as long as that's in the window. */
  const follow = () => {
    if (!selected) return;
    const [x, y] = viewer.toScreen(selected.spot);
    if (x < 0 || y < 0 || x > box.clientWidth || y > box.clientHeight) tooltip.hide();
    else {
      const { title, routes, spot } = selected;
      const hides = hasTables && !panel.navigation.shows("stations");
      tooltip.show(title, [x, y], {
        routes,
        forecasts: hides ? () => openTables(spot) : undefined,
      });
    }
  };
  const hideTooltip = () => {
    asked++;
    selecting = false;
    if (selected) {
      selected = undefined;
      hasTables = false;
      const { selected: _, ...rest } = state;
      state = rest;
      write();
      void showTables();
    }
    tooltip.hide();
    outline();
  };

  const viewer = new Viewer(box, canvas, tiles, overview, [map.width, map.height], {
    moved: () => {
      if (selected) follow();
      else if (!selecting) hideTooltip();
      drawBar();
    },
    settled: () => {
      state = { ...state, view: viewer.view };
      panel.sizes((longSide) => pictureSize(onScreen(), longSide));
      drawBar();
      zoomed(map.feet_per_pixel / viewer.scale);
      const widest = toPixels(map, NEAR_FEET);
      const middle = stationInView(viewer.view, viewer.area, stations, widest);
      stationInMiddle(middle && slug(middle.name));
      write();
    },
    sharp: (ms) => {
      drawn(ms);
      prepare();
    },
    tap: (at, touch) => {
      const station = overview.stationAt(at, viewer.camera);
      const spot = viewer.toMap(at);
      if (station) {
        mapClicked(spot, touch, "station", station.name);
        choose(slug(station.name), "map");
        return;
      }
      void select(under(at, touch ? 16 : 5)).then((title) =>
        mapClicked(spot, touch, title ? "shape" : "nothing", title),
      );
    },
    hover: (at) => {
      const station = at && overview.stationAt(at, viewer.camera);
      box.classList.toggle("over-station", station !== undefined);
      if (selecting) return;
      if (at && !station) {
        void point(at);
        return;
      }
      unpoint();
      previewSoon(station && { kind: "ibx", name: station.name });
      if (selected) return;
      hideTooltip();
      if (station) tooltip.show(station.name, at, { forecasts: clickHint() });
    },
    enter: () => void select(under(viewer.middle, 16), words.NOTHING_HERE),
    whole: () => wholeLine(),
  });

  let showing = "";
  const change = (changes: Partial<State>, gone: readonly (keyof State)[] = []) => {
    const next = { ...state, ...changes };
    for (const key of gone) delete next[key];
    state = next;
    stationSelected(state.station);
    panel.update(state);
    void showTables();
    const shown = { hidden: hiddenLayers(state.hidden), within: within() };
    const simple = !state.detailed;
    const now = JSON.stringify([[...shown.hidden], shown.within, simple]);
    if (now === showing) return;
    showing = now;
    hideTooltip(); // as what's selected may not show anymore
    tiles.show(shown);
    overview.show(shown, simple);
    if (now === AT_FIRST)
      void picture("overview.webp").then((image) => showing === now && tiles.whole(image));
    viewer.refresh();
  };

  const viewAt = ({ at }: Station): View => ({ at, span: toPixels(map, STATION_FEET) });
  const goToStation = (smooth = true) => {
    const station = stationNow();
    if (!station) return;
    const sheet = within();
    // The stations before and after it are the likeliest to be next, unless each shows only its own sheet.
    const i = stations.indexOf(station);
    const beside = sheet ? [] : [stations[i + 1], stations[i - 1]];
    viewer.next = beside.flatMap((each) => (each ? [viewAt(each)] : []));
    viewer.show(sheet ? viewOf(sheet, viewer.clearSize) : viewAt(station), smooth);
  };

  const save = async (format: Format, longSide: number): Promise<string> => {
    const began = performance.now();
    const done = (ok: boolean) =>
      capture("picture_saved", {
        format,
        long_side: format === "png" ? longSide : undefined,
        ok,
        ms: Math.round(performance.now() - began),
      });
    try {
      const saved = await savePicture(format, longSide);
      done(true);
      return saved;
    } catch (error) {
      done(false);
      throw error;
    }
  };
  const savePicture = async (format: Format, longSide: number): Promise<string> => {
    const around = within();
    const area = onScreen();
    const side = Math.max(area[2] - area[0], area[3] - area[1]) * viewer.scale;
    const [wide, tall] = pictureSize(area, format === "png" ? longSide : side);
    const picture = render(await wholeMap(), {
      area,
      size: [wide, tall],
      hidden: hiddenLayers(state.hidden),
      legends: false,
      css: await fontCss(),
      credit: words.EXPORT_CREDIT,
      ...(around && { within: around }),
    });
    const name = `ibx-map${state.station ? `-${state.station}` : ""}.${format}`;
    if (format === "svg") {
      download(svgBlob(picture), name);
      return words.SAVED(name);
    }
    const { blob, width, height } = await toPng(picture, wide, tall);
    download(blob, name);
    return width < wide ? words.SAVED_SMALLER(name, width, height) : words.SAVED(name);
  };

  const wholeLine = () => {
    viewer.next = [];
    change({}, ["station", "sheet"]);
    viewer.resize();
    viewer.show(viewer.whole);
  };
  const choose = (station: string, from: "map" | "panel") => {
    capture("station_chosen", { station, from });
    endPreview();
    hideTooltip(); // or the tables would still be about what's selected
    change({ station });
    viewer.resize();
    goToStation();
  };
  const panel = new Panel(stations, {
    station: (station) => {
      if (station) choose(station, "panel");
      else wholeLine();
    },
    sheet: (only) => {
      capture("control_used", { control: "sheet_only", on: only });
      if (only) change({ sheet: true });
      else change({}, ["sheet"]);
      goToStation();
    },
    hidden: (hidden: ReadonlySet<SwitchId>) => {
      layersChanged(state.hidden, hidden);
      change({ hidden });
    },
    simple: (simple: boolean) => {
      capture("control_used", { control: "simplified", on: simple });
      if (simple) change({}, ["detailed"]);
      else change({ detailed: true });
    },
    save,
    opened: (section) => capture("section_opened", { section }),
    changed: () => follow(),
    when: (when) => capture("ridership_changed", { ...when }),
  });

  const controls = make(
    "div",
    { className: "controls" },
    iconButton("plus", words.ZOOM_IN, () => {
      capture("control_used", { control: "zoom_in" });
      viewer.zoom(2);
    }),
    iconButton("minus", words.ZOOM_OUT, () => {
      capture("control_used", { control: "zoom_out" });
      viewer.zoom(0.5);
    }),
    iconButton("fit", words.WHOLE_LINE, () => {
      capture("control_used", { control: "whole_line" });
      wholeLine();
    }),
  );
  const credit = make(
    "a",
    { className: "credit", href: "https://www.openstreetmap.org/copyright" },
    words.SOURCE_OSM,
  );
  box.append(tooltip.element);
  main.append(...panel.navigation.parts);
  panel.navigation.adapt();
  box.after(status, bar, credit, controls, update);
  viewer.resize();

  const open = (smooth: boolean) => {
    state = fromHash(location.hash, stations);
    // `change` replaces the view with the one on screen, and forgets what was selected.
    const { view, selected: spot } = state;
    change({});
    viewer.resize();
    if (view) viewer.show(view, smooth);
    else if (state.station) goToStation(smooth);
    else viewer.show(viewer.whole, smooth);
    if (spot) void select(spot);
  };
  window.addEventListener("hashchange", () => {
    open(true);
  });
  window.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (selected || !tooltip.element.hidden) hideTooltip();
    else if (!panel.navigation.element.hidden) panel.navigation.close();
  });
  startAnalytics(opening(fromHash(location.hash, stations)));
  open(false);
  void picture("context.webp").then((image) => {
    overview.context = image;
    viewer.redraw();
  });
  void file("beyond.json").then(async (found) => {
    overview.tracks = await found.json();
    viewer.redraw();
  });
  void opened.then((newest) => {
    if (newest && !switchTo(newest)) update.hidden = false;
  });
  // A page can stay open for days, but it shouldn't load again by itself while it's in use.
  document.addEventListener("visibilitychange", checkVersion);
  // Until then, the stations' names are in another font.
  void document.fonts.load(`bold 1em ${FONT}`).then(() => viewer.redraw());
}

const opening = ({ station, view }: State) => ({ station, has_view: view !== undefined });

const AT_FIRST = JSON.stringify([[...hiddenLayers(HIDDEN_AT_FIRST)], undefined, true]);

async function picture(name: string): Promise<ImageBitmap> {
  return createImageBitmap(await (await file(name)).blob());
}

// Browsers can open an old page that they kept.
const opened = newerFiles();
const page = make("main");
const box = make("div", {
  id: "map",
  tabIndex: 0,
  role: "application",
  aria: { label: words.MAP_LABEL, description: words.MAP_KEYS },
});
page.append(make("div", { className: "workspace" }, box));
document.body.append(page);
const commitTime = document.querySelector<HTMLTimeElement>(".version time");
if (commitTime) {
  commitTime.textContent = new Date(commitTime.dateTime).toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    second: "2-digit",
  });
}
const header: Header = JSON.parse(document.getElementById("header")?.textContent ?? "");
start(header, box, page, opened);
