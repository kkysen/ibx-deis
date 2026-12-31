/** The tables of what the DEIS forecasts for a station or an entrance, in the panel. */

import type { Forecasts, Load, Peak, Studied, Way, Year } from "../map/mapdata.ts";
import { PEAKS, YEARS } from "../map/mapdata.ts";
import { letterColor, routeColor } from "../map/render.ts";
import { button, make } from "./dom.ts";
import {
  beside,
  busesNear,
  type Change,
  changesAt,
  fullness,
  loadsOf,
  pagesOf,
  type Subject,
  trainsAt,
  type When,
} from "./forecasts.ts";
import * as words from "./strings.ts";

const APPENDIX = "https://www.mta.info/document/229956";
const NONE = "–";
type Cell = string | Node;

const count = (riders: number | undefined): string => riders?.toLocaleString("en-US") ?? NONE;
const note = (text: string) => make("p", { className: "note" }, text);

function table(
  title: string,
  columns: readonly string[],
  rows: readonly (readonly [name: Cell, ...values: Cell[]])[],
): HTMLTableElement {
  const heads = columns.map((name) => make("th", { scope: "col" }, name));
  return make(
    "table",
    { aria: { label: title } },
    make("thead", {}, make("tr", {}, make("td"), ...heads)),
    make(
      "tbody",
      {},
      ...rows.map(([name, ...values]) =>
        make(
          "tr",
          {},
          make("th", { scope: "row" }, name),
          ...values.map((each) => make("td", {}, each)),
        ),
      ),
    ),
  );
}

function sources(pages: readonly number[]): HTMLElement {
  const links = pages.flatMap((page, i) => [
    i ? ", " : "",
    make("a", { href: `${APPENDIX}#page=${page}`, target: "_blank", rel: "noreferrer" }, `${page}`),
  ]);
  return make("p", { className: "note" }, words.PAGES(pages.length), ...links);
}

/** A name, with something smaller under it. */
const named = (name: Cell, more = "") =>
  make("span", {}, name, ...(more ? [make("small", {}, more)] : []));

/** The subway's own symbols for some routes. */
function bullets(routes: readonly string[]): HTMLElement {
  const each = routes.map((route) => {
    const bullet = make("span", {}, route);
    bullet.style.background = routeColor(route);
    bullet.style.color = letterColor(route);
    return bullet;
  });
  return make("span", { className: "routes" }, ...each);
}

function transfers(changes: readonly Change[], { year, peak }: When, names: boolean) {
  const rows = changes.map(
    ({ studied, routes, north, south }) =>
      [
        named(bullets(routes), names ? studied.name : ""),
        count(north?.riders[year]?.[peak]),
        count(south?.riders[year]?.[peak]),
      ] as const,
  );
  const both = changes.flatMap(({ north, south }) => [north ?? [], south ?? []].flat());
  return [
    make("h3", {}, words.TRANSFERS),
    note(words.TRANSFERS_NOTE),
    table(words.TRANSFERS, [words.DIRECTIONS.N, words.DIRECTIONS.S], rows),
    sources(pagesOf(both, year)),
  ];
}

function crowding(title: string, ways: readonly Way[], { year, peak }: When): HTMLElement[] {
  const rows = ways.map(({ code, leads, kind, today, without, built }) => {
    const cells = [today?.[peak], without[year]?.[peak], built[year]?.[peak]].map((use) => {
      if (!use) return NONE;
      const cell = named(fullness(use), count(use.ins + use.outs));
      if (use.ratio > 1) cell.className = "over";
      return cell;
    });
    return [named(words.WAY(kind, code), leads && words.LEADS(leads)), ...cells] as const;
  });
  return [
    make("h3", {}, title),
    table(title, [words.TODAY, words.WITHOUT, words.WITH], rows),
    sources(pagesOf(ways, year)),
  ];
}

function loads(
  title: string,
  about: string,
  rows: readonly Load[],
  { year, peak }: When,
  symbol: (route: string) => Cell = (route) => route,
) {
  const cells = rows.map(({ route, direction, riders }) => {
    const [without, built] = riders[year]?.[peak] ?? [];
    return [
      named(symbol(route), words.DIRECTIONS[direction]),
      count(without),
      count(built),
    ] as const;
  });
  const swapped = year === "2050" && rows.some(({ route }) => route === "Q35");
  return [
    make("h3", {}, title),
    note(about),
    table(title, [words.WITHOUT, words.WITH], cells),
    ...(swapped ? [note(words.Q35_NOTE)] : []),
    sources(pagesOf(rows, year)),
  ];
}

