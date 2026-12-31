type Child = Node | string;
type Props<Tag extends keyof HTMLElementTagNameMap> = Partial<
  Omit<HTMLElementTagNameMap[Tag], "style">
> & { aria?: Readonly<Record<string, string>> };

/** Makes an element with these properties, `aria-` attributes, and contents. */
export function make<Tag extends keyof HTMLElementTagNameMap>(
  tag: Tag,
  { aria = {}, ...props }: Props<Tag> = {},
  ...children: Child[]
): HTMLElementTagNameMap[Tag] {
  const element = document.createElement(tag);
  Object.assign(element, props);
  for (const [name, value] of Object.entries(aria)) element.setAttribute(`aria-${name}`, value);
  element.append(...children);
  return element;
}

export const button = (text: string, onclick: () => void, className = ""): HTMLButtonElement =>
  make("button", { type: "button", className, onclick }, text);

const ICONS = {
  stations:
    "M8 19l-2 3m10-3 2 3M5 12h14M8 2h8q3 0 3 3v11q0 3-3 3H8q-3 0-3-3V5q0-3 3-3ZM5 6h14M9 15.5h.1m5.9 0h.1",
  layers: "m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5",
  save: "M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4",
  about: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5m0-9v.3",
  close: "m6 6 12 12M6 18 18 6",
  left: "m15 6-6 6 6 6",
  right: "m9 6 6 6-6 6",
  plus: "M5 12h14M12 5v14",
  minus: "M5 12h14",
  fit: "M9 4H5a1 1 0 0 0-1 1v4m11-5h4a1 1 0 0 1 1 1v4M4 15v4a1 1 0 0 0 1 1h4m6 0h4a1 1 0 0 0 1-1v-4",
  menu: "M3 6h18M3 12h18M3 18h18",
};

export type Icon = keyof typeof ICONS;

export function icon(name: Icon): SVGSVGElement {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.classList.add("glyph");
  const path = document.createElementNS(svg.namespaceURI, "path");
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}

export const link = (text: string, href: string) => make("a", { href }, text);

/** A button with a symbol for a face, and words for screen readers and a tooltip. */
export const iconButton = (symbol: Icon, words: string, onclick: () => void): HTMLButtonElement =>
  make(
    "button",
    { type: "button", className: "icon", title: words, onclick, aria: { label: words } },
    icon(symbol),
  );

export function options(
  select: HTMLSelectElement,
  entries: readonly (readonly [string, string])[],
) {
  select.replaceChildren(...entries.map(([value, text]) => make("option", { value }, text)));
}
