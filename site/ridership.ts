/** The charts and tables of what the DEIS forecasts for a station or an entrance, in the panel. */

import type { Forecasts, Load, Peak, Studied, Way, Year } from "../map/mapdata.ts";
import { PEAKS, YEARS } from "../map/mapdata.ts";
import { bullets } from "./bullets.ts";
import { chart, count, crowd, fullMark, group, legend, NONE, row } from "./charts.ts";
import { cite, sources } from "./cite.ts";
import { LIRR_SOURCE, NO_LIRR_FORECASTS, TRANSIT, WEEKDAY_SOURCE } from "./documents.ts";
import { button, make } from "./dom.ts";
import {
  beside,
  busesNear,
  byRoute,
  type Change,
  type Chosen,
  changesAt,
  fullness,
  loadsOf,
  mostRiders,
  pagesOf,
  type Subject,
  toggled,
  trainsAt,
  type When,
  whensOf,
} from "./forecasts.ts";
import * as words from "./strings.ts";

type Cell = string | Node;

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

function pageLinks(pages: readonly number[]): HTMLElement {
  const links = pages.flatMap((page, i) => [
    i ? ", " : "",
    cite({ document: TRANSIT, page }, `${page}`),
  ]);
  return make("p", { className: "note" }, words.PAGES(pages.length), ...links);
}

/** A name, with something smaller under it. */
const named = (name: Cell, more = "") =>
  make("span", {}, name, ...(more ? [make("small", {}, more)] : []));

/** One part of what's shown: a chart, and the numbers in it as tables. */
interface Part {
  chart: HTMLElement[];
  numbers: HTMLElement[];
}

/** The same tables for each year and rush hour that's chosen, and the pages that they're from. */
function numbers(
  title: string,
  chosen: Chosen,
  pages: readonly number[],
  tableOf: (label: string, when: When) => HTMLElement,
): HTMLElement[] {
  const tables = whensOf(chosen).flatMap((when) => {
    const label = `${title}, ${words.WHEN(when.year, when.peak)}`;
    return [make("h4", {}, label), tableOf(label, when)];
  });
  return [...tables, pageLinks(pages)];
}

/** What's in a group for each year and rush hour, which only need names if there are many. */
const eachWhen = (chosen: Chosen, draw: (when: When) => HTMLElement[]): HTMLElement[] => {
  const whens = whensOf(chosen);
  return whens.flatMap((when) => [
    ...(whens.length > 1
      ? [make("p", { className: "when" }, words.WHEN(when.year, when.peak))]
      : []),
    ...draw(when),
  ]);
};

function transfers(changes: readonly Change[], chosen: Chosen, names: boolean): Part {
  const both = changes.flatMap(({ north, south }) => [north ?? [], south ?? []].flat());
  const most = Math.max(
    0,
    ...both.flatMap(({ riders }) => Object.values(riders).flatMap((year) => Object.values(year))),
  );
  const groups = changes.map(({ studied, routes, north, south }) =>
    group(
      [bullets(routes), ...(names ? [" ", studied.name] : [])],
      eachWhen(chosen, ({ year, peak }) =>
        [
          [words.DIRECTIONS.N, north?.riders[year]?.[peak]] as const,
          [words.DIRECTIONS.S, south?.riders[year]?.[peak]] as const,
        ].map(([direction, riders]) =>
          row(direction, [{ value: riders, text: count(riders), kind: "with" }], most),
        ),
      ),
    ),
  );
  const tableOf = (label: string, { year, peak }: When) =>
    table(
      label,
      [words.DIRECTIONS.N, words.DIRECTIONS.S],
      changes.map(({ studied, routes, north, south }) => [
        named(bullets(routes), names ? studied.name : ""),
        count(north?.riders[year]?.[peak]),
        count(south?.riders[year]?.[peak]),
      ]),
    );
  return {
    chart: [
      make("h3", {}, words.TRANSFERS),
      note(words.TRANSFERS_NOTE),
      chart(words.TRANSFERS, groups),
    ],
    numbers: numbers(words.TRANSFERS, chosen, pagesOf(both, chosen.years), tableOf),
  };
}

const wayName = ({ code, leads, kind }: Way) =>
  named(words.WAY(kind, code), leads && words.LEADS(leads));

