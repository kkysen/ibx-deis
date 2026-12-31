/**
 * `bun site/archived.ts archives.json` puts each document's archived copy in `data/documents.json`.
 * `archives.json` has the Wayback Machine's snapshot of each address, or why there isn't one yet.
 */

import { join } from "node:path";
import documents from "../data/documents.json";
import type { Listed } from "./documents.ts";

const [from] = process.argv.slice(2);
if (!from) throw new Error("usage: bun site/archived.ts archives.json");
const found: Readonly<Record<string, { snapshot?: string; timestamp: string }>> =
  await Bun.file(from).json();
const listed: Record<string, Listed> = documents;
for (const [id, document] of Object.entries(listed)) {
  const { snapshot, timestamp } = found[`https://www.mta.info/document/${id}`] ?? {};
  if (snapshot && timestamp) document.archived = timestamp;
  else if (!document.archived) console.log(`no copy of ${id}, ${document.name}`);
}
await Bun.write(
  join(import.meta.dir, "../data/documents.json"),
  `${JSON.stringify(listed, null, 2)}\n`,
);
