/** Shows what's on the map under the pointer. */

import type { Point } from "../map/mapdata.ts";
import { make } from "./dom.ts";

const GAP = 14;

export class Tooltip {
  readonly element = make("div", { id: "tooltip", hidden: true, role: "status" });

  constructor(private readonly box: HTMLElement) {}

  show(text: string, [x, y]: Point): void {
    const { element } = this;
    if (element.textContent !== text) element.textContent = text;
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
