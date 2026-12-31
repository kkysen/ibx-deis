/** The subway's own symbols. */

import { letterColor, routeColor } from "../map/render.ts";
import { make } from "./dom.ts";

export function bullets(routes: readonly string[]): HTMLElement {
  const each = routes.map((route) => {
    const bullet = make("span", {}, route);
    bullet.style.background = routeColor(route);
    bullet.style.color = letterColor(route);
    return bullet;
  });
  return make("span", { className: "routes" }, ...each);
}
