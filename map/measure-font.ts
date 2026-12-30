/**
 * Writes `open-sans.json`, the advance width of each letter in Open Sans, in units of the font size.
 * `bun map/measure-font.ts OpenSans-Regular.ttf OpenSans-Bold.ttf`
 */

/** The offset of each table in a TTF. */
function tables(font: DataView): Map<string, number> {
  const found = new Map<string, number>();
  for (let i = 0; i < font.getUint16(4); i++) {
    const at = 12 + i * 16;
    const tag = String.fromCharCode(...[0, 1, 2, 3].map((n) => font.getUint8(at + n)));
    found.set(tag, font.getUint32(at + 8));
  }
  return found;
}

/** The glyph of a character, from a format 4 `cmap`, which covers all that a map label uses. */
function glyph(font: DataView, cmap: number, code: number): number {
  for (let i = 0; i < font.getUint16(cmap + 2); i++) {
    const at = cmap + font.getUint32(cmap + 4 + i * 8 + 4);
    if (font.getUint16(at) !== 4) continue;
    const twice = font.getUint16(at + 6);
    for (let n = 0; n < twice; n += 2) {
      if (font.getUint16(at + 14 + n) < code) continue;
      const start = font.getUint16(at + 16 + twice + n);
      if (start > code) return 0;
      const delta = font.getUint16(at + 16 + 2 * twice + n);
      const place = at + 16 + 3 * twice + n;
      const range = font.getUint16(place);
      if (range === 0) return (code + delta) & 0xffff;
      const found = font.getUint16(place + range + 2 * (code - start));
      return found === 0 ? 0 : (found + delta) & 0xffff;
    }
  }
  throw new Error("the font has no format 4 character map");
}

export function advances(font: DataView): Record<string, number> {
  const at = tables(font);
  const offset = (tag: string): number => {
    const found = at.get(tag);
    if (found === undefined) throw new Error(`the font has no ${tag} table`);
    return found;
  };
  const em = font.getUint16(offset("head") + 18);
  const count = font.getUint16(offset("hhea") + 34);
  const widths: Record<string, number> = {};
  for (let code = 0x20; code < 0x100; code++) {
    const found = glyph(font, offset("cmap"), code);
    if (found === 0) continue;
    const width = font.getUint16(offset("hmtx") + 4 * Math.min(found, count - 1));
    widths[String.fromCharCode(code)] = Math.round((width / em) * 1e4) / 1e4;
  }
  return widths;
}

if (import.meta.main) {
  const [regular, bold] = process.argv.slice(2);
  if (!regular || !bold) throw new Error("usage: measure-font.ts regular.ttf bold.ttf");
  const read = async (path: string) => advances(new DataView(await Bun.file(path).arrayBuffer()));
  const widths = { regular: await read(regular), bold: await read(bold) };
  await Bun.write(
    new URL("open-sans.json", import.meta.url),
    `${JSON.stringify(widths, null, 1)}\n`,
  );
}
