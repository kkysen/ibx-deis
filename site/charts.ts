/** Bar charts for the panel. Every bar has its number beside it, so the bars are hidden from screen readers. */

import type { Use } from "../map/mapdata.ts";
import { make } from "./dom.ts";
import { fullness } from "./forecasts.ts";
import * as words from "./strings.ts";

export const NONE = "–";
export const count = (riders: number | undefined): string =>
  riders?.toLocaleString("en-US") ?? NONE;

interface Bar {
  value: number | undefined;
  text: string;
  kind: "without" | "with"; // the IBX
}

const share = (value: number, most: number): string => `${most ? (100 * value) / most : 0}%`;

function track(value: number, most: number, kind: string): HTMLElement {
  const bar = make("span", { className: `bar ${kind}` });
  bar.style.width = share(value, most);
  return make("span", { className: "track", aria: { hidden: "true" } }, bar);
}

/** Groups of bars that are all to one scale, under what explains them. */
export const chart = (title: string, groups: readonly HTMLElement[], ...above: HTMLElement[]) =>
  make("div", { className: "chart", role: "figure", aria: { label: title } }, ...above, ...groups);

export const group = (name: readonly (string | Node)[], rows: readonly HTMLElement[]) =>
  make("div", { className: "rated" }, make("h4", {}, ...name), ...rows);

/** A name, and then its bars on top of each other. */
export const row = (name: string, bars: readonly Bar[], most: number): HTMLElement =>
  make(
    "div",
    { className: "bars" },
    make("span", { className: "name" }, name),
    make(
      "span",
      {},
      ...bars.map(({ value = 0, text, kind }) =>
        make("span", { className: "line" }, track(value, most, kind), make("span", {}, text)),
      ),
    ),
  );

/** Which color is which, for charts with bars both without the IBX and with it. */
export const legend = (): HTMLElement =>
  make(
    "p",
    { className: "legend" },
    make("span", { className: "bar without" }),
    words.WITHOUT,
    make("span", { className: "bar with" }),
    words.WITH,
  );

/** The name of the line that marks how much each stair or row of turnstiles is designed for. */
export function fullMark(most: number): HTMLElement {
  const mark = make("span", { className: "full-mark" }, words.FULL);
  mark.style.left = share(1, most);
  return make("p", { className: "full", aria: { hidden: "true" } }, mark);
}

/** How crowded one stair or row of turnstiles is, with the people who make it so. */
export function crowd(name: string, use: Use | undefined, most: number): HTMLElement {
  const people = use ? words.IN_AND_OUT(count(use.ins), count(use.outs)) : "";
  const around = track(use?.ratio ?? 0, most, `grade-${use?.grade ?? "none"}`);
  const mark = make("span", { className: "mark" });
  mark.style.left = share(1, most);
  around.append(mark);
  return make(
    "div",
    { className: "crowd" },
    make("span", { className: "name" }, name),
    make("span", { className: "people" }, people),
    make("strong", {}, use ? fullness(use) : NONE),
    around,
  );
}