function crowding(title: string, ways: readonly Way[], chosen: Chosen): Part {
  const usesAt = ({ today, without, built }: Way, { year, peak }: When) => [
    [words.TODAY, today?.[peak]] as const,
    [words.WITHOUT, without[year]?.[peak]] as const,
    [words.WITH, built[year]?.[peak]] as const,
  ];
  // The same for every year and rush hour, so that bars can be compared as those change.
  const every = whensOf({ years: YEARS, peaks: PEAKS });
  const ratios = ways.flatMap((way) =>
    every.flatMap((when) => usesAt(way, when).map(([, use]) => use?.ratio ?? 0)),
  );
  const most = Math.max(1.1, ...ratios);
  const groups = ways.map((way) =>
    group(
      [wayName(way)],
      eachWhen(chosen, (when) => usesAt(way, when).map(([name, use]) => crowd(name, use, most))),
    ),
  );
  const tableOf = (label: string, when: When) =>
    table(
      label,
      [words.TODAY, words.WITHOUT, words.WITH],
      ways.map((way) => {
        const cells = usesAt(way, when).map(([, use]) => {
          if (!use) return NONE;
          const people = words.IN_AND_OUT(count(use.ins), count(use.outs));
          const cell = named(fullness(use), people);
          if (use.ratio > 1) cell.className = "over";
          return cell;
        });
        return [wayName(way), ...cells];
      }),
    );
  return {
    chart: [make("h3", {}, title), chart(title, groups, fullMark(most))],
    numbers: numbers(title, chosen, pagesOf(ways, chosen.years), tableOf),
  };
}

function loads(
  title: string,
  about: string,
  rows: readonly Load[],
  chosen: Chosen,
  symbol: (route: string) => Cell = (route) => route,
): Part {
  const most = mostRiders(rows);
  const groups = byRoute(rows).map((directions) =>
    group(
      [symbol(directions[0]?.route ?? "")],
      eachWhen(chosen, ({ year, peak }) =>
        directions.map(({ direction, riders }) => {
          const [without, built] = riders[year]?.[peak] ?? [];
          return row(
            words.DIRECTIONS[direction],
            [
              { value: without, text: count(without), kind: "without" },
              { value: built, text: count(built), kind: "with" },
            ],
            most,
          );
        }),
      ),
    ),
  );
  const tableOf = (label: string, { year, peak }: When) =>
    table(
      label,
      [words.WITHOUT, words.WITH],
      rows.map(({ route, direction, riders }) => {
        const [without, built] = riders[year]?.[peak] ?? [];
        return [named(symbol(route), words.DIRECTIONS[direction]), count(without), count(built)];
      }),
    );
  const swapped = chosen.years.includes("2050") && rows.some(({ route }) => route === "Q35");
  return {
    chart: [
      make("h3", {}, title),
      note(about),
      chart(title, groups, legend()),
      ...(swapped ? [note(words.Q35_NOTE)] : []),
    ],
    numbers: numbers(title, chosen, pagesOf(rows, chosen.years), tableOf),
  };
}

/** Only words, with no numbers of their own. */
const only = (text: string): Part => ({ chart: [note(text)], numbers: [] });

/** The bus routes with the most riders first. */
const busiest = (rows: readonly Load[]): Load[] =>
  byRoute(rows)
    .sort((a, b) => mostRiders(b) - mostRiders(a))
    .flat();

function ofIbx(all: Forecasts, name: string, chosen: Chosen): Part[] {
  const changes = changesAt(beside(all, name));
  const buses = busiest(busesNear(all, name));
  return [
    changes.length ? transfers(changes, chosen, true) : only(words.NO_FORECASTS),
    ...(buses.length ? [loads(words.BUSES, words.BUSES_NOTE, buses, chosen)] : []),
  ];
}

const ofBuses = ({ buses }: Forecasts, routes: readonly string[], chosen: Chosen): Part[] => [
  loads(words.STREET_BUSES, words.STREET_BUSES_NOTE, busiest(loadsOf(buses, routes)), chosen),
];

const ofEntrance = (way: Way, certain: boolean, chosen: Chosen): Part[] => [
  crowding(words.THIS_ENTRANCE, [way], chosen),
  ...(certain ? [] : [only(words.LIKELY_ENTRANCE)]),
  only(words.CROWDING_NOTE),
];

