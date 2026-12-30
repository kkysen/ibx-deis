/** The two legends of the standalone map. Clicking a row shows or hides its layers. */

import { GROUPS } from "../site/strings.ts";
import type { Box } from "./boxes.ts";
import {
  type GroupId,
  type LayerId,
  type LegendRow,
  SWITCHES,
  type Switch,
  switched,
  symbolSize,
} from "./layers.ts";
import type { MapData } from "./mapdata.ts";
import { escapeXml } from "./svg.ts";

// The page's two emptiest spots.
// Both legends are one design, sized by their type: everything in them is in ems of `size`.
const DEIS = { left: 21700, top: 26450, width: 6900, size: 108 };
const PROJECT = { left: 25480, top: 23960, width: 3180, height: 2420, size: 72 };

type Shows = (layer: LayerId) => boolean;
interface Entry {
  layer: Switch;
  text: string;
  order: number;
}
interface Block {
  group: GroupId;
  entries: Entry[];
}
interface Drawn {
  svg: string;
  height: number;
}

/** The rows of one box, in the groups of the page's layer list. */
function blocks(box: LegendRow["box"]): Block[] {
  return (Object.keys(GROUPS) as GroupId[]).flatMap((group) => {
    const entries = SWITCHES.flatMap((layer): Entry[] => {
      const row = layer.legend;
      if (layer.group !== group || row?.box !== box) return [];
      const order = row.box === "deis" ? row.column * 100 + row.row : row.row;
      return [{ layer, text: row.text, order }];
    }).sort((a, b) => a.order - b.order);
    return entries.length ? [{ group, entries }] : [];
  });
}

/** Text broken to fit a width, going by an average letter's width. */
function wrap(text: string, width: number, size: number, bold = false): string[] {
  const most = Math.floor(width / (size * (bold ? 0.52 : 0.5)));
  const lines: string[] = [];
  for (const word of text.split(" ")) {
    const last = lines.at(-1);
    if (last !== undefined && last.length + word.length < most) {
      lines[lines.length - 1] = `${last} ${word}`;
    } else lines.push(word);
  }
  return lines;
}

const round = (n: number): number => Math.round(n);

function text(x: number, y: number, words: string, extra = ""): string {
  return `<text x="${round(x)}" y="${round(y)}"${extra}>${escapeXml(words)}</text>`;
}

const rule = (x: number, y: number, width: number, thick: number, color = "#000"): string =>
  `<path d="M${round(x)} ${round(y)}h${round(width)}" stroke="${color}" stroke-width="${round(thick)}"/>`;

/** A group's heading and rows, down from `top`. */
function column(
  { group, entries }: Block,
  [x, top, width]: readonly [number, number, number],
  size: number,
  headingLines: number,
  shows: Shows,
): Drawn {
  const leading = size * 1.18;
  const slot = size * 2.4;
  const indent = slot + size * 0.6;
  const heading = wrap(GROUPS[group], width, size, true).map((line, i) =>
    text(x, top + size + i * leading, line, ' font-weight="bold"'),
  );
  const under = top + headingLines * leading + size * 0.25;
  const parts = [...heading, rule(x, under, width, size * 0.09)];
  let y = under + size * 0.2;
  for (const [i, entry] of entries.entries()) {
    const lines = wrap(entry.text, width - indent, size);
    const height = Math.max(slot / 2, lines.length * leading) + size * 0.2;
    const middle = y + height / 2;
    const first = middle + size * 0.35 - ((lines.length - 1) * leading) / 2;
    const scale = slot / symbolSize(entry.layer)[0];
    const ids = switched(entry.layer.id).join(" ");
    const dim = shows(entry.layer.id) ? "" : ' opacity="0.3"';
    parts.push(
      `<g data-layer="${ids}" style="cursor:pointer"${dim}>` +
        `<path d="M${round(x)} ${round(y)}h${round(width)}v${round(height)}h${round(-width)}z" fill="#fff"/>` +
        `<g transform="translate(${round(x + slot / 2)} ${round(middle)}) scale(${scale.toFixed(3)})">${entry.layer.symbol}</g>` +
        lines.map((line, n) => text(x + indent, first + n * leading, line)).join("") +
        "</g>",
    );
    y += height;
    if (i < entries.length - 1) parts.push(rule(x, y, width, size * 0.03, "#c4c4c4"));
  }
  return { svg: parts.join(""), height: y - top };
}

const headingLines = (list: readonly Block[], width: number, size: number): number =>
  Math.max(...list.map(({ group }) => wrap(GROUPS[group], width, size, true).length));

/** The box, its title, and the rule under it: the same in both legends. */
function frame(width: number, height: number, size: number, title: string): string {
  const pad = size;
  return (
    `<path d="M0 0h${width}v${round(height)}H0z" fill="#fff" stroke="#000" stroke-width="${round(size * 0.12)}"/>` +
    text(pad, size * 2, title, ` font-size="${round(size * 1.45)}" font-weight="bold"`)
  );
}

