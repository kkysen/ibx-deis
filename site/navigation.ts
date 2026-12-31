/** The map's side panel on a wide screen and bottom sheet on a phone. */

import { icon, iconButton, make } from "./dom.ts";
import * as words from "./strings.ts";

export const SIDE = matchMedia("(min-width: 48rem), (min-width: 34rem) and (max-height: 32rem)");
/** A phone on its side isn't. */
const ROOMY = matchMedia("(min-height: 32rem)");

const SECTIONS = [
  ["stations", words.STATIONS],
  ["layers", words.LAYERS],
  ["save", words.SAVE],
  ["about", words.ABOUT],
] as const;
type Section = (typeof SECTIONS)[number][0];

export class Navigation {
  readonly element = make("aside", { id: "panel" });
  readonly #brand = make("header", { className: "brand" });
  readonly #tabs = make("nav", { aria: { label: words.SECTIONS } });
  readonly #handle = make("button", { type: "button", className: "handle" });
  readonly #dismiss = iconButton("close", words.CLOSE_PANEL, () => this.close());
  readonly #collapse = iconButton("left", words.HIDE_PANEL, () => this.close());
  readonly #open = iconButton("menu", words.SHOW_PANEL, () => this.show(this.#current));
  readonly #buttons = new Map<Section, HTMLButtonElement>();
  #current: Section = "stations";
  #expanded = false;

  constructor(private readonly sections: Record<Section, HTMLElement>) {
    this.#open.id = "open";
    this.#open.setAttribute("aria-controls", "panel");
    const header = this.#brand;
    header.append(
      make("img", { src: "icon.svg", alt: "", width: 36, height: 36 }),
      make("div", {}, make("h1", {}, words.TITLE), make("p", {}, words.AUTHOR)),
    );
    const version = document.querySelector(".version");
    if (version) header.append(version);
    header.append(this.#collapse);
    this.#handle.onclick = () => this.#expand(!this.#expanded);
    this.#drag();
    this.element.append(make("div", { className: "grip" }, this.#handle, this.#dismiss));
    for (const [id, text] of SECTIONS) {
      const section = sections[id];
      section.id = `section-${id}`;
      section.setAttribute("aria-label", text);
      const tab = make(
        "button",
        {
          type: "button",
          aria: { controls: section.id },
          onclick: () => {
            if (id === this.#current && !this.element.hidden && !SIDE.matches) this.close();
            else this.show(id);
          },
        },
        icon(id),
        make("span", {}, text),
      );
      this.#buttons.set(id, tab);
      this.#tabs.append(tab);
      this.element.append(section);
    }
    this.parts = [this.#tabs, this.element, this.#open];
    SIDE.addEventListener("change", () => this.adapt());
  }

  readonly parts: HTMLElement[];

  /** Fits the screen: a phone keeps its map clear until a tab is asked for, and has the title in About. */
  adapt(): void {
    this.#expand(false);
    if (SIDE.matches) this.element.before(this.#brand);
    else this.sections.about.prepend(this.#brand);
    if (SIDE.matches && ROOMY.matches) this.show(this.#current);
    else this.close(false);
  }

  show(id: Section): void {
    this.#current = id;
    this.#open.hidden = true;
    this.element.hidden = false;
    this.element.setAttribute("aria-label", this.sections[id].getAttribute("aria-label") ?? "");
    for (const [key, tab] of this.#buttons) {
      this.sections[key].hidden = id !== key;
      tab.setAttribute("aria-expanded", String(id === key));
    }
  }

  close(focus = true): void {
    const tab = this.#buttons.get(this.#current);
    tab?.setAttribute("aria-expanded", "false");
    this.#expand(false);
    this.element.hidden = true;
    this.#open.hidden = !SIDE.matches;
    if (focus) (SIDE.matches ? this.#open : tab)?.focus({ preventScroll: true });
  }

  #expand(expanded: boolean): void {
    this.#expanded = expanded;
    this.element.classList.toggle("expanded", expanded);
    this.#handle.setAttribute("aria-label", expanded ? words.MINIMIZE_PANEL : words.EXPAND_PANEL);
    this.#handle.setAttribute("aria-expanded", String(expanded));
  }

  #drag(): void {
    const handle = this.#handle;
    let start = 0;
    handle.onpointerdown = (event) => {
      start = event.clientY;
      handle.setPointerCapture(event.pointerId);
    };
    handle.onpointerup = (event) => {
      const delta = event.clientY - start;
      if (Math.abs(delta) < 12) return;
      // A swipe also fires a click on release.
      handle.addEventListener("click", (click) => click.stopImmediatePropagation(), {
        capture: true,
        once: true,
      });
      if (delta < 0) this.#expand(true);
      else if (this.#expanded && delta < this.element.clientHeight / 2) this.#expand(false);
      else this.close();
    };
  }
}
