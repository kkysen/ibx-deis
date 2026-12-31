/**
 * Every layer of the map, from the bottom up.
 * The drawing, its legends, and the page's list of layers all come from this table.
 */

import type { PlaceKind, ShapeLayer } from "./mapdata.ts";
import type { Attributes } from "./svg.ts";

export type GroupId =
  | "line"
  | "noise"
  | "abatement"
  | "property"
  | "construction"
  | "tunnels"
  | "existing"
  | "places"
  | "industry"
  | "base";

/** Shapes drawn in a layer: `from` names them in the map data. */
export interface Part {
  from: ShapeLayer;
  style?: Attributes;
  hover?: string; // for shapes without their own
}

/** Where a layer's row is in the drawn legends. */
export type LegendRow =
  | { box: "deis"; column: 0 | 1 | 2; row: number; text: string }
  | { box: "project"; row: number; text: string };

export interface Layer {
  id: string;
  name: string; // in Inkscape
  group: GroupId;
  parent?: string; // the layer this one is inside
  style?: Attributes;
  hover?: string; // for everything in the layer without its own
  parts?: readonly Part[]; // the shapes of the same id, if not given
  off?: true; // hidden at first
  /** Legend symbol, centered on 0,0. A layer with one has its own switch. */
  symbol?: string;
  legend?: LegendRow;
  with?: string; // the layer whose switch also works this one
}

const SUBWAY = "#0039a6";
export const LIRR = "#008577";
const IBX = "#e60000";
/** The IBX's color on the route map at https://ibx.mta.info. */
export const IBX_PINK = "#f04e98";
const PURPLE = "#a03cc8";
/** What the 2022 study planned. */
const EARLIER = "#6a00d4";
const AMBER = "#ffaa00";
/** How the streets that buses run on are drawn, and highlighted. */
export const BUS = { color: "#0092c8", width: 3 };
export const SIDING = "#5f6b00";

const solid = (color: string, stroke = 1): Attributes => ({
  fill: color,
  stroke: color,
  "stroke-width": stroke,
  "fill-rule": "evenodd",
});
const INK = solid("#000", 0.3);
const EDGED = { stroke: "#000", "stroke-width": 2 };
const UNDER = "9 6"; // the dashes of tracks under a street
const line = (color: string, width: number, dash = ""): Attributes => ({
  fill: "none",
  stroke: color,
  "stroke-width": width,
  ...(dash && { "stroke-dasharray": dash }),
});
const rail = (color: string, dash = ""): Attributes => ({
  ...line(color, 4.5, dash),
  "stroke-linejoin": "round",
});
/** The size of the names of points of interest. */
export const PLACE_NAME = 44;
const LABEL: Attributes = { "font-weight": "bold", "text-anchor": "middle" };
const NAMES: Attributes = {
  "font-weight": "bold",
  "font-size": 60,
  stroke: "#fff",
  "stroke-width": 12,
  "stroke-linejoin": "round",
  "paint-order": "stroke",
};
const lot = (color: string): Attributes => ({ fill: color, stroke: color });
const outlined = (color: string): Attributes => ({
  "fill-opacity": 0.35,
  stroke: color,
  "stroke-width": 4,
  "fill-rule": "evenodd",
});
const DECK: Attributes = { fill: "url(#deck)", stroke: "#ff8c00", "stroke-width": 5 };

/** Signs for the ways into a station, from -10 to 10 each way. */
export const DOOR_BACK = "M-10-10h20v20h-20z";
export const STAIRS = "M-7 6.5h4v-4.3h4v-4.3h4v-4.3h3";
/** The usual sign: two people in a car, cut out of it, under arrows up and down. */
export const LIFT =
  "M-3.6-8.6l3 4.2h-6zM3.6-4.4l3-4.2h-6zM-7-2.8H7V8.6H-7z" +
  "M-4.6.1a1.5 1.5 0 1 0 3 0a1.5 1.5 0 1 0-3 0zM-5.2 2V7.4H-1V2z" +
  "M1.6.1a1.5 1.5 0 1 0 3 0a1.5 1.5 0 1 0-3 0zM1 2V7.4H5.2V2z";

const swatch = (color: string, dash = "", thick = 16): string =>
  `<path d="M-95 0h190" fill="none" stroke="${color}" stroke-width="${thick}"${dash && ` stroke-dasharray="${dash}"`}/>`;
const lotSymbol = (color: string): string =>
  `<path d="M-60-36h120v72h-120z" fill="${color}" fill-opacity=".45" stroke="${color}" stroke-width="8"/>`;
