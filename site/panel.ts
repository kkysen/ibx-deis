/** The panel: stations, layers, saving, and credits. */

import { DECK_PATTERN, type GroupId, SWITCHES, type SwitchId, symbolSize } from "../map/layers.ts";
import type { Station } from "../map/mapdata.ts";
import { cite, sources } from "./cite.ts";
import { GROUP_SOURCES, LAYER_SOURCES, STUDY } from "./documents.ts";
import { button, iconButton, link, make, options } from "./dom.ts";
import type { Chosen } from "./forecasts.ts";
import { Navigation, type Section } from "./navigation.ts";
import { Ridership } from "./ridership.ts";
import * as words from "./strings.ts";
import { HIDDEN_AT_FIRST, isOption, OPTIONS, type Option, type State, slug } from "./view.ts";

export type Format = "svg" | "png";

export interface Actions {
  station: (station: string | undefined) => void;
  sheet: (only: boolean) => void;
  hidden: (hidden: ReadonlySet<SwitchId>) => void;
  simple: (simple: boolean) => void;
  save: (format: Format, longSide: number) => Promise<string>;
  opened: (section: Section) => void;
  changed: () => void; // another section shows, or none does
  when: (chosen: Chosen) => void;
}

const GROUPS = Object.keys(words.GROUPS) as GroupId[];
const LONG_SIDES = [2000, 4000, 8000];
const REPO = "https://github.com/kkysen/ibx-deis";
const IBX = "https://ibx.mta.info/";
const DEIS = "https://ibx.mta.info/deis/";
const ZONES = "https://edc.nyc/industry/industrial-and-manufacturing";
const BRIDGES = "https://data.cityofnewyork.us/d/r9cu-9r7b";
const MAPPLUTO =
  "https://www.nyc.gov/content/planning/pages/resources/datasets/mappluto-pluto-change";

const heading = (text: string) => make("h2", {}, text);

function legendSymbol(symbol: string, [width, height]: readonly [number, number]): HTMLElement {
  const holder = make("span", { className: "symbol", aria: { hidden: "true" } });
  if (!symbol) holder.classList.add("blank");
  const defs = symbol.includes("url(#deck)") ? `<defs>${DECK_PATTERN}</defs>` : "";
  holder.innerHTML = `<svg viewBox="${-width / 2} ${-height / 2} ${width} ${height}">${defs}${symbol}</svg>`;
  return holder;
}

export class Panel {
  readonly navigation: Navigation;
  readonly ridership: Ridership;
  readonly #station = make("select", { id: "station" });
  readonly #only = make("input", { type: "checkbox", id: "only" });
  readonly #simple = make("input", { type: "checkbox", id: "simple" });
  readonly #size = make("select", { id: "png-size" });
  readonly #status = make("p", { className: "status", role: "status" });
  readonly #boxes = new Map<SwitchId, HTMLInputElement>();
  readonly #groups = new Map<GroupId, HTMLInputElement>();
  readonly #options = new Map<Option, HTMLButtonElement>();
  #option: Option = "option-1"; // the one that shows, or that did before both were hidden
  #hidden: ReadonlySet<SwitchId> = HIDDEN_AT_FIRST;

  constructor(
    private readonly stations: readonly Station[],
    private readonly actions: Actions,
  ) {
    this.ridership = new Ridership(this.actions.when);
    this.navigation = new Navigation(
      {
        stations: this.#stationPart(),
        layers: this.#layerPart(),
        save: this.#savePart(),
        about: this.#aboutPart(),
      },
      this.actions.opened,
      this.actions.changed,
    );
  }

  update({ station, sheet, hidden, detailed }: State): void {
    this.#simple.checked = !detailed;
    this.#station.value = station ?? "";
    this.#only.checked = sheet === true;
    this.#only.disabled = station === undefined;
    this.#hidden = hidden;
    for (const [id, box] of this.#boxes) box.checked = !hidden.has(id);
    this.#option = OPTIONS.find((id) => !hidden.has(id)) ?? this.#option;
    for (const [id, each] of this.#options) {
      each.setAttribute("aria-pressed", String(!hidden.has(id)));
    }
    for (const [group, box] of this.#groups) {
      const shown = this.#switches(group).filter((id) => !hidden.has(id)).length;
      box.checked = shown > 0;
      const most = this.#switches(group).length - (group === "abatement" ? OPTIONS.length - 1 : 0);
      box.indeterminate = shown > 0 && shown < most;
    }
  }

  /** Says how big each PNG would be. */
  sizes(sizeFor: (longSide: number) => readonly [number, number]): void {
    const chosen = this.#size.value || String(LONG_SIDES[1]);
    options(
      this.#size,
      LONG_SIDES.map((side) => [String(side), words.PIXELS(...sizeFor(side))] as const),
    );
    this.#size.value = chosen;
  }

  #switches(group: GroupId): SwitchId[] {
    return SWITCHES.filter((layer) => layer.group === group).map((layer) => layer.id);
  }

  #set(ids: readonly SwitchId[], show: boolean): void {
    const hidden = new Set(this.#hidden);
    for (const id of ids) {
      if (show) hidden.delete(id);
      else hidden.add(id);
    }
    if (OPTIONS.every((id) => !hidden.has(id))) {
      for (const id of OPTIONS) if (id !== this.#option) hidden.add(id);
    }
    this.actions.hidden(hidden);
  }

  /** Buttons for the noise abatement options, where pressing one takes the other's place. */
  #optionPart(): HTMLElement {
    const buttons = OPTIONS.map((id) => {
      const each = button(words.SWITCHES[id], () => {
        this.#option = id;
        this.#set([id], true);
      });
      each.value = id;
      this.#options.set(id, each);
      return each;
    });
    return make(
      "div",
      { className: "field" },
      make("span", {}, words.ABATEMENT_OPTION),
      make(
        "div",
        { className: "choice", role: "group", aria: { label: words.ABATEMENT_OPTION } },
        ...buttons,
      ),
    );
  }

