/**
 * The files in `data/` on the website, for other programs to use.
 *
 * Their addresses never change, unlike those of the files that the page itself loads.
 * `ibx_deis/publish.py` makes what's in them, and this adds the names that the map has for things,
 * where each file is from, and an index of them all.
 */

import { join } from "node:path";
import { type KnownLayer, LAYERS, SWITCHES } from "../map/layers.ts";
import written from "./data-words.json";
import { SWITCHES as NAMES } from "./strings.ts";
import { zip } from "./zip.ts";

type Value = string | number | boolean | readonly string[];

export interface Feature {
  type: "Feature";
  geometry: { type: string; coordinates: unknown };
  properties: Readonly<Record<string, Value>> & { layer: string };
}

/** `geo.json`, as `ibx_deis/publish.py` has it. */
export interface Geo {
  fit_error_ft: number;
  files: Readonly<Record<string, readonly Feature[]>>;
}

/** What's in `data/sources.toml` about the MTA's documents. */
export interface Documents {
  document: readonly { id: string; title: string }[];
}

interface License {
  name: string;
  url: string;
}

interface Source {
  name: string;
  url: string;
  credit: string;
  license: License | null; // if it states one
  note?: string;
}

interface Kind {
  sources: readonly string[]; // names in `SOURCES`, or the ids of documents
  layers?: Readonly<Record<string, readonly string[]>>; // whose sources aren't all of those
}

export interface Entry {
  path: string;
  url: string;
  title: string;
  description: string;
  processing: string;
  format: "GeoJSON" | "JSON" | "CSV";
  media_type: string;
  sources: readonly Source[];
  credit: string;
  license: License | null;
  license_note?: string;
  features?: number;
  layers?: Readonly<Record<string, number>>; // how many features each has
}

export interface Index {
  name: string;
  about: string;
  website: string;
  repository: string;
  commit: string;
  commit_date: string;
  modified: boolean; // whether the build had changes that aren't in the commit
  version: string;
  coordinates: string;
  accuracy: string;
  archive: string;
  files: readonly (Entry & { bytes: number })[];
  build_inputs: readonly string[];
}

export type Build = Pick<Index, "commit" | "commit_date" | "modified" | "version" | "website">;

const REPO = "https://github.com/kkysen/ibx-deis";
const ODBL: License = {
  name: "Open Database License (ODbL) 1.0",
  url: "https://opendatacommons.org/licenses/odbl/1-0/",
};
const MTA = "Metropolitan Transportation Authority (MTA)";
const NYC = "City of New York";

const SOURCES = {
  osm: {
    name: "OpenStreetMap",
    url: "https://www.openstreetmap.org/copyright",
    credit: "© OpenStreetMap contributors",
    license: ODBL,
  },
  app: {
    name: "MTA app",
    url: "https://play.google.com/store/apps/details?id=info.mta.mymta",
    credit: MTA,
    license: null,
  },
  stations: {
    name: "MTA Subway Stations",
    url: "https://data.ny.gov/d/39hk-dx4f",
    credit: MTA,
    license: null,
  },
  entrances: {
    name: "MTA Subway Entrances and Exits: 2024",
    url: "https://data.ny.gov/d/i9wp-a4ja",
    credit: MTA,
    license: null,
  },
  "bus-routes": {
    name: "MTA Bus Routes",
    url: "https://data.ny.gov/d/bzwk-3hb4",
    credit: MTA,
    license: null,
  },
  "bus-stops": {
    name: "MTA Bus Stops",
    url: "https://data.ny.gov/d/2ucp-7wg5",
    credit: MTA,
    license: null,
  },
  pluto: {
    name: "MapPLUTO",
    url: "https://www.nyc.gov/content/planning/pages/resources/datasets/mappluto-pluto-change",
    credit: `${NYC}, Department of City Planning`,
    license: null,
  },
  planimetric: {
    name: "NYC Planimetric Database: Transportation Structures",
    url: "https://data.cityofnewyork.us/d/r9cu-9r7b",
    credit: NYC,
    license: null,
  },
  boroughs: {
    name: "Borough Boundaries",
    url: "https://data.cityofnewyork.us/d/gthc-hcne",
    credit: `${NYC}, Department of City Planning`,
    license: null,
  },
  counties: {
    name: "TIGERweb Generalized ACS 2023, State and County",
    url: "https://tigerweb.geo.census.gov/arcgis/rest/services/Generalized_ACS2023/State_County/MapServer",
    credit: "U.S. Census Bureau",
    license: null,
  },
  zones: {
    name: "Industrial Business Zones",
    url: "https://edc.nyc/industry/industrial-and-manufacturing",
    credit: "New York City Economic Development Corporation (NYCEDC)",
    license: null,
    note: written.zones,
  },
} as const satisfies Record<string, Source>;