const diamond = (color: string): string => `<path d="M0-40 40 0 0 40-40 0z" fill="${color}"/>`;
const railSymbol = (color: string): string =>
  `<path d="M-270-40h540" stroke="${color}" stroke-width="45"/>` +
  `<path d="M-270 60h540" stroke="${color}" stroke-width="45" stroke-dasharray="130 60"/>`;
const letters = (color: string): string =>
  `<text y="26" font-size="76" font-weight="bold" text-anchor="middle" fill="${color}">Aa</text>`;

const deis = (column: 0 | 1 | 2, row: number, text: string): LegendRow => ({
  box: "deis",
  column,
  row,
  text,
});
const project = (row: number, text: string): LegendRow => ({ box: "project", row, text });

/** Each kind of place's color, and its white picture, from -30 to 30 each way. */
export const PLACES: Readonly<Record<PlaceKind, { color: string; picture: string }>> = {
  ferry: {
    color: "#00718f",
    picture: "M-21 5h42l-9 15h-24zM-14 1v-11h28v11zM-4-13v-9h8v9z",
  },
  hospital: { color: "#c2185b", picture: "M-7-21h14v14h14v14h-14v14h-14v-14h-14v-14h14z" },
  college: {
    color: "#5b3a8c",
    picture: "M0-18 25-6 0 6-25-6zM-14 3 0 10 14 3v10q-14 9-28 0zM20-3h4v18h-4z",
  },
  library: {
    color: "#8a5a00",
    picture: "M-2-13q-9-6-20-5v29q11-1 20 5zM2-13q9-6 20-5v29q-11-1-20 5z",
  },
  museum: {
    color: "#46606e",
    picture: "M0-22 22-9v4h-44v-4zM-17-2h6v14h-6zM-3-2h6v14h-6zM11-2h6v14h-6zM-22 15h44v6h-44z",
  },
  shopping: {
    color: "#2e7d32",
    picture: "M-18-8h36l3 29h-42zM-10-10q0-13 10-13t10 13h-5q0-8-5-8t-5 8z",
  },
};
export const PLACE_BACK = "M-24-32h48q8 0 8 8v48q0 8-8 8h-48q-8 0-8-8v-48q0-8 8-8z";

const placeLayer = <K extends PlaceKind>(kind: K, name: string, row: number) =>
  ({
    id: `places-${kind}`,
    name,
    group: "places",
    style: { fill: PLACES[kind].color, "font-weight": "bold", "font-size": PLACE_NAME },
    parts: [],
    symbol: `<path d="${PLACE_BACK}" fill="${PLACES[kind].color}"/><path d="${PLACES[kind].picture}" fill="#fff"/>`,
    legend: project(row, name),
  }) as const;

const REFLECTIVE = line("#00c2a0", 8);
const ABSORPTIVE = line("#00c2a0", 8, "26 8 5 8");
const CANTILEVER = line("#38b000", 8);

const TUNNEL_HOVER =
  "Outline of the East New York Tunnel, finished in 1915. It is about 3,530 feet long, with four tubes each 14 feet wide. Position is from the 2022 planning study's drawings.";
const WALL_HOVER =
  "Dividing wall between two tubes of the tunnel. The position is approximate, worked out from the tube widths.";
const TUBE_HOVER = (whose: "IBX" | "freight"): string =>
  `${whose === "IBX" ? "IBX" : "Freight"} track in the tunnel. Approximate: the Draft EIS doesn't say which tubes ${whose} uses, so this follows where its map draws the tracks at both ends.${
    whose === "IBX"
      ? " Figure 6-6 of the Draft EIS shows all but the tunnel's north end, and draws the tracks within about 5 feet of ours."
      : ""
  }`;
const PLATFORM_HOVER =
  "Atlantic Avenue station's island platform. The MTA's Final Scoping Document says it is a center platform inside the tunnel. We drew it 14 feet wide, the width of one tube of the tunnel, because we assume the platform fills one tube. The tube and the exact spot under the bus parking lot are estimates. The length, about 320 feet, is assumed from the other stations.";
const MYRTLE_HOVER =
  "This platform is our guess, not the MTA's design. The Draft EIS maps draw no platform at Myrtle Av, but they show the two tracks about 32 feet apart here. That fits the island platforms they do draw (32 to 38 feet) rather than the side platforms (10 to 14 feet), so we drew one platform between the tracks, about 24 feet wide, leaving the same gaps as at 4 Av. The MTA's earlier Final Scoping Document lists side platforms instead. The length, about 320 feet, is assumed from other stations.";
