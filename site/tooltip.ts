/** Shows what's on the map under the pointer. */

import type { Point } from "../map/mapdata.ts";
import { make } from "./dom.ts";

const GAP = 14;

/** Points to look for hover text at, nearest first, within `reach` pixels: thin lines are hard to hit. */
export function near([x, y]: Point, reach: number): Point[] {
  const tries: Point[] = [[x, y]];
  for (const far of [reach / 2, reach]) {
    for (let i = 0; i < 8; i++) {
      tries.push([x + far * Math.cos((i * Math.PI) / 4), y + far * Math.sin((i * Math.PI) / 4)]);
    }
  }
  return tries;
}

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
