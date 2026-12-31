import { expect, test } from "bun:test";
import type { LayerId } from "../map/layers.ts";
import type { Forecasts, Load, Point, Station, Studied, Way } from "../map/mapdata.ts";
import {
  busesNear,
  busesOf,
  changesAt,
  fullness,
  loadsOf,
  pagesOf,
  subjectOf,
  toggled,
  whensOf,
} from "./forecasts.ts";
import { LEADS, WAY } from "./strings.ts";

const way = (code: string): Way => ({
  code,
  kind: "stairs",
  without: {},
  built: {},
  pages: { "2035": 18 },
});
const studied = (name: string, at: Point, more: Partial<Studied> = {}): Studied => ({
  name,
  names: [name],
  at: [at],
  routes: ["L"],
  ibx: "Here",
  weekday: 100,
  transfers: [],
  ways: [way("S1"), way("S2")],
  doorways: [],
  ...more,
});
const load = (route: string, direction: Load["direction"]): Load => ({
  route,
  direction,
  riders: {},
  pages: {},
});
const FORECASTS: Forecasts = {
  stations: [
    studied("8 Av", [0, 0], { doorways: [{ at: [50, 0], code: "S2", certain: false }] }),
    studied("62 St/New Utrecht Av", [5000, 0], { names: ["62 St", "New Utrecht Av"] }),
  ],
  lirr: [{ name: "East New York", riders: 305714 }],
  subway: [],
  buses: [load("B11", "W"), load("B6", "W"), load("B6", "E"), load("B70", "N")],
  near: { Here: ["B11", "B6"] },
};
const IBX: Station[] = [
  { name: "Here", at: [0, 100], optional: false },
  { name: "There", at: [9000, 100], optional: false },
];
const find = (title: string, layer: LayerId, spot: Point) =>
  subjectOf({ title, layers: [layer] }, spot, FORECASTS, IBX);

test("an entrance has only its own stair, and the rest of a station has all of them", () => {
  const title = "8 Av: Stair, NW corner";
  expect(find(title, "existing-entrances", [55, 5])).toMatchObject({
    kind: "entrance",
    way: { code: "S2" },
    certain: false,
  });
  expect(find(title, "existing-entrances", [-60, 0])).toBeNull(); // not one that's known
  expect(find("8 Av: Elevator", "existing-elevators", [50, 0])).toBeNull();
  expect(find("36 St: Stair", "existing-entrances", [0, 0])).toBeNull();
  expect(find("8 Av - Island Platform", "existing-platforms", [50, 0])?.kind).toBe("subway");
});

test("a station is found by any of its names, but not by one that only starts the same", () => {
  expect(find("New Utrecht Av", "existing-boxes", [5000, 9])?.name).toBe("62 St/New Utrecht Av");
  expect(find("8 Avenue", "existing-boxes", [0, 0])).toBeUndefined();
  expect(find("8 Av", "existing-boxes", [4000, 0])).toBeUndefined(); // another with the same name
  expect(find("8 Av", "streets", [0, 0])).toBeUndefined();
});

test("an LIRR station has its ridership, if the DEIS does", () => {
  const found = { kind: "lirr" as const, name: "East New York (LIRR)", riders: 305714 };
  for (const layer of ["existing-lirr-names", "existing-platforms"] as const) {
    expect(find("East New York (LIRR)", layer, [0, 0])).toEqual(found);
  }
  expect(find("Nostrand Avenue (LIRR)", "existing-lirr-names", [0, 0])).toBeUndefined();
  expect(find("LIRR Atlantic Branch", "existing-lirr-names", [0, 0])).toBeUndefined();
});

test("anything of an IBX station is about the nearest one", () => {
  expect(find("IBX platform", "platforms", [8000, 0])).toEqual({ kind: "ibx", name: "There" });
});

test("a street has all of its buses", () => {
  expect(find("B6, B44+, and Q53+ buses", "bus-routes", [0, 0])).toMatchObject({
    kind: "buses",
    routes: ["B6", "B44+", "Q53+"],
  });
  expect(loadsOf(FORECASTS.buses, ["B70", "B11"]).map(({ route }) => route)).toEqual([
    "B11",
    "B70",
  ]);
});

test("an IBX station has the buses near it highlighted, and a street its own", () => {
  expect(busesOf(FORECASTS, { kind: "ibx", name: "Here" })).toEqual(["B11", "B6"]);
  expect(busesOf(FORECASTS, { kind: "ibx", name: "There" })).toEqual([]);
  expect(busesOf(FORECASTS, { kind: "buses", name: "B70 bus", routes: ["B70"] })).toEqual(["B70"]);
});

test("buses are in the order of their numbers", () => {
  const found = busesNear(FORECASTS, "Here").map(({ route, direction }) => route + direction);
  expect(found).toEqual(["B6E", "B6W", "B11W"]);
  expect(busesNear(FORECASTS, "There")).toEqual([]);
});

test("a line's two directions are one row", () => {
  const each = { station: "8th Ave", routes: ["N"], riders: {}, pages: {} };
  const [north, south] = [
    { ...each, direction: "N" as const },
    { ...each, direction: "S" as const },
  ];
  const at = studied("8 Av", [0, 0], { transfers: [north, south] });
  expect(changesAt([at])).toEqual([{ studied: at, routes: ["N"], north, south }]);
});

test("numbers and codes are written for people", () => {
  expect(fullness({ ins: 1, outs: 2, ratio: 1.56, grade: "E" })).toBe("156% E");
  expect(pagesOf([way("S1"), way("S2")], ["2035"])).toEqual([18]);
  expect(LEADS("SB-Man")).toBe("Southbound (Manhattan)");
  expect(LEADS("down to exit")).toBe("Down to exit");
  expect(WAY("stairs", "S1/M1")).toBe("Stairs S1/M1");
  expect(WAY("stairs", "New A/C Platform Stair")).toBe("New A/C Platform Stair");
});

test("a year or rush hour can be turned on beside another, but the last one stays on", () => {
  const years = ["2035", "2050"] as const;
  expect(toggled(years, ["2050"], "2035")).toEqual(["2035", "2050"]);
  expect(toggled(years, years, "2035")).toEqual(["2050"]);
  expect(toggled(years, ["2050"], "2050")).toEqual(["2050"]);
  expect(whensOf({ years, peaks: ["am"] })).toEqual([
    { year: "2035", peak: "am" },
    { year: "2050", peak: "am" },
  ]);
});