const STUDY_HOVER =
  "The Draft EIS maps leave out IBX tracks here, so these come from the MTA's 2022 planning study. That study is older, so the Draft EIS design may differ. Position was lined up using property lines.";

/** What's around the DEIS's maps. `ibx_deis/backdrop.py` has the colors and the width too. */
const LAND = "#e9eef3";
const WATER = "#c3d7e8";
const OTHER_STREET = 25;

const TABLE = [
  {
    id: "land",
    name: "land",
    group: "base",
    style: solid(LAND),
    with: "streets",
  },
  {
    id: "ground",
    name: "ground",
    group: "base",
    style: solid("#ccc"),
    with: "streets",
  },
  {
    id: "streets",
    name: "streets",
    group: "base",
    style: solid("#e1e1e1"),
    symbol: `<path d="M-95-44h190v88h-190z" fill="#ccc"/>${swatch("#e1e1e1", "", 30)}`,
  },
  {
    id: "water", // over the DEIS's maps too, as they don't show it
    name: "water",
    group: "base",
    style: { fill: WATER, stroke: "#8fa9c2", "stroke-width": 5 },
    with: "streets",
  },
  {
    id: "other-streets",
    name: "streets around the DEIS's maps",
    group: "base",
    style: {
      fill: "none",
      stroke: "#fff",
      "stroke-width": OTHER_STREET,
      "stroke-linecap": "round",
      "stroke-linejoin": "round",
    },
    with: "streets",
  },
  {
    id: "parks",
    name: "Park and open space",
    group: "base",
    style: solid("#bff487"),
    hover: "Park and open space",
    symbol: '<path d="M-300-130h600v260h-600z" fill="#bff487"/>',
    legend: deis(2, 3, "Park and Open Space"),
  },
  {
    id: "yard",
    name: "Operations facility and storage yard",
    group: "line",
    style: { ...solid("#ffff73"), ...EDGED },
    hover: "Operations facility and storage yard",
    symbol: '<path d="M-260-120h520v240h-520z" fill="#ffff73" stroke="#000" stroke-width="25"/>',
    legend: deis(1, 5, "Operations Facility and Storage Yard"),
  },
  {
    id: "buildings",
    name: "Buildings",
    group: "base",
    style: { fill: "#fff3e6", stroke: "#828282", "stroke-width": 1.5 },
    symbol: '<path d="M-300-130h600v260h-600z" fill="#fff3e6" stroke="#828282" stroke-width="15"/>',
    legend: deis(2, 2, "Model Building"),
  },
  {
    id: "industrial-zones",
    name: "Industrial Business Zones",
    group: "industry",
    style: {
      fill: "#6a5acd",
      "fill-opacity": 0.13,
      stroke: "#6a5acd",
      "stroke-width": 7,
      "stroke-dasharray": "40 14",
      "fill-rule": "evenodd",
    },
    symbol:
      '<path d="M-90-34h180v68h-180z" fill="#6a5acd" fill-opacity=".13" stroke="#6a5acd" stroke-width="10" stroke-dasharray="34 12"/>',
    legend: project(32, "Industrial Business Zones (IBZs)"),
  },
  {
    id: "property",
    name: "Property acquisitions and easements",
    group: "property",
    style: { "fill-opacity": 0.45, "stroke-width": 5 },
    parts: [],
  },
  {
    id: "property-full",
    name: "Full acquisition",
    group: "property",
    parent: "property",
    style: lot("#d00000"),
    hover: "Full acquisition",
    symbol: lotSymbol("#d00000"),
    legend: project(20, "Full acquisition"),
  },
  {
    id: "property-partial",
    name: "Partial fee acquisition",
    group: "property",
    parent: "property",
    style: lot("#0077b6"),
    hover: "Partial fee acquisition",
    symbol: lotSymbol("#0077b6"),
    legend: project(21, "Partial fee acquisition"),
  },
  {
    id: "property-easement",
    name: "Sublease, lease, or permanent easement",
    group: "property",
    parent: "property",
    style: lot("#2d6a4f"),
    hover: "Sublease, lease, or permanent easement",
    symbol: lotSymbol("#2d6a4f"),
    legend: project(22, "Sublease, lease, or permanent easement"),
  },
  {
    id: "property-air",
    name: "Air rights",
    group: "property",
    parent: "property",
    style: lot("#d4a800"),
    hover: "Air rights",
    symbol: lotSymbol("#d4a800"),
    legend: project(23, "Air rights"),
  },
  {
    id: "platforms",
    name: "IBX platform",
    group: "line",
    style: { ...solid("#fff"), ...EDGED },
    hover: "IBX platform",
    symbol:
      '<path d="M-260-120h520v240h-520z" fill="#fff" stroke="#000" stroke-width="25"/>' +
      '<path d="M-200-50h420M-200 50h420" stroke="#000" stroke-width="25" stroke-dasharray="25 60"/>',
    legend: deis(1, 4, "IBX Platform"),
  },
  {
    id: "eny-tunnel",
    name: "East New York Tunnel",
    group: "tunnels",
    parts: [
      {
        from: "eny-tunnel",
        style: {
          fill: "#b8a9c9",
          "fill-opacity": 0.45,
          stroke: "#4a3b5c",
          "stroke-width": 4,
        },
        hover: TUNNEL_HOVER,
      },
      { from: "eny-tunnel-walls", style: line("#4a3b5c", 1.6), hover: WALL_HOVER },
    ],
    symbol:
      '<path d="M-95-34h190v68h-190z" fill="#b8a9c9" fill-opacity=".45" stroke="#4a3b5c" stroke-width="10"/>',
    legend: project(13, "East New York Tunnel outline and walls"),
  },
  { id: "existing-rail", name: "Existing rail", group: "existing", parts: [] },
  {
    id: "existing-boxes",
    name: "Existing boxes",
    group: "existing",
    parent: "existing-rail",
    style: { fill: "#9fb8e8", "fill-opacity": 0.45, stroke: SUBWAY, "stroke-width": 3 },
    symbol: `<path d="M-260-120h520v240h-520z" fill="#9fb8e8" fill-opacity=".45" stroke="${SUBWAY}" stroke-width="25"/>`,
    legend: deis(2, 7, "Existing Station"),
  },
  {
    id: "existing-platforms",
    name: "Existing platforms",
    group: "existing",
    parent: "existing-rail",
    style: { fill: "#ffd9a0", stroke: "#7a4a00", "stroke-width": 2 },
    symbol: '<path d="M-260-100h520v200h-520z" fill="#ffd9a0" stroke="#7a4a00" stroke-width="25"/>',
    legend: deis(2, 6, "Existing Platform"),
  },
  {
    id: "existing-subway-under",
    name: "Existing subway-under",
    group: "existing",
    parent: "existing-rail",
    style: rail(SUBWAY, "16 7"),
    with: "existing-subway",
  },
  {
    id: "existing-lirr-under",
    name: "Existing lirr-under",
    group: "existing",
    parent: "existing-rail",
    style: rail(LIRR, "16 7"),
    with: "existing-lirr",
  },
  {
    id: "existing-subway",
    name: "Existing subway",
    group: "existing",
    parent: "existing-rail",
    style: rail(SUBWAY),
    symbol: railSymbol(SUBWAY),
    legend: deis(2, 4, "Existing Subway"),
  },
  {
    id: "existing-lirr",
    name: "Existing lirr",
    group: "existing",
    parent: "existing-rail",
    style: rail(LIRR),
    symbol: railSymbol(LIRR),
    legend: deis(2, 5, "Existing LIRR"),
  },
  {
    id: "park-dots",
    name: "Park and open space",
    group: "base",
    style: solid(AMBER),
    hover: "Park and open space",
    with: "parks",
  },
  {
    id: "vibration-impacts",
    name: "Groundborne noise and vibration impact",
    group: "noise",
    style: solid(AMBER),
    hover: "Groundborne noise and vibration impact",
    symbol:
      `<path d="M-300-130h600v260h-600z" fill="none" stroke="${AMBER}" stroke-width="30"/>` +
      `<path d="M-250 130 10-130M-50 130 210-130M150 130 300-20" stroke="${AMBER}" stroke-width="30"/>`,
    legend: deis(0, 4, "Groundborn Noise + Vibration Impact"),
  },
  {
    id: "noise-impacts",
    name: "Groundborne noise impact",
    group: "noise",
    style: solid(PURPLE),
    hover: "Groundborne noise impact",
    symbol:
      `<path d="M-300-130h600v260h-600z" fill="none" stroke="${PURPLE}" stroke-width="30"/>` +
      `<path d="M-250 130 10-130M-50 130 210-130M-250-130 10 130M-50-130 210 130" stroke="${PURPLE}" stroke-width="20"/>`,
    legend: deis(0, 5, "Groundborn Noise Impact"),
  },
  {
    id: "study-area",
    name: "Study area boundary",
    group: "base",
    style: line("#000", 3),
    hover: "Study area boundary",
    symbol:
      '<path d="M-260-120h520v240h-520z" fill="none" stroke="#000" stroke-width="30" stroke-dasharray="130 80"/>',
    legend: deis(1, 0, "Study Area"),
  },
  {
    id: "bus-routes",
    name: "Bus routes",
    group: "existing",
    parts: [
      {
        from: "bus-routes",
        style: {
          ...line(BUS.color, BUS.width),
          "stroke-linecap": "round",
          "stroke-linejoin": "round",
        },
      },
    ],
    symbol: swatch(BUS.color, "", 20),
    legend: project(33, "Bus routes with ridership forecasts"),
  },
  {
    id: "freight-sidings", // under the tracks of the DEIS, some of which are in the same place
    name: "Sidings of existing freight customers",
    group: "industry",
    style: { ...line(SIDING, 8), "stroke-linejoin": "round" },
    with: "freight-customers",
  },
  {
    id: "freight-tracks",
    name: "Freight alignment",
    group: "line",
    style: { ...line("#000", 4), "stroke-linejoin": "round" },
    hover: "Freight alignment",
    parts: [
      { from: "freight-tracks" },
      { from: "freight-tracks-under", style: { "stroke-dasharray": UNDER } },
    ],
    symbol: '<path d="M-270 0h540" stroke="#000" stroke-width="30"/>',
    legend: deis(1, 2, "Freight Alignment"),
  },
  {
    id: "ibx-tracks",
    name: "IBX alignment",
    group: "line",
    style: { ...line(IBX, 5), "stroke-linejoin": "round" },
    hover: "IBX alignment",
    parts: [
      { from: "ibx-tracks" },
      { from: "ibx-tracks-under", style: { "stroke-dasharray": UNDER } },
    ],
    symbol: `<path d="M-270 0h540" stroke="${IBX}" stroke-width="45"/>`,
    legend: deis(1, 1, "IBX Alignment"),
  },
  {
    id: "platform-dots",
    name: "IBX platform",
    group: "line",
    style: { ...INK, "pointer-events": "none" },
    hover: "IBX platform",
    with: "platforms",
  },
  {
    id: "ventilation",
    name: "IBX ventilation building",
    group: "line",
    style: solid("#55ff00"),
    hover: "IBX ventilation building",
    symbol: '<path d="M-260-120h520v240h-520z" fill="#fff" stroke="#55ff00" stroke-width="45"/>',
    legend: deis(2, 0, "IBX Ventilation Building"),
  },
  {
    id: "substations",
    name: "Traction power substation",
    group: "line",
    style: { ...solid(PURPLE), ...EDGED },
    hover: "Traction power substation",
    symbol: `<path d="M-260-120h520v240h-520z" fill="${PURPLE}" stroke="#000" stroke-width="25"/>`,
    legend: deis(2, 1, "Traction Power Substation"),
  },
  {
    id: "no-impact",
    name: "Receptor with no noise impact",
    group: "noise",
    style: INK,
    hover: "Receptor with no noise impact",
    symbol: '<path d="M-65-65h130v130h-130z"/>',
    legend: deis(0, 3, "No Impact"),
  },
  {
    id: "moderate",
    name: "FTA moderate noise impact",
    group: "noise",
    style: { ...solid(AMBER), ...EDGED },
    hover: "FTA moderate noise impact",
    symbol: `<circle r="95" fill="${AMBER}" stroke="#000" stroke-width="20"/>`,
    legend: deis(0, 1, "FTA Moderate Impact"),
  },
  {
    id: "severe",
    name: "FTA severe noise impact",
    group: "noise",
    style: { ...solid(IBX), ...EDGED },
    hover: "FTA severe noise impact",
    symbol: `<circle r="110" fill="${IBX}" stroke="#000" stroke-width="25"/>`,
    legend: deis(0, 0, "FTA Severe Impact"),
  },
  {
    id: "indoor",
    name: "Indoor noise impact",
    group: "noise",
    style: { ...solid(IBX), ...EDGED },
    hover: "Indoor noise impact",
    symbol: `<path d="M0-130 70 0 0 130-70 0z" fill="${IBX}" stroke="#000" stroke-width="15"/>`,
    legend: deis(0, 2, "Indoor Impact"),
  },
  {
    id: "labels",
    name: "labels",
    group: "base",
    style: {
      stroke: "#dcdcdc",
      "stroke-width": 4,
      "stroke-linejoin": "round",
      "paint-order": "stroke",
    },
    parts: [],
    symbol: letters("#000"),
  },
  {
    id: "existing-entrances",
    name: "Existing entrances",
    group: "existing",
    style: { fill: "#fff", stroke: SUBWAY, "stroke-width": 2 },
    parts: [],
    symbol:
      `<g transform="scale(11)"><path d="${DOOR_BACK}" fill="#fff" stroke="${SUBWAY}" stroke-width="2"/>` +
      `<path d="${STAIRS}" fill="none" stroke="${SUBWAY}" stroke-width="2.6"/></g>`,
    legend: deis(1, 6, "Subway Entrance"),
  },
  {
    id: "existing-elevators",
    name: "Existing elevators",
    group: "existing",
    style: { fill: "#0077a3", stroke: SUBWAY, "stroke-width": 2 },
    parts: [],
    symbol:
      `<g transform="scale(11)"><path d="${DOOR_BACK}" fill="#0077a3" stroke="${SUBWAY}" stroke-width="2"/>` +
      `<path d="${LIFT}" fill="#fff"/></g>`,
    legend: deis(1, 7, "Subway Elevator"),
  },
  {
    id: "existing-subway-names",
    name: "Existing subway-names",
    group: "existing",
    style: { fill: "#111", ...NAMES },
    parts: [],
    with: "existing-subway",
  },
  {
    id: "existing-lirr-names",
    name: "Existing lirr-names",
    group: "existing",
    style: { fill: LIRR, ...NAMES },
    parts: [],
    with: "existing-lirr",
  },
  {
    id: "ibx-stations",
    name: "IBX station names",
    group: "line",
    style: { fill: "#111", ...NAMES },
    parts: [],
    symbol:
      `<circle r="130" fill="${IBX_PINK}"/>` +
      '<path d="M-52-65 52 65M52-65-52 65" stroke="#fff" stroke-width="38"/>',
    legend: deis(1, 3, "IBX Station"),
  },
  {
    id: "tunnel-works",
    name: "Tunnel walls",
    group: "tunnels",
    style: line("#c000c0", 6),
    hover: "Proposed tunnel wall",
    symbol: swatch("#c000c0"),
    legend: project(9, "Proposed tunnel wall (2023 drawing)"),
  },
  {
    id: "tunnel-buildings",
    name: "Buildings to be underpinned or relocated, and new abutments",
    group: "tunnels",
    style: line("#0096c7", 4),
    hover: "Building to be underpinned or relocated, or new abutment",
    symbol: swatch("#0096c7"),
    legend: project(12, "Building or abutment work (2023 drawing)"),
  },
  {
    id: "tunnel-tracks",
    name: "IBX tracks from the tunnel drawing",
    group: "tunnels",
    style: line(IBX, 5),
    hover: "IBX track, from the tunnel drawing",
    symbol: swatch(IBX, "40 14"),
    legend: project(10, "IBX track (2023 tunnel drawing)"),
  },
  {
    id: "study-tracks",
    name: "IBX tracks missing from the Draft EIS maps (2022 study)",
    group: "line",
    style: { fill: "none", "stroke-dasharray": "16 5" },
    hover: STUDY_HOVER,
    parts: [
      { from: "study-tracks", style: { stroke: IBX, "stroke-width": 5 } },
      { from: "study-freight", style: { stroke: "#000", "stroke-width": 4 } },
    ],
    symbol: swatch(IBX, "40 14"),
    legend: project(11, "IBX track (2022 study, approximate)"),
  },
  {
    id: "eny-tracks",
    name: "Tracks in the East New York Tunnel (approximate)",
    group: "tunnels",
    style: { fill: "none", "stroke-dasharray": "16 5" },
    parts: [
      {
        from: "eny-tracks",
        style: { stroke: IBX, "stroke-width": 4 },
        hover: TUBE_HOVER("IBX"),
      },
      {
        from: "eny-freight",
        style: { stroke: "#000", "stroke-width": 3 },
        hover: TUBE_HOVER("freight"),
      },
    ],
    symbol: swatch(IBX, "40 14"),
    legend: project(14, "Tracks in the East New York Tunnel (approximate)"),
  },
  {
    id: "estimated-platforms",
    name: "Atlantic Av and Myrtle Av platforms (approximate)",
    group: "tunnels",
    style: { fill: "#fff", stroke: "#000", "stroke-width": 2.5, "stroke-dasharray": "7 3" },
    parts: [
      { from: "eny-platform", hover: PLATFORM_HOVER },
      { from: "platforms-estimated", hover: MYRTLE_HOVER },
    ],
    symbol:
      '<path d="M-95-24h190v48h-190z" fill="#fff" stroke="#000" stroke-width="8" stroke-dasharray="24 10"/>',
    legend: project(15, "Atlantic Av and Myrtle Av platforms (approximate)"),
  },
  {
    id: "pel",
    name: "2022 study's tracks and platforms",
    group: "line",
    style: { ...LABEL, stroke: EARLIER, "stroke-linejoin": "round" },
    parts: [
      { from: "pel-tracks", style: { ...line(EARLIER, 4, "14 6") } },
      { from: "pel-platforms", style: { fill: EARLIER, "fill-opacity": 0.45, "stroke-width": 2 } },
      { from: "pel-curve-radii" }, // whose labels are drawn from other parts of the data
    ],
    symbol: swatch(EARLIER, "40 14"),
    legend: project(34, "2022 study's tracks and platforms"),
  },
  {
    id: "speed-limit",
    name: "50 mph speed limit",
    group: "line",
    style: { ...LABEL, "font-size": 48, fill: "#6b6200" },
    parts: [
      {
        from: "speed-limit",
        style: {
          ...line("#e6d800", 26),
          "stroke-opacity": 0.75,
          "stroke-linecap": "round",
        },
        hover: "50 mph speed limit",
      },
    ],
    symbol: swatch("#e6d800", "", 40),
    legend: project(6, "50 mph speed limit"),
  },
  {
    id: "option-1",
    name: "Noise abatement, Option 1",
    group: "abatement",
    style: { ...LABEL, "font-size": 26, fill: "#000" },
    parts: [],
    symbol: "",
    legend: project(0, "Noise abatement, Option 1"),
  },
  {
    id: "option-1-deck",
    name: "Deck structure",
    group: "abatement",
    parent: "option-1",
    style: DECK,
    hover: "Deck structure",
    symbol: '<path d="M-95-34h190v68h-190z" fill="url(#deck)" stroke="#ff8c00" stroke-width="8"/>',
    legend: project(2, "Deck structure (Option 1)"),
  },
  {
    id: "option-1-reflective",
    name: "Standard reflective noise barrier",
    group: "abatement",
    parent: "option-1",
    style: REFLECTIVE,
    hover: "Standard reflective noise barrier",
    symbol: swatch("#00c2a0"),
    legend: project(3, "Standard reflective noise barrier"),
  },
  {
    id: "option-1-absorptive",
    name: "Standard absorptive noise barrier",
    group: "abatement",
    parent: "option-1",
    style: ABSORPTIVE,
    hover: "Standard absorptive noise barrier",
    symbol: swatch("#00c2a0", "52 16 10 16"),
    legend: project(4, "Standard absorptive noise barrier"),
  },
  {
    id: "option-1-cantilever",
    name: "Cantilever noise barrier",
    group: "abatement",
    parent: "option-1",
    style: CANTILEVER,
    hover: "Cantilever noise barrier",
    symbol: swatch("#38b000"),
    legend: project(5, "Cantilever noise barrier"),
  },
  {
    id: "option-1-names",
    name: "Wall and deck names",
    group: "abatement",
    parent: "option-1",
    parts: [],
    symbol: letters("#000"),
  },
  {
    id: "option-2",
    name: "Noise abatement, Option 2",
    group: "abatement",
    style: { ...LABEL, "font-size": 26, fill: "#000" },
    parts: [],
    off: true,
    symbol: "",
    legend: project(1, "Noise abatement, Option 2 (hidden at first)"),
  },
  {
    id: "option-2-deck",
    name: "Deck structure",
    group: "abatement",
    parent: "option-2",
    style: DECK,
    hover: "Deck structure",
    with: "option-1-deck",
  },
  {
    id: "option-2-reflective",
    name: "Standard reflective noise barrier",
    group: "abatement",
    parent: "option-2",
    style: REFLECTIVE,
    hover: "Standard reflective noise barrier",
    with: "option-1-reflective",
  },
  {
    id: "option-2-absorptive",
    name: "Standard absorptive noise barrier",
    group: "abatement",
    parent: "option-2",
    style: ABSORPTIVE,
    hover: "Standard absorptive noise barrier",
    with: "option-1-absorptive",
  },
  {
    id: "option-2-cantilever",
    name: "Cantilever noise barrier",
    group: "abatement",
    parent: "option-2",
    style: CANTILEVER,
    hover: "Cantilever noise barrier",
    with: "option-1-cantilever",
  },
  {
    id: "option-2-names",
    name: "Wall and deck names",
    group: "abatement",
    parent: "option-2",
    parts: [],
    with: "option-1-names",
  },
  {
    id: "temporal-separation",
    name: "Temporal Separation Alternative",
    group: "line",
    style: { ...LABEL, "font-size": 64, fill: "#c2185b", "stroke-linecap": "butt" },
    parts: [],
    symbol:
      '<path d="M-92-34h184v68h-184z" fill="#ff4d9d" fill-opacity=".1" stroke="#e0007a" stroke-width="12" stroke-dasharray="36 14"/>',
    legend: project(7, "Temporal Separation Alternative"),
  },
  {
    id: "curve-radii",
    name: "Estimated curve radii",
    group: "line",
    style: { ...LABEL, stroke: "#0046c8", "stroke-linejoin": "round" },
    symbol: swatch("#0046c8", "", 24),
    legend: project(8, "Curve with estimated radius"),
  },
  {
    id: "freight-customers",
    name: "Existing freight customers",
    group: "industry",
    style: { "font-weight": "bold", "font-size": PLACE_NAME, fill: SIDING },
    parts: [],
    symbol: swatch(SIDING, "", 30),
    legend: project(31, "Freight customers and sidings, 2020 (MTA 2022 study, Table 12)"),
  },
  placeLayer("shopping", "Malls and shopping centers", 30),
  placeLayer("museum", "Museums", 29),
  placeLayer("library", "Libraries", 28),
  placeLayer("college", "Colleges and universities", 27),
  placeLayer("hospital", "Hospitals", 26),
  placeLayer("ferry", "Ferry landings", 25),
  {
    id: "staging",
    name: "Potential construction staging areas",
    group: "construction",
    style: { fill: "#8d5524", "fill-opacity": 0.8, stroke: "#fff", "stroke-width": 4 },
    hover: "Potential construction staging area (approximate spot)",
    parts: [],
    symbol: '<path d="M-36-36h72v72h-72z" fill="#8d5524"/>',
    legend: project(24, "Potential staging area (approximate)"),
  },
  {
    id: "bridges",
    name: "Bridges in Table 17-3",
    group: "construction",
    style: { ...LABEL, "font-size": 24 },
    parts: [],
  },
  {
    id: "bridges-new",
    name: "New bridge",
    group: "construction",
    parent: "bridges",
    style: { fill: "#7b2cbf" },
    parts: [],
    symbol: diamond("#7b2cbf"),
    legend: project(16, "New bridge (numbers: Table 17-3)"),
  },
  {
    id: "bridges-replace",
    name: "Bridge to be replaced",
    group: "construction",
    parent: "bridges",
    style: { fill: "#d62828" },
    parts: [{ from: "bridges-replace", style: outlined("#d62828") }],
    symbol: diamond("#d62828"),
    legend: project(17, "Bridge to be replaced"),
  },
  {
    id: "bridges-parallel",
    name: "Partial demolition or new parallel bridge",
    group: "construction",
    parent: "bridges",
    style: { fill: "#f77f00" },
    parts: [{ from: "bridges-parallel", style: outlined("#f77f00") }],
    symbol: diamond("#f77f00"),
    legend: project(18, "Partial demolition or new parallel bridge"),
  },
  {
    id: "bridges-modify",
    name: "Bridge to be modified",
    group: "construction",
    parent: "bridges",
    style: { fill: "#577590" },
    parts: [{ from: "bridges-modify", style: outlined("#577590") }],
    symbol: diamond("#577590"),
    legend: project(19, "Bridge to be modified"),
  },
] as const satisfies readonly Layer[];

