import { afterAll, expect, test } from "bun:test";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { inflateRawSync } from "node:zlib";
import { type Documents, FILE_NAMES, type Geo, wordsOf, writeData } from "./data.ts";
import { zip } from "./zip.ts";

const folder = await mkdtemp(join(tmpdir(), "ibx-data-"));
afterAll(() => rm(folder, { recursive: true }));

const documents = Bun.TOML.parse(
  await Bun.file(join(import.meta.dir, "..", "data", "sources.toml")).text(),
) as Documents;
const build = {
  website: "https://example.org/",
  version: "0.1.2",
  commit: "abc",
  commit_date: "2027-01-01T00:00:00Z",
  modified: false,
};
const tables = new Map(
  ["forecasts.json", "forecasts.csv"].map((name) => [name, new TextEncoder().encode(name)]),
);
const geo: Geo = {
  fit_error_ft: 1.3,
  files: Object.fromEntries(
    FILE_NAMES.filter((name) => !tables.has(name)).map((name) => [
      name.replace(".geojson", ""),
      [
        {
          type: "Feature",
          geometry: { type: "Point", coordinates: [-73.9, 40.7] },
          properties: { layer: "platforms", approximate: false },
        },
      ],
    ]),
  ),
};

test("the index lists every file, and each is there", async () => {
  const index = await writeData(folder, geo, tables, documents, build);
  expect(index.files.map(({ path }) => path)).toEqual(FILE_NAMES);
  for (const { path, bytes, url, title, description, processing } of index.files) {
    expect(Bun.file(join(folder, path)).size).toBe(bytes);
    expect(url).toBe(`https://example.org/data/${path}`);
    for (const words of [title, description, processing]) expect(words).not.toBe("");
  }
  expect(index.accuracy).toContain("1.3 feet");
  const platforms = await Bun.file(join(folder, "ibx-platforms.geojson")).json();
  expect(platforms.features[0].properties).toEqual({
    layer: "platforms",
    layer_name: "IBX platforms",
    title: "IBX platform",
    source:
      "DEIS Appendix 11C: Operational Noise and Vibration Illustrative Impacts; DEIS Appendix 11E: Noise Abatement Figures",
    approximate: false,
  });
});

test("a file that nothing describes is refused", () => {
  const more = { ...geo, files: { ...geo.files, mystery: [] } };
  expect(writeData(folder, more, tables, documents, build)).rejects.toThrow("mystery");
});

test("layers have the map's names", () => {
  expect(wordsOf("freight-tracks-under").layer_name).toBe("Freight tracks");
  expect(wordsOf("option-2-deck").layer_name).toBe("Deck structure");
  expect(wordsOf("bus-stops")).toEqual({});
});

test("a ZIP has what went in", () => {
  const made = Buffer.from(zip(new Map([["a.txt", Buffer.from("hello hello hello")]])));
  expect(made.readUInt32LE(0)).toBe(0x04034b50);
  const start = 30 + made.readUInt16LE(26);
  const packed = made.subarray(start, start + made.readUInt32LE(18));
  expect(inflateRawSync(packed).toString()).toBe("hello hello hello");
});