  #stationPart(): HTMLElement {
    options(this.#station, [
      ["", words.CHOOSE_STATION],
      ...this.stations.map(
        ({ name, optional }) =>
          [slug(name), optional ? words.OPTIONAL_STATION(name) : name] as const,
      ),
    ]);
    this.#station.onchange = () => this.actions.station(this.#station.value || undefined);
    this.#only.onchange = () => this.actions.sheet(this.#only.checked);
    const step = (by: number) => {
      const at = this.stations.findIndex(({ name }) => slug(name) === this.#station.value);
      const first = by > 0 ? 0 : this.stations.length - 1;
      const next = this.stations[at < 0 ? first : at + by];
      if (next) this.actions.station(slug(next.name));
    };
    return make(
      "section",
      {},
      make("h2", {}, make("label", { htmlFor: "station" }, words.STATION)),
      make(
        "div",
        { className: "row" },
        iconButton("left", words.PREVIOUS_STATION, () => step(-1)),
        this.#station,
        iconButton("right", words.NEXT_STATION, () => step(1)),
      ),
      make("label", { className: "check" }, this.#only, words.ONLY_STATION),
      this.ridership.element,
    );
  }

  #layerPart(): HTMLElement {
    const every = SWITCHES.map((layer) => layer.id);
    this.#simple.onchange = () => this.actions.simple(this.#simple.checked);
    return make(
      "section",
      {},
      make(
        "div",
        { className: "row tools" },
        heading(words.LAYERS),
        button(words.ALL, () => this.#set(every, true)),
        button(words.NONE, () => this.#set(every, false)),
        button(words.RESET, () => this.actions.hidden(HIDDEN_AT_FIRST)),
      ),
      make("label", { className: "check" }, this.#simple, words.SIMPLE),
      ...GROUPS.map((group) => this.#group(group)),
    );
  }

  #group(group: GroupId): HTMLElement {
    const all = make("input", { type: "checkbox" });
    all.onchange = () => this.#set(this.#switches(group), all.checked);
    this.#groups.set(group, all);
    const listed = SWITCHES.filter(({ id }) => !isOption(id) && this.#switches(group).includes(id));
    const rows = listed.map((layer) => {
      const box = make("input", { type: "checkbox", value: layer.id });
      box.onchange = () => this.#set([layer.id], box.checked);
      this.#boxes.set(layer.id, box);
      const symbol = legendSymbol(layer.symbol, symbolSize(layer));
      const name = make("span", {}, words.SWITCHES[layer.id]);
      const from = LAYER_SOURCES[layer.id];
      return make(
        "li",
        {},
        make("label", { className: "check" }, symbol, name, box),
        ...(from ? [sources(from)] : []),
      );
    });
    const title = make("label", { className: "check" }, make("span", {}, words.GROUPS[group]), all);
    const from = GROUP_SOURCES[group];
    return make(
      "div",
      { className: "group", role: "group", aria: { label: words.GROUPS[group] } },
      make("h3", {}, title),
      ...(from ? [sources(from)] : []),
      ...(group === "abatement" ? [this.#optionPart()] : []),
      make("ul", {}, ...rows),
    );
  }

  #savePart(): HTMLElement {
    const save = (text: string, format: Format) => {
      const press = button(text, async () => {
        press.disabled = true;
        this.#status.textContent = words.SAVING;
        this.#status.textContent = await this.actions
          .save(format, Number(this.#size.value))
          .catch(() => words.SAVE_FAILED);
        press.disabled = false;
      });
      return press;
    };
    return make(
      "section",
      {},
      heading(words.SAVE),
      make("p", {}, words.SAVE_VIEW),
      make(
        "div",
        { className: "field" },
        make("label", { htmlFor: "png-size" }, words.PNG_SIZE),
        this.#size,
      ),
      make("div", { className: "row" }, save(words.SAVE_PNG, "png"), save(words.SAVE_SVG, "svg")),
      this.#status,
      make("p", {}, words.FULL_MAP),
      make(
        "ul",
        { className: "links" },
        make("li", {}, link(words.FULL_SVG, "ibx-map.svg")),
        make("li", {}, link(words.FULL_PNG, "ibx-map.png")),
      ),
    );
  }

  #aboutPart(): HTMLElement {
    return make(
      "section",
      {},
      heading(words.ABOUT),
      make(
        "p",
        {},
        words.SUMMARY.before,
        link(words.SUMMARY.ibx, IBX),
        words.SUMMARY.between,
        link(words.SUMMARY.deis, DEIS),
        words.SUMMARY.after,
      ),
      make("p", {}, words.UNOFFICIAL),
      make(
        "ul",
        { className: "links" },
        make("li", {}, link(words.CODE, REPO)),
        make("li", {}, link(words.DATA, `${REPO}#data`)),
      ),
      make("h3", {}, words.SOURCES),
      make(
        "ul",
        { className: "links" },
        make(
          "li",
          {},
          words.SOURCE_MTA.before,
          link(words.SOURCE_MTA.deis, DEIS),
          words.SOURCE_MTA.between,
          cite({ document: STUDY }, words.SOURCE_MTA.pel),
        ),
        make("li", {}, link(words.SOURCE_OSM, "https://www.openstreetmap.org/copyright")),
        make("li", {}, link(words.SOURCE_PLUTO, MAPPLUTO)),
        make("li", {}, link(words.SOURCE_BRIDGES, BRIDGES)),
        make("li", {}, link(words.SOURCE_EDC, ZONES)),
      ),
    );
  }
}