function ofIbx(all: Forecasts, name: string, when: When): HTMLElement[] {
  const changes = changesAt(beside(all, name));
  const buses = busesNear(all, name);
  return [
    ...(changes.length ? transfers(changes, when, true) : [note(words.NO_FORECASTS)]),
    ...(buses.length ? loads(words.BUSES, words.BUSES_NOTE, buses, when) : []),
  ];
}

const ofBuses = ({ buses }: Forecasts, routes: readonly string[], when: When): HTMLElement[] =>
  loads(words.STREET_BUSES, words.STREET_BUSES_NOTE, loadsOf(buses, routes), when);

const ofEntrance = (way: Way, certain: boolean, when: When): HTMLElement[] => [
  ...crowding(words.THIS_ENTRANCE, [way], when),
  ...(certain ? [] : [note(words.LIKELY_ENTRANCE)]),
  note(words.CROWDING_NOTE),
];

function ofSubway(all: Forecasts, studied: Studied, when: When): HTMLElement[] {
  const { ways } = studied;
  const trains = trainsAt(all, studied);
  return [
    note(words.WEEKDAY(studied.weekday)),
    ...transfers(changesAt([studied]), when, false),
    ...(ways.length
      ? [
          ...crowding(words.CROWDING, ways, when),
          note(words.CROWDING_NOTE),
          note(words.CROWDING_CODES),
        ]
      : []),
    ...(trains.length
      ? loads(words.TRAINS, words.TRAINS_NOTE, trains, when, (route) => bullets([route]))
      : []),
  ];
}

export class Ridership {
  readonly element = make("div", { id: "ridership" });
  #when: When = { year: "2035", peak: "am" };
  #shown: { all: Forecasts; subject: Subject } | undefined;

  constructor(private readonly chose: (when: When) => void) {
    this.clear();
  }

  show(all: Forecasts, subject: Subject): void {
    this.#shown = { all, subject };
    this.#draw();
  }

  /** Shows what to do to see tables, or why there aren't any. */
  clear(text = words.CLICK_HINT): void {
    this.#shown = undefined;
    this.element.replaceChildren(note(text));
  }

  #draw(): void {
    if (!this.#shown) return;
    const { all, subject } = this.#shown;
    const parts =
      subject.kind === "ibx"
        ? ofIbx(all, subject.name, this.#when)
        : subject.kind === "entrance"
          ? ofEntrance(subject.way, subject.certain, this.#when)
          : subject.kind === "buses"
            ? ofBuses(all, subject.routes, this.#when)
            : ofSubway(all, subject.studied, this.#when);
    const title =
      subject.kind === "ibx"
        ? [words.IBX_STATION(subject.name)]
        : subject.kind === "buses"
          ? [subject.name]
          : [`${subject.name} `, bullets(subject.studied.routes)];
    this.element.replaceChildren(make("h2", {}, ...title), this.#choices(), ...parts);
  }

  #choices(): HTMLElement {
    const pick = <Value extends Year | Peak>(
      name: string,
      values: readonly Value[],
      now: Value,
      text: (value: Value) => string,
      choose: (value: Value) => When,
    ) => {
      const buttons = values.map((value) => {
        const each = button(text(value), () => {
          this.#when = choose(value);
          this.chose(this.#when);
          this.#draw();
          // The one that was pressed is gone, as they're all made again.
          const selector = `[data-value="${value}"]`;
          this.element.querySelector<HTMLElement>(selector)?.focus({ preventScroll: true });
        });
        each.dataset.value = value;
        each.setAttribute("aria-pressed", String(value === now));
        return each;
      });
      return make("div", { className: "choice", role: "group", aria: { label: name } }, ...buttons);
    };
    const { year, peak } = this.#when;
    return make(
      "div",
      { className: "row" },
      pick(
        words.YEAR,
        YEARS,
        year,
        (value) => value,
        (value) => ({ year: value, peak }),
      ),
      pick(
        words.PEAK,
        PEAKS,
        peak,
        (value) => words.PEAKS[value],
        (value) => ({ year, peak: value }),
      ),
    );
  }
}