const STUDY = "114891";
const CHAPTER_6 = "229756";
const CHAPTER_17 = "229816";
const TUNNEL = "229841"; // Appendix 2A
const TRANSIT = "229956"; // Appendix 5D
const NOISE = "229991"; // Appendix 11C
const ABATEMENT = "230061"; // Appendix 11E
const MAPS = [NOISE, ABATEMENT]; // what the joined map is made of

export type FileName = keyof typeof written.files;

const KINDS: Record<FileName, Kind> = {
  "ibx-stations.geojson": { sources: MAPS },
  "ibx-tracks.geojson": {
    sources: [...MAPS, STUDY],
    layers: {
      "ibx-tracks": MAPS,
      "ibx-tracks-under": MAPS,
      "freight-tracks": MAPS,
      "freight-tracks-under": MAPS,
      "study-tracks": [STUDY],
      "study-freight": [STUDY],
    },
  },
  "ibx-platforms.geojson": {
    sources: [...MAPS, STUDY],
    layers: { platforms: MAPS, "platforms-estimated": MAPS, "eny-platform": [STUDY] },
  },
  "ibx-facilities.geojson": { sources: MAPS },
  "curves.geojson": { sources: MAPS },
  "speed-limit.geojson": { sources: [ABATEMENT] },
  "temporal-separation.geojson": { sources: ["osm"] },
  "tunnels.geojson": {
    sources: [STUDY, TUNNEL],
    layers: {
      "eny-tunnel": [STUDY],
      "eny-tunnel-walls": [STUDY],
      "tunnel-works": [TUNNEL],
      "tunnel-buildings": [TUNNEL],
      "tunnel-tracks": [TUNNEL],
    },
  },
  "noise-impacts.geojson": { sources: MAPS },
  "noise-walls.geojson": { sources: [ABATEMENT] },
  "property.geojson": { sources: [CHAPTER_6, "pluto"] },
  "staging.geojson": { sources: [CHAPTER_17] },
  "bridges.geojson": { sources: [CHAPTER_17, "osm"] },
  "bridge-outlines.geojson": { sources: [CHAPTER_17, "planimetric"] },
  "study-2022.geojson": { sources: [STUDY] },
  "base-map.geojson": { sources: MAPS },
  "labels.geojson": { sources: [...MAPS, "osm"] },
  "forecasts.json": { sources: [TRANSIT, "stations", "entrances", "bus-stops"] },
  "forecasts.csv": { sources: [TRANSIT] },
  "app-station-outlines.geojson": { sources: ["app"] },
  "app-platforms.geojson": { sources: ["app"] },
  "app-tracks.geojson": { sources: ["app"] },
  "app-entrances.geojson": { sources: ["app"] },
  "subway-stations.geojson": { sources: ["stations"] },
  "subway-entrances.geojson": { sources: ["entrances", "app"] },
  "bus-routes.geojson": { sources: ["bus-routes"] },
  "bus-stops.geojson": { sources: ["bus-stops"] },
  "nyc-bridges.geojson": { sources: ["planimetric"] },
  "industrial-zones.geojson": { sources: ["zones"] },
  "shore.geojson": { sources: ["boroughs", "counties"] },
  "land.geojson": { sources: ["boroughs", "counties"] },
  "water.geojson": { sources: ["boroughs", "counties"] },
  "osm-rail.geojson": { sources: ["osm"] },
  "osm-streets.geojson": { sources: ["osm"] },
  "osm-buildings.geojson": { sources: [...MAPS, "osm"] },
  "osm-freight.geojson": { sources: [STUDY, "osm"] },
  "osm-places.geojson": { sources: ["osm"] },
};

export const FILE_NAMES = Object.keys(KINDS) as FileName[];
export const ARCHIVE = "ibx-deis-data.zip";
const INDEX = "index.json";
const FORMATS = {
  geojson: { format: "GeoJSON", media_type: "application/geo+json" },
  json: { format: "JSON", media_type: "application/json" },
  csv: { format: "CSV", media_type: "text/csv" },
} as const;
/** Settings and tables for the build, which are in the repo as they are. */
const INPUTS = [
  "bridges.toml",
  "curves.toml",
  "deis-stations.toml",
  "drawings.toml",
  "freight-customers.toml",
  "labels.toml",
  "sheets.toml",
  "sources.toml",
  "stations.toml",
  "track_details.toml",
];

