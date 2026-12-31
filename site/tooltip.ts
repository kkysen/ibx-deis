/** Shows what's on the map under the pointer. */

import type { Point } from "../map/mapdata.ts";
import { bullets } from "./bullets.ts";
import { button, make } from "./dom.ts";
import * as words from "./strings.ts";

const GAP = 14;

export interface Extras {
  routes?: readonly string[]; // whose bullets to show
  /** If there are forecasts that don't show: what a button for them does, or only that a click would. */
  forecasts?: "click" | (() => void) | undefined;
}

/** A button, whose presses aren't also the map's. */
function opener(open: () => void): HTMLButtonElement {
  const made = button(words.SEE_FORECASTS, open);
  made.className = "opener";
  for (const kind of ["pointerdown", "pointerup", "click"] as const) {
    made.addEventListener(kind, (event) => event.stopPropagation());
  }
  made.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") event.stopPropagation();
  });
  return made;
}

export class Tooltip {
  readonly element = make("div", { id: "tooltip", hidden: true, role: "status" });

  #shown = "";

  constructor(private readonly box: HTMLElement) {}

  show(text: string, [x, y]: Point, { routes = [], forecasts }: Extras = {}): void {
    const { element } = this;
    const now = JSON.stringify([text, routes, typeof forecasts]);
    if (now !== this.#shown) {
      this.#shown = now;
      element.replaceChildren(
        make("span", {}, text),
        ...(routes.length ? [bullets(routes)] : []),
        ...(forecasts === "click" ? [make("small", {}, words.CLICK_FOR_FORECASTS)] : []),
        ...(typeof forecasts === "function" ? [opener(forecasts)] : []),
      );
    }
    element.hidden = false;
    const { offsetWidth: w, offsetHeight: h } = element;
    const right = x + GAP + w < this.box.clientWidth - 8;
    const below = y + GAP + h < this.box.clientHeight - 8;
    const at = [right ? x + GAP : x - GAP - w, below ? y + GAP : y - GAP - h];
    element.style.transform = `translate(${at.map((n) => Math.round(Math.max(8, n))).join("px, ")}px)`;
  }

  hide(): void {
    this.element.hidden = true;
  }
}
