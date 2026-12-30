/** The two legends of the standalone map. Clicking a row shows or hides its layers. */

import type { Box } from "./boxes.ts";
import { type LayerId, type LegendRow, SWITCHES, type Switch, switched } from "./layers.ts";
import type { MapData } from "./mapdata.ts";
import { escapeXml } from "./svg.ts";

// The page's two emptiest spots.
const DEIS = { left: 21700, top: 26450, width: 18650, height: 8940, scale: 0.37 };
const PROJECT = { left: 25480, top: 23960, width: 3180, height: 2420 };

export const LEGEND_BOXES: readonly Box[] = [
  [DEIS.left, DEIS.top, DEIS.left + DEIS.width * DEIS.scale, DEIS.top + DEIS.height * DEIS.scale],
  [PROJECT.left, PROJECT.top, PROJECT.left + PROJECT.width, PROJECT.top + PROJECT.height],
];

type Shows = (layer: LayerId) => boolean;
type RowOf<Kind extends LegendRow["box"]> = {
  layer: Switch;
  row: Extract<LegendRow, { box: Kind }>;
};

const deisRows = SWITCHES.flatMap((layer): RowOf<"deis">[] =>
  layer.legend?.box === "deis" ? [{ layer, row: layer.legend }] : [],
);
const projectRows = SWITCHES.flatMap((layer): RowOf<"project">[] =>
  layer.legend?.box === "project" ? [{ layer, row: layer.legend }] : [],
).sort((a, b) => a.row.row - b.row.row);

/** A long name in two lines. */
function lines(text: string): string[] {
  const words = text.split(" ");
  return text.length > 27 ? [words.slice(0, 3).join(" "), words.slice(3).join(" ")] : [text];
}

function row({ id }: Switch, dim: boolean, body: string): string {
  const layers = switched(id).join(" ");
  return `<g data-layer="${layers}" style="cursor:pointer"${dim ? ' opacity="0.3"' : ""}>${body}</g>`;
}

function deisLegend(map: MapData, shows: Shows): string {
  const { left, top, width, height, scale } = DEIS;
  const half = 1000 / map.feet_per_pixel / scale;
  const rows = deisRows.map(({ layer, row: { column, row: n, text } }) => {
    const [x, y] = [750 + 6150 * column, 2290 + 790 * n];
    const words = lines(text);
    const start = y + 120 - 190 * (words.length - 1);
    const name = words.map(
      (l, i) => `<text x="${x + 500}" y="${start + i * 380}">${escapeXml(l)}</text>`,
    );
    return row(
      layer,
      !shows(layer.id),
      `<path d="M${x - 330} ${y - 200}h5600v420h-5600z" fill="#fff"/>` +
        `<g transform="translate(${x} ${y})">${layer.symbol}</g>${name.join("")}`,
    );
  });
  return [
    `<g id="legend" transform="translate(${left} ${top}) scale(${scale})" font-size="340">`,
    `<path d="M0 0h${width}v${height}H0z" fill="#fff" stroke="#000" stroke-width="30"/>`,
    '<text x="400" y="740" font-size="460" font-weight="bold">Interborough Express (IBX) Noise and Vibration Assessment</text>',
    '<text x="400" y="1320">2035/2050 Operational Noise and Vibration Without Abatement - At Receptor Sites</text>',
    ...rows,
    `<path d="M400 7590v120h${(2 * half).toFixed(0)}v-120M${(400 + half).toFixed(0)} 7590v120" fill="none" stroke="#000" stroke-width="30"/>`,
    '<text x="400" y="7490" text-anchor="middle">0</text>',
    `<text x="${(400 + half).toFixed(0)}" y="7490" text-anchor="middle">1,000</text>`,
    `<text x="${(400 + 2 * half).toFixed(0)}" y="7490">2,000 US Feet</text>`,
    '<text x="400" y="8340">Traced from MTA IBX DEIS, Appendices 11C and 11E</text>',
    '<text x="400" y="8760">Existing tracks, platforms (dashed: underground): © OpenStreetMap contributors. Entrances, routes: MTA</text>',
    '<path d="M18000 7140 18350 8240 18000 7890 17650 8240z"/>',
    '<text x="18000" y="6990" font-size="420" text-anchor="middle">N</text>',
    "</g>",
  ].join("\n");
}

function projectLegend(shows: Shows): string {
  const { left, top, width, height } = PROJECT;
  const step = (height - 330) / projectRows.length;
  const rows = projectRows.map(({ layer, row: { text } }, i) => {
    const y = 230 + step * (i + 0.4);
    const fill = shows(layer.id) ? "#333" : "#fff";
    return row(
      layer,
      false,
      `<path class="box" d="M90 ${(y - 34).toFixed(0)}h68v68h-68z" fill="${fill}" stroke="#333" stroke-width="8"/>` +
        `<g transform="translate(300 ${y.toFixed(0)})">${layer.symbol}</g>` +
        `<text x="440" y="${(y + 30).toFixed(0)}">${escapeXml(text)}</text>`,
    );
  });
  return [
    `<g id="project-legend" transform="translate(${left} ${top})" font-size="74">`,
    `<path d="M0 0h${width}v${height}H0z" fill="#fff" stroke="#000" stroke-width="10"/>`,
    '<text x="90" y="140" font-size="112" font-weight="bold">Proposed Project</text>',
    ...rows,
    "</g>",
  ].join("\n");
}

const SCRIPT = `<script><![CDATA[
for (const row of document.querySelectorAll("[data-layer]")) {
  row.addEventListener("click", () => {
    const layers = row.dataset.layer.split(" ").map((id) => document.getElementById(id));
    const show = layers[0].getAttribute("display") === "none";
    for (const layer of layers) {
      if (show) layer.removeAttribute("display");
      else layer.setAttribute("display", "none");
    }
    const box = row.querySelector(".box");
    if (box) box.setAttribute("fill", show ? "#333" : "#fff");
    else row.setAttribute("opacity", show ? "1" : "0.3");
  });
}
]]></script>`;

export const legends = (map: MapData, shows: Shows): string =>
  `${deisLegend(map, shows)}\n${projectLegend(shows)}\n${SCRIPT}\n`;