function deisLegend(map: MapData | undefined, shows: Shows): Drawn {
  const { left, top, width, size } = DEIS;
  const pad = size;
  const list = blocks("deis");
  const gap = size * 1.2;
  const each = (width - 2 * pad - gap * (list.length - 1)) / list.length;
  const lines = headingLines(list, each, size);
  const rowsTop = size * 4.4;
  const columns = list.map((block, i) =>
    column(block, [pad + i * (each + gap), rowsTop, each], size, lines, shows),
  );
  const foot = rowsTop + Math.max(...columns.map((c) => c.height)) + size * 0.8;
  const height = foot + size * 3.6;
  // 2,000 feet of the scale bar, or none before the map is known.
  const bar = map ? 2000 / map.feet_per_pixel : 0;
  const north = width - pad - size * 0.8;
  const barRight = north - size * 6.5;
  const barLeft = barRight - bar;
  const barY = foot + size * 2.3;
  const svg = [
    `<g id="legend" transform="translate(${left} ${top})" font-size="${size}">`,
    frame(width, height, size, "Interborough Express (IBX) Noise and Vibration Assessment"),
    text(
      pad,
      size * 3.3,
      "2035/2050 Operational Noise and Vibration Without Abatement - At Receptor Sites",
    ),
    ...columns.map((c) => c.svg),
    rule(pad, foot, width - 2 * pad, size * 0.18),
    text(
      pad,
      foot + size * 1.5,
      "Traced from MTA IBX DEIS, Appendices 11C and 11E",
      ` font-size="${round(size * 0.85)}"`,
    ),
    text(
      pad,
      foot + size * 2.8,
      "Existing tracks, platforms (dashed: underground): © OpenStreetMap contributors. Entrances, routes: MTA",
      ` font-size="${round(size * 0.7)}"`,
    ),
    `<path d="M${round(barLeft)} ${round(barY - size * 0.35)}v${round(size * 0.35)}h${round(bar)}v${round(-size * 0.35)}M${round(barLeft + bar / 2)} ${round(barY - size * 0.35)}v${round(size * 0.35)}" fill="none" stroke="#000" stroke-width="${round(size * 0.09)}"/>`,
    text(barLeft, barY - size * 0.6, "0", ' text-anchor="middle"'),
    text(barLeft + bar / 2, barY - size * 0.6, "1,000", ' text-anchor="middle"'),
    text(barRight - size * 0.6, barY - size * 0.6, "2,000 US Feet"),
    `<path d="M${round(north)} ${round(foot + size * 1.6)}l${round(size * 0.55)} ${round(size * 1.6)}l${round(-size * 0.55)} ${round(-size * 0.5)}l${round(-size * 0.55)} ${round(size * 0.5)}z"/>`,
    text(north, foot + size * 1.35, "N", ' text-anchor="middle" font-weight="bold"'),
    "</g>",
  ].join("\n");
  return { svg, height };
}

function projectLegend(shows: Shows): string {
  const { left, top, width, height, size } = PROJECT;
  const pad = size;
  const gap = size * 1.2;
  const each = (width - 2 * pad - gap) / 2;
  const list = blocks("project");
  const start = size * 2.8;
  const lines = headingLines(list, each, size);
  const tall = list.map((b) => column(b, [0, 0, each], size, lines, shows).height + size * 0.7);
  const sum = (from: number, to: number) => tall.slice(from, to).reduce((a, b) => a + b, 0);
  // The groups stay in order; the second column starts where the two come out most even.
  const splits = list.map((_, i) => i).slice(1);
  const worst = (i: number) => Math.max(sum(0, i), sum(i, list.length));
  const split = splits.reduce((best, i) => (worst(i) < worst(best) ? i : best), 1);
  let y = start;
  const columns = list.map((block, i) => {
    if (i === split) y = start;
    const x = i < split ? pad : pad + each + gap;
    const drawn = column(block, [x, y, each], size, lines, shows);
    y += tall[i] ?? 0;
    return drawn.svg;
  });
  return [
    `<g id="project-legend" transform="translate(${left} ${top})" font-size="${size}">`,
    frame(width, height, size, "Proposed Project"),
    ...columns,
    "</g>",
  ].join("\n");
}

const DEIS_HEIGHT = deisLegend(undefined, () => true).height;

export const LEGEND_BOXES: readonly Box[] = [
  [DEIS.left, DEIS.top, DEIS.left + DEIS.width, DEIS.top + DEIS_HEIGHT],
  [PROJECT.left, PROJECT.top, PROJECT.left + PROJECT.width, PROJECT.top + PROJECT.height],
];

const SCRIPT = `<script><![CDATA[
for (const row of document.querySelectorAll("[data-layer]")) {
  row.addEventListener("click", () => {
    const layers = row.dataset.layer.split(" ").map((id) => document.getElementById(id));
    const show = layers[0].getAttribute("display") === "none";
    for (const layer of layers) {
      if (show) layer.removeAttribute("display");
      else layer.setAttribute("display", "none");
    }
    row.setAttribute("opacity", show ? "1" : "0.3");
  });
}
]]></script>`;

export const legends = (map: MapData, shows: Shows): string =>
  `${deisLegend(map, shows).svg}\n${projectLegend(shows)}\n${SCRIPT}\n`;
