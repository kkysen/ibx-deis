import widths from "./open-sans.json" with { type: "json" };

export type Measure = (text: string, size: number) => number;

const BOLD = new Map(Object.entries(widths.bold));
const REGULAR = new Map(Object.entries(widths.regular));

function measure(font: ReadonlyMap<string, number>): Measure {
  const missing = Math.max(...font.values());
  return (text, size) => {
    let ems = 0;
    for (const letter of text) ems += font.get(letter) ?? missing;
    return ems * size;
  };
}

/** The width of a line of Open Sans, without kerning. */
export const boldWidth = measure(BOLD);
export const regularWidth = measure(REGULAR);

export const FONT = "'Open Sans', Verdana, sans-serif";
