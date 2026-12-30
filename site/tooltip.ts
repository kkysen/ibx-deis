/** Shows what's on the map under the pointer. */

import type { Point } from "../map/mapdata.ts";
import { make } from "./dom.ts";

const GAP = 14;

export class Tooltip {
  readonly element = make("div", { id: "tooltip", hidden: true, role: "status" });

  constructor(private readonly box: HTMLElement) {}

  /** The hover text nearest to a point, within `reach` pixels: thin lines are hard to hit. */
  find([x, y]: Point, reach: number): string | undefined {
    const { left, top } = this.box.getBoundingClientRect();
    const tries: Point[] = [[0, 0]];
    for (const far of [reach / 2, reach]) {
      for (let i = 0; i < 8; i++) {
        tries.push([far * Math.cos((i * Math.PI) / 4), far * Math.sin((i * Math.PI) / 4)]);
      }
    }
    for (const [dx, dy] of tries) {
      const hit = document.elementFromPoint(left + x + dx, top + y + dy);
      const titled = hit?.closest<SVGElement>("svg [data-title]");
      if (titled && this.box.contains(titled)) return titled.dataset.title;
    }
    return undefined;
  }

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
