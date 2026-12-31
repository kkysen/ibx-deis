import { type Box, shared, touches } from "../map/boxes.ts";
import type { Header } from "../map/ink.ts";
import type { SwitchId } from "../map/layers.ts";
import type { MapData, Point } from "../map/mapdata.ts";
import { render } from "../map/render.ts";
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
import { FILES, newerFiles, switchTo } from "./files.ts";
import { Overview } from "./overview.ts";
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
  type State,
  scaleBar,
  sheetOf,
  slug,
  stationInView,
  toHash,
  toPixels,
  viewOf,
} from "./view.ts";
import { Viewer } from "./viewer.ts";

const STATION_FEET = 1600; // across the shorter side, when a station is chosen
const NEAR_FEET = 5280; // across the shorter side, up to which the map is zoomed in on a station

/** The map itself, which only saving a picture needs. */
async function wholeMap(): Promise<MapData> {
  const found = await fetch(new URL("map.json", FILES));
  if (!found.ok) throw new Error(`map.json: ${found.status}`);
  return found.json();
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

  let asked = 0;
  /** What was clicked, and where on the map. It stays until something else is, or it's dismissed. */
  let selected: { title: string; spot: Point } | undefined;
  let selecting = false; // while what was clicked isn't known yet
  /** Shows what's at a point of the window, unless the pointer has moved on by the time that's known. */
  const point = async (at: Point) => {
    const ask = ++asked;
    const found = await tiles.hover(viewer.toMap(at), 5 / viewer.scale);
    if (ask !== asked) return;
    if (!found?.title) {
      hideTooltip();
      return;
    }
    viewer.outline(found.shapes);
    tooltip.show(found.title, at);
  };
  /** Selects what's at a point of the window, and gives its title. */
  const select = async (at: Point, reach: number, otherwise?: string) => {
    const ask = ++asked;
    const spot = viewer.toMap(at);
    selecting = true;
    const found = await tiles.hover(spot, reach / viewer.scale);
    if (ask !== asked) return found?.title;
    hideTooltip();
    if (found?.title) {
      selected = { title: found.title, spot };
      viewer.outline(found.shapes);
      follow();
    } else if (otherwise) tooltip.show(otherwise, at);
    return found?.title;
  };
  /** Keeps the tooltip of what's selected beside it, for as long as that's in the window. */
  const follow = () => {
    if (!selected) return;
    const [x, y] = viewer.toScreen(selected.spot);
    if (x < 0 || y < 0 || x > box.clientWidth || y > box.clientHeight) tooltip.hide();
    else tooltip.show(selected.title, [x, y]);
  };
  const hideTooltip = () => {
    asked++;
    selected = undefined;
    selecting = false;
    tooltip.hide();
    viewer.outline([]);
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
      clearTimeout(written);
      // Safari refuses more than 100 changes to the address in 30 seconds.
      written = window.setTimeout(() => history.replaceState(null, "", `#${toHash(state)}`), 300);
    },
    sharp: drawn,
    tap: (at, touch) => {
      const station = overview.stationAt(at, viewer.camera);
      const spot = viewer.toMap(at);
      if (station) {
        mapClicked(spot, touch, "station", station.name);
        choose(slug(station.name), "map");
        return;
      }
      void select(at, touch ? 16 : 5).then((title) =>
        mapClicked(spot, touch, title ? "shape" : "nothing", title),
      );
    },
    hover: (at) => {
      const station = at && overview.stationAt(at, viewer.camera);
      box.classList.toggle("over-station", station !== undefined);
      if (selected || selecting) return;
      if (station) {
        hideTooltip();
        tooltip.show(station.name, at);
      } else if (at) void point(at);
      else hideTooltip();
    },
    enter: () => void select(viewer.middle, 16, words.NOTHING_HERE),
    whole: () => wholeLine(),
  });

  let showing = "";
  const change = (changes: Partial<State>, gone: readonly (keyof State)[] = []) => {
    const next = { ...state, ...changes };
    for (const key of gone) delete next[key];
    state = next;
    stationSelected(state.station);
    panel.update(state);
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

  const goToStation = (smooth = true) => {
    const station = stationNow();
    if (!station) return;
    const sheet = within();
    const view = sheet
      ? viewOf(sheet, viewer.clearSize)
      : { at: station.at, span: toPixels(map, STATION_FEET) };
    viewer.show(view, smooth);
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
    const file = `ibx-map${state.station ? `-${state.station}` : ""}.${format}`;
    if (format === "svg") {
      download(svgBlob(picture), file);
      return words.SAVED(file);
    }
    const { blob, width, height } = await toPng(picture, wide, tall);
    download(blob, file);
    return width < wide ? words.SAVED_SMALLER(file, width, height) : words.SAVED(file);
  };

  const wholeLine = () => {
    change({}, ["station", "sheet"]);
    viewer.resize();
    viewer.show(viewer.whole);
  };
  const choose = (station: string, from: "map" | "panel") => {
    capture("station_chosen", { station, from });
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
    const { view } = state; // which `change` replaces with the one on screen
    change({});
    viewer.resize();
    if (view) viewer.show(view, smooth);
    else if (state.station) goToStation(smooth);
    else viewer.show(viewer.whole, smooth);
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

async function picture(file: string): Promise<ImageBitmap> {
  const found = await fetch(new URL(file, FILES));
  if (!found.ok) throw new Error(`${file}: ${found.status}`);
  return createImageBitmap(await found.blob());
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
