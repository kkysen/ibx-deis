export type Attributes = Readonly<Record<string, string | number>>;

export interface Element {
  tag: string;
  attributes?: Attributes;
  title?: string | undefined; // hover text
  text?: string;
  children?: readonly Element[];
}

/** Hover text as SVG's own `<title>`, or as an attribute for a page that shows its own tooltip. */
export type Hover = "title" | "data";

export const escapeXml = (text: string): string =>
  text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");

export function attributes(of: Attributes): string {
  let out = "";
  for (const name in of) out += ` ${name}="${escapeXml(String(of[name]))}"`;
  return out;
}

export function serialize(element: Element, hover: Hover): string {
  const { tag, title, text = "", children = [] } = element;
  let open = `<${tag}${attributes(element.attributes ?? {})}`;
  let body = "";
  if (title && hover === "data") open += ` data-title="${escapeXml(title)}"`;
  if (title && hover === "title") body += `<title>${escapeXml(title)}</title>`;
  body += escapeXml(text);
  for (const child of children) body += serialize(child, hover);
  return body ? `${open}>${body}</${tag}>` : `${open}/>`;
}
