import { LAYERS, type SwitchId } from "../map/layers.ts";
import type { MapData } from "../map/mapdata.ts";
import { render } from "../map/render.ts";
import { iconButton, make } from "./dom.ts";
import { type Format, Panel } from "./panel.ts";
import { download, fontCss, svgBlob, toPng } from "./save.ts";
import * as words from "./strings.ts";
import { Tooltip } from "./tooltip.ts";
import {
  alongLine,
  fromHash,
  hiddenLayers,
  pictureSize,
  type State,
  scaleBar,
  slug,
  toHash,
  toPixels,
} from "./view.ts";
import { Viewer } from "./viewer.ts";

const SVG = "http://www.w3.org/2000/svg";
const STATION_FEET = 1600; // across the shorter side, when a station is chosen
const WIDE = matchMedia("(min-width: 48rem)");

/** Puts the layers inside a group that can be clipped to a circle. */
function clipper(svg: SVGSVGElement) {
  const clip = document.createElementNS(SVG, "clipPath");
  clip.id = "within";
  const circle = clip.appendChild(document.createElementNS(SVG, "circle"));
  const all = document.createElementNS(SVG, "g");
  all.append(...svg.querySelectorAll(":scope > g"));
  svg.append(clip, all);
  return (within?: { at: readonly [number, number]; radius: number }) => {
    if (!within) {
      all.removeAttribute("clip-path");
      return;
    }
    circle.setAttribute("cx", String(within.at[0]));
    circle.setAttribute("cy", String(within.at[1]));
    circle.setAttribute("r", String(within.radius));
    all.setAttribute("clip-path", "url(#within)");
  };
}

