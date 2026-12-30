export type Attributes = Readonly<Record<string, string | number>>;

export interface Element {
  tag: string;
  attributes?: Attributes;
  title?: string | undefined; // hover text
  text?: string;
  children?: readonly Element[];
}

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

export function serialize({
  tag,
  attributes: own = {},
  title,
  text = "",
  children = [],
}: Element): string {
  let body = title ? `<title>${escapeXml(title)}</title>` : "";
  body += escapeXml(text);
  for (const child of children) body += serialize(child);
  const open = `<${tag}${attributes(own)}`;
  return body ? `${open}>${body}</${tag}>` : `${open}/>`;
}
