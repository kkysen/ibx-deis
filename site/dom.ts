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

/** A button with a symbol for a face, and words for screen readers and a tooltip. */
export const iconButton = (symbol: string, words: string, onclick: () => void): HTMLButtonElement =>
  make(
    "button",
    { type: "button", className: "icon", title: words, onclick, aria: { label: words } },
    symbol,
  );

export function options(
  select: HTMLSelectElement,
  entries: readonly (readonly [string, string])[],
) {
  select.replaceChildren(...entries.map(([value, text]) => make("option", { value }, text)));
}
