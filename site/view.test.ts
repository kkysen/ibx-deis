import { expect, test } from "bun:test";
import type { Box } from "../map/boxes.ts";
import type { Station } from "../map/mapdata.ts";
import {
  alongLine,
  fromHash,
  HIDDEN_AT_FIRST,
  pictureSize,
  type State,
  scaleBar,
  sheetOf,
  stationInView,
  toHash,
  viewOf,
} from "./view.ts";

const STATIONS: Station[] = [
  { name: "Middle", at: [100, 500], optional: false },
  { name: "Queens Blvd", at: [200, 100], optional: true },
  { name: "8 Av", at: [0, 900], optional: false },
];

test("an address brings back the same view", () => {
  const state: State = {
    view: { at: [100, 200], span: 3000 },
    station: "8-av",
    sheet: true,
    selected: { at: [101.5, 200.3], reach: 7.1 },
    hidden: new Set(["streets", "severe", "option-2"] as const),
    detailed: true,
  };
  expect(fromHash(`#${toHash(state)}`, STATIONS)).toEqual(state);
});

test("an address with nonsense in it still opens", () => {
  const state = fromHash(
    "#view=1,x,3&station=nowhere&sheet=1&selected=1,2,-3&hide=streets,nothing",
    STATIONS,
  );
  expect(state).toEqual({ hidden: new Set([...HIDDEN_AT_FIRST, "streets"]) });
  expect(fromHash("", STATIONS)).toEqual({ hidden: HIDDEN_AT_FIRST });
  expect(fromHash("#view=1,2,0", STATIONS).view).toBeUndefined();
});

test("only one noise abatement option shows at a time", () => {
  const others = [...HIDDEN_AT_FIRST].filter((id) => id !== "option-2");
  const { hidden } = fromHash("#show=option-2", STATIONS);
  expect(hidden).toEqual(new Set([...others, "option-1"] as const));
  expect(fromHash("#hide=option-1", STATIONS).hidden).toEqual(
    new Set([...HIDDEN_AT_FIRST, "option-1"] as const),
  );
});

test("stations go from south to north", () => {
  const names = alongLine(STATIONS).map((station) => station.name);
  expect(names).toEqual(["8 Av", "Middle", "Queens Blvd"]);
});

test("a station's map is the one it's nearest to the middle of", () => {
  const station = { name: "Here", at: [100, 50] as [number, number], optional: false };
  const [first, second] = [[0, 0, 110, 100] as const, [40, 0, 150, 100] as const];
  expect(sheetOf(station, [first, second])).toEqual(second);
  expect(sheetOf(station, [[200, 0, 300, 100]])).toBeUndefined();
  expect(viewOf([0, 0, 200, 100], [400, 400])).toEqual({ at: [100, 50], span: 200 });
});

test("pictures keep the shape of their area", () => {
  expect(pictureSize([0, 0, 200, 100], 4000)).toEqual([4000, 2000]);
  expect(pictureSize([0, 0, 100, 200], 4000)).toEqual([2000, 4000]);
});

test("the scale bar is a round length that fits", () => {
  expect(scaleBar(1, 140)).toEqual({ feet: 100 });
  expect(scaleBar(4, 140)).toEqual({ feet: 500 });
  expect(scaleBar(100, 140)).toEqual({ feet: 10560, miles: 2 });
});

test("the station in the middle is the nearest one on the screen of a map that's zoomed in", () => {
  const found = (span: number, area: Box) =>
    stationInView({ at: [140, 350], span }, area, STATIONS, 1000)?.name;
  expect(found(600, [-160, 50, 440, 650])).toBe("Middle");
  expect(found(600, [150, 50, 440, 650])).toBe("Queens Blvd");
  expect(found(100, [90, 300, 190, 400])).toBeUndefined();
  expect(found(2000, [-860, -650, 1140, 1350])).toBeUndefined();
});