function ofSubway(all: Forecasts, studied: Studied, chosen: Chosen): Part[] {
  const { ways } = studied;
  const trains = trainsAt(all, studied);
  return [
    { chart: [note(words.WEEKDAY(studied.weekday)), sources([WEEKDAY_SOURCE])], numbers: [] },
    transfers(changesAt([studied]), chosen, false),
    ...(ways.length
      ? [
          crowding(words.CROWDING, ways, chosen),
          only(words.CROWDING_NOTE),
          only(words.CROWDING_CODES),
        ]
      : []),
    ...(trains.length
      ? [loads(words.TRAINS, words.TRAINS_NOTE, trains, chosen, (route) => bullets([route]))]
      : []),
  ];
}

const ofLirr = (riders: number): Part[] => [
  { chart: [note(words.LIRR_TOTAL(riders)), sources([LIRR_SOURCE])], numbers: [] },
  only(words.LIRR_TOTAL_NOTE),
  { chart: [note(words.LIRR_NO_FORECAST), sources([NO_LIRR_FORECASTS])], numbers: [] },
];

export class Ridership {
  readonly element = make("div", { id: "ridership" });
  #chosen: Chosen = { years: ["2035"], peaks: ["am"] };
  #open = false; // whether the tables show
  #shown: { all: Forecasts; subject: Subject } | undefined;

  constructor(private readonly chose: (chosen: Chosen) => void) {
    this.clear();
  }

  show(all: Forecasts, subject: Subject): void {
    this.#shown = { all, subject };
    this.#draw();
  }

  /** Shows what to do to see charts, or why there aren't any. */
  clear(text = words.CLICK_HINT): void {
    this.#shown = undefined;
    this.element.replaceChildren(note(text));
  }

  #draw(): void {
    if (!this.#shown) return;
    const { all, subject } = this.#shown;
    const parts =
      subject.kind === "ibx"
        ? ofIbx(all, subject.name, this.#chosen)
        : subject.kind === "entrance"
          ? ofEntrance(subject.way, subject.certain, this.#chosen)
          : subject.kind === "buses"
            ? ofBuses(all, subject.routes, this.#chosen)
            : subject.kind === "lirr"
              ? ofLirr(subject.riders)
              : ofSubway(all, subject.studied, this.#chosen);
    const title =
      subject.kind === "ibx"
        ? [words.IBX_STATION(subject.name)]
        : subject.kind === "buses" || subject.kind === "lirr"
          ? [subject.name]
          : [`${subject.name} `, bullets(subject.studied.routes)];
    this.element.replaceChildren(
      make("h2", {}, ...title),
      ...(subject.kind === "lirr" ? [] : [this.#choices()]), // which has no years to choose
      ...parts.flatMap(({ chart }) => chart),
    );
    const tables = parts.flatMap((part) => part.numbers);
    if (tables.length) this.element.append(this.#numbers(tables));
  }

  /** The tables, which stay open or closed as other things are chosen. */
  #numbers(tables: readonly HTMLElement[]): HTMLElement {
    const all = make(
      "details",
      { className: "numbers" },
      make("summary", {}, words.SHOW_NUMBERS),
      ...tables,
    );
    all.open = this.#open;
    all.addEventListener("toggle", () => {
      this.#open = all.open;
    });
    return all;
  }

  #choices(): HTMLElement {
    const pick = <Value extends Year | Peak>(
      name: string,
      values: readonly Value[],
      on: readonly Value[],
      text: (value: Value) => string,
      choose: (on: readonly Value[]) => Chosen,
    ) => {
      const buttons = values.map((value) => {
        const each = button(text(value), () => {
          this.#chosen = choose(toggled(values, on, value));
          this.chose(this.#chosen);
          this.#draw();
          // The one that was pressed is gone, as they're all made again.
          const selector = `[data-value="${value}"]`;
          this.element.querySelector<HTMLElement>(selector)?.focus({ preventScroll: true });
        });
        each.dataset.value = value;
        each.setAttribute("aria-pressed", String(on.includes(value)));
        return each;
      });
      return make(
        "div",
        { className: "choice many", role: "group", aria: { label: name } },
        ...buttons,
      );
    };
    const { years, peaks } = this.#chosen;
    return make(
      "div",
      { className: "row" },
      pick(
        words.YEAR,
        YEARS,
        years,
        (value) => value,
        (on) => ({ years: on, peaks }),
      ),
      pick(
        words.PEAK,
        PEAKS,
        peaks,
        (value) => words.PEAKS[value],
        (on) => ({ years, peaks: on }),
      ),
    );
  }
}
