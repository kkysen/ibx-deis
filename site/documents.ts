/** The MTA's documents that the map comes from, and which of them each layer does. */

import documents from "../data/documents.json";
import type { GroupId, SwitchId } from "../map/layers.ts";

/** A document as `data/documents.json` has it, by its number in the MTA's addresses. */
export interface Listed {
  name: string;
  title: string;
  archived?: string; // when the Wayback Machine copied it, as in its addresses: `20260518002024`
}

export type DocumentId = keyof typeof documents;
export const DOCUMENTS: Readonly<Record<DocumentId, Listed>> = documents;

/** A document, or a page of its PDF, counted from 1. */
export interface Citation {
  document: DocumentId;
  page?: number;
}

const cited = (document: DocumentId, page?: number): Citation =>
  page === undefined ? { document } : { document, page };

export const STUDY: DocumentId = "114891";
export const TRANSIT: DocumentId = "229956";
const NOISE_MAPS = [cited("229991"), cited("230061")]; // the sheets in `data/sheets.toml`

/** What a group's layers come from, except for those with sources of their own below. */
export const GROUP_SOURCES: Readonly<Partial<Record<GroupId, readonly Citation[]>>> = {
  line: NOISE_MAPS,
  noise: NOISE_MAPS,
  abatement: [cited("230061"), cited("229781", 25)], // Tables 11-12 and 11-13 say what kind some are
  property: [cited("229756", 47)], // Table 6-21
  construction: [cited("229816", 13)], // Table 17-3
  tunnels: [cited("229841", 280)],
  base: NOISE_MAPS,
};

export const LAYER_SOURCES: Readonly<Partial<Record<SwitchId, readonly Citation[]>>> = {
  "speed-limit": [cited("230061", 33)],
  "study-tracks": [cited(STUDY, 993), cited("229756", 37)], // Figure 6-1
  pel: [cited(STUDY, 992)],
  "temporal-separation": [cited("229706", 39)],
  staging: [cited("229816", 7)], // Figures 17-2 to 17-4
  "eny-tunnel": [cited(STUDY, 1009)],
  "eny-tracks": [cited("229991", 15), cited("229756", 42), cited(STUDY, 1009)], // Figure 6-6
  // Atlantic Av's is in the scoping document's table of stations.
  // Myrtle Av's is a guess, from where Chapter 8 puts the station and how the noise maps and Figure 6-8 draw its tracks.
  "estimated-platforms": [
    cited("229686", 26),
    cited("229766", 30),
    cited("229991"),
    cited("229756", 44),
  ],
  "bus-routes": [cited(TRANSIT, 6)], // Table 5D-1
  "freight-customers": [cited(STUDY, 64)], // Table 12
};

/** The average weekday riders of each station, in Table 5D-2. */
export const WEEKDAY_SOURCE = cited("229741", 6);
/** The riders of each LIRR station in 2024, in Table 5D-6, and why it has no forecasts. */
export const LIRR_SOURCE = cited("229741", 9);
export const NO_LIRR_FORECASTS = cited(TRANSIT, 14);

const at = (page?: number) => (page === undefined ? "" : `#page=${page}`);

export const addressOf = ({ document, page }: Citation): string =>
  `https://www.mta.info/document/${document}${at(page)}`;

/** The Wayback Machine's copy of a document, if there is one, and its date. */
export function archiveOf(citation: Citation): { href: string; date: string } | undefined {
  const { archived } = DOCUMENTS[citation.document];
  const [, year, month, day] = /^(\d{4})(\d\d)(\d\d)\d{6}$/.exec(archived ?? "") ?? [];
  if (!archived || !year || !month || !day) return undefined;
  const date = new Date(`${year}-${month}-${day}T00:00:00Z`).toLocaleDateString("en-US", {
    dateStyle: "medium",
    timeZone: "UTC",
  });
  return { href: `https://web.archive.org/web/${archived}/${addressOf(citation)}`, date };
}