function start(map: MapData, box: HTMLElement, main: HTMLElement): void {
  box.innerHTML = render(map, { legends: false, keepHidden: true, hover: "data" });
  const svg = box.querySelector("svg");
  if (!svg) throw new Error("the map has no drawing");
  svg.querySelector(":scope > title")?.remove(); // or the browser shows it everywhere
  svg.setAttribute("aria-hidden", "true");
  const clip = clipper(svg);
  const stations = alongLine(map.stations);
  const tooltip = new Tooltip(box);
  let state = fromHash(location.hash, stations);
  let written = 0;

  const circle = () => {
    const station = stations.find(({ name }) => slug(name) === state.station);
    if (!station || !state.within) return undefined;
    return { at: station.at, radius: toPixels(map, state.within) };
  };

  const bar = make("div", { className: "scale" });
  const drawBar = () => {
    const { feet, miles } = scaleBar(map.feet_per_pixel / viewer.scale, 140);
    bar.textContent = miles ? words.MILES(miles) : words.FEET(feet);
    bar.style.width = `${toPixels(map, feet) * viewer.scale}px`;
  };

  const viewer = new Viewer(box, svg, [map.width, map.height], {
    moved: () => {
      tooltip.hide();
      drawBar();
    },
    settled: () => {
      state = { ...state, view: viewer.view };
      panel.sizes((longSide) => pictureSize(viewer.area, longSide));
      drawBar();
      clearTimeout(written);
      // Safari refuses more than 100 changes to the address in 30 seconds.
      written = window.setTimeout(() => history.replaceState(null, "", `#${toHash(state)}`), 300);
    },
    tap: (at, touch) => {
      const found = tooltip.find(at, touch ? 16 : 5);
      if (found) tooltip.show(found, at);
      else tooltip.hide();
    },
    hover: (at) => {
      const found = at && tooltip.find(at, 5);
      if (found) tooltip.show(found, at);
      else tooltip.hide();
    },
    enter: () => tooltip.show(tooltip.find(viewer.middle, 16) ?? words.NOTHING_HERE, viewer.middle),
  });

  const groups = new Map(LAYERS.map(({ id }) => [id, svg.querySelector<SVGElement>(`#${id}`)]));
  const change = (changes: Partial<State>, gone: readonly (keyof State)[] = []) => {
    const next = { ...state, ...changes };
    for (const key of gone) delete next[key];
    state = next;
    const hidden = hiddenLayers(state.hidden);
    for (const [id, group] of groups) {
      if (hidden.has(id)) group?.setAttribute("display", "none");
      else group?.removeAttribute("display");
    }
    clip(circle());
    tooltip.hide();
    panel.update(state);
    cover();
  };

  const goToStation = (smooth = true) => {
    const station = stations.find(({ name }) => slug(name) === state.station);
    if (!station) return;
    const feet = state.within ? state.within * 2.1 : STATION_FEET;
    viewer.show({ at: station.at, span: toPixels(map, feet) }, smooth);
  };

  const save = async (format: Format, longSide: number): Promise<string> => {
    const { area } = viewer;
    const onScreen = Math.max(area[2] - area[0], area[3] - area[1]) * viewer.scale;
    const [wide, tall] = pictureSize(area, format === "png" ? longSide : onScreen);
    const within = circle();
    const picture = render(map, {
      area,
      size: [wide, tall],
      hidden: hiddenLayers(state.hidden),
      legends: false,
      css: await fontCss(),
      credit: words.EXPORT_CREDIT,
      ...(within && { within }),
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

  const open = make("button", { type: "button", id: "open" }, words.OPEN_PANEL);
  open.onclick = () => toggle(true);
  const panel = new Panel(stations, {
    station: (station) => {
      if (station) change({ station });
      else change({}, ["station", "within"]);
      goToStation();
    },
    within: (within) => {
      if (within) change({ within });
      else change({}, ["within"]);
      goToStation();
    },
    hidden: (hidden: ReadonlySet<SwitchId>) => change({ hidden }),
    save,
    close: () => toggle(false),
  });
  const cover = () => {
    const { width, height } = panel.element.getBoundingClientRect(); // 0 when it's hidden
    viewer.cover(WIDE.matches ? width : 0, WIDE.matches ? 0 : height);
  };
  const toggle = (show: boolean, focus = true) => {
    panel.element.hidden = !show;
    open.hidden = show;
    main.classList.toggle("with-panel", show);
    cover();
    if (!focus) return;
    if (show) panel.focus();
    else open.focus();
  };

  const controls = make(
    "div",
    { className: "controls" },
    iconButton("+", words.ZOOM_IN, () => viewer.zoom(2)),
    iconButton("−", words.ZOOM_OUT, () => viewer.zoom(0.5)),
    iconButton("⤢", words.WHOLE_LINE, () => viewer.show(viewer.whole)),
  );
  const credit = make(
    "a",
    { className: "credit", href: "https://www.openstreetmap.org/copyright" },
    words.SOURCE_OSM,
  );
  box.append(tooltip.element);
  main.append(open, panel.element, bar, credit, controls);
  toggle(WIDE.matches, false);
  WIDE.addEventListener("change", () => cover());

  const follow = (smooth: boolean) => {
    state = fromHash(location.hash, stations);
    const { view } = state; // which `change` replaces with the one on screen
    change({});
    if (view) viewer.show(view, smooth);
    else if (state.station) goToStation(smooth);
    else viewer.show(viewer.whole, smooth);
  };
  window.addEventListener("hashchange", () => {
    follow(true);
  });
  window.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (!tooltip.element.hidden) tooltip.hide();
    else if (!panel.element.hidden) toggle(false);
  });
  follow(false);
}

async function main(): Promise<void> {
  const page = make("main");
  const box = make("div", {
    id: "map",
    tabIndex: 0,
    role: "application",
    aria: { label: words.MAP_LABEL, description: words.MAP_KEYS },
  });
  const status = make("p", { id: "loading", role: "status" }, words.LOADING);
  page.append(box, status);
  document.body.append(page);
  try {
    const found = await fetch("map.json");
    if (!found.ok) throw new Error(`map.json: ${found.status}`);
    const map: MapData = await found.json();
    start(map, box, page);
    status.remove();
  } catch (error) {
    status.textContent = words.LOAD_FAILED;
    throw error;
  }
}

void main();