/** What the map calls the things in a layer of its data, and their hover text if they have none. */
export function wordsOf(layer: string): { layer_name?: string; title?: string } {
  const isIts = ({ id, parts }: KnownLayer) =>
    parts?.some(({ from }) => from === layer) || id === layer;
  const its = LAYERS.find(isIts);
  if (!its) return {};
  const shown = SWITCHES.find(({ id }) => id === (its.with ?? its.id));
  const title = its.parts?.find(({ from }) => from === layer)?.hover ?? its.hover;
  return { ...(shown && { layer_name: NAMES[shown.id] }), ...(title && { title }) };
}

const isKnown = (id: string): id is keyof typeof SOURCES => id in SOURCES;

function source(id: string, documents: Documents): Source {
  if (isKnown(id)) return SOURCES[id];
  const found = documents.document.find((document) => document.id === id);
  if (!found) throw new Error(`no document is numbered ${id}`);
  return {
    name: found.title,
    url: `https://www.mta.info/document/${id}`,
    credit: MTA,
    license: null,
  };
}

function entry(name: FileName, site: string, documents: Documents): Entry {
  const sources = KINDS[name].sources.map((id) => source(id, documents));
  const license = sources.find((each) => each.license)?.license ?? null;
  const extension = name.slice(name.lastIndexOf(".") + 1) as keyof typeof FORMATS;
  return {
    path: name,
    url: `${site}data/${name}`,
    ...written.files[name],
    ...FORMATS[extension],
    sources,
    credit: [...new Set(sources.map(({ credit }) => credit))].join("; "),
    license,
    ...(!license && { license_note: written.unknownLicense }),
  };
}

function counts(features: readonly Feature[]): Record<string, number> {
  const out: Record<string, number> = {};
  for (const { properties } of features) out[properties.layer] = (out[properties.layer] ?? 0) + 1;
  return out;
}

/** One file's features, with the names and documents of their layers. */
function collection(name: FileName, features: readonly Feature[], about: Entry, from: Documents) {
  const documents = (layer: string) =>
    (KINDS[name].layers?.[layer] ?? KINDS[name].sources)
      .filter((id) => !isKnown(id))
      .map((id) => source(id, from).name)
      .join("; ");
  const layers = Object.keys(counts(features));
  const shared = new Map(
    layers.map((layer) => {
      const document = documents(layer);
      return [layer, { ...wordsOf(layer), ...(document && { source: document }) }];
    }),
  );
  return {
    type: "FeatureCollection",
    metadata: about,
    features: features.map(({ properties: { layer, ...own }, ...each }) => ({
      ...each,
      properties: { layer, ...shared.get(layer), ...own },
    })),
  };
}

/** Writes every file, the index of them, and a ZIP of all that. `tables` has those that are ready. */
export async function writeData(
  folder: string,
  geo: Geo,
  tables: ReadonlyMap<string, Uint8Array>,
  documents: Documents,
  build: Build,
): Promise<Index> {
  const extra = Object.keys(geo.files).filter((name) => !(`${name}.geojson` in KINDS));
  if (extra.length) throw new Error(`nothing says what these are: ${extra.join(", ")}`);
  const made = new Map<string, Uint8Array>();
  const files: Index["files"][number][] = [];
  for (const name of FILE_NAMES) {
    let about = entry(name, build.website, documents);
    let bytes = tables.get(name);
    if (!bytes) {
      const features = geo.files[name.replace(".geojson", "")];
      if (!features?.length) throw new Error(`there's nothing for ${name}`);
      about = { ...about, features: features.length, layers: counts(features) };
      bytes = Buffer.from(JSON.stringify(collection(name, features, about, documents)));
    }
    made.set(name, bytes);
    files.push({ ...about, bytes: bytes.length });
  }
  const index: Index = {
    name: "IBX DEIS Map data",
    about: written.about,
    ...build,
    repository: REPO,
    coordinates: "WGS 84 longitude and latitude (EPSG:4326)",
    accuracy: written.accuracy.replace("{feet}", String(geo.fit_error_ft)),
    archive: `${build.website}data/${ARCHIVE}`,
    files,
    build_inputs: INPUTS.map((name) => `${REPO}/blob/${build.commit}/data/${name}`),
  };
  made.set(INDEX, Buffer.from(`${JSON.stringify(index, null, 2)}\n`));
  for (const [name, bytes] of made) await Bun.write(join(folder, name), bytes);
  await Bun.write(join(folder, ARCHIVE), zip(made));
  return index;
}