export type LayerId = (typeof TABLE)[number]["id"];

/** A row of the layer list: its own layer, and those that go with it. */
export type SwitchId = Extract<(typeof TABLE)[number], { symbol: string }>["id"];

export interface KnownLayer extends Layer {
  id: LayerId;
  parent?: LayerId;
  with?: SwitchId;
}

export const LAYERS: readonly KnownLayer[] = TABLE;

export interface Switch extends KnownLayer {
  id: SwitchId;
  symbol: string;
}

const isSwitch = (layer: KnownLayer): layer is Switch => layer.symbol !== undefined;

export const SWITCHES: readonly Switch[] = LAYERS.filter(isSwitch);

/** The layers that a switch works. */
export const switched = (id: SwitchId): LayerId[] => [
  id,
  ...LAYERS.filter((layer) => layer.with === id).map((layer) => layer.id),
];

export const OFF_AT_FIRST: ReadonlySet<LayerId> = new Set(
  LAYERS.filter((layer) => layer.off).map((layer) => layer.id),
);

/** The size of the box that a switch's symbol is drawn in, around 0,0. */
export const symbolSize = (layer: Layer): readonly [number, number] =>
  layer.legend?.box === "deis" ? [680, 340] : [220, 110];

export const DECK_PATTERN =
  '<pattern id="deck" width="26" height="26" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><path d="M0 0v26" stroke="#ff8c00" stroke-width="7"/></pattern>';
