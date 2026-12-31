import { expect, test } from "bun:test";
import { SWITCHES } from "../map/layers.ts";
import {
  addressOf,
  archiveOf,
  DOCUMENTS,
  type DocumentId,
  GROUP_SOURCES,
  LAYER_SOURCES,
} from "./documents.ts";

test("every layer has a document that it comes from, except those from elsewhere", () => {
  const elsewhere = SWITCHES.filter(({ id, group }) => !LAYER_SOURCES[id] && !GROUP_SOURCES[group])
    .map(({ id }) => id)
    .filter((id) => !/^(existing|places)-/.test(id));
  expect(elsewhere).toEqual(["industrial-zones"]);
});

test("an archived copy is of the same page, and only some documents have one", () => {
  const cited = { document: "114891", page: 64 } as const;
  expect(addressOf(cited)).toBe("https://www.mta.info/document/114891#page=64");
  expect(archiveOf(cited)).toEqual({
    href: "https://web.archive.org/web/20260518002024/https://www.mta.info/document/114891#page=64",
    date: "May 18, 2026",
  });
  for (const document of Object.keys(DOCUMENTS) as DocumentId[]) {
    expect(archiveOf({ document }) !== undefined).toBe(DOCUMENTS[document].archived !== undefined);
  }
});
