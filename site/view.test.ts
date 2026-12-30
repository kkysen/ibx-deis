import { expect, test } from "bun:test";
import type { Station } from "../map/mapdata.ts";
import {
  alongLine,
  fromHash,
  HIDDEN_AT_FIRST,
  pictureSize,
  type State,
  scaleBar,
  sheetOf,
  toHash,
  viewOf,
} from "./view.ts";

const STATIONS: Station[] = [
  { name: "Middle", at: [100, 500], optional: false },
  { name: "Queens Boulevard", at: [200, 100], optional: true },
  { name: "8th Avenue", at: [0, 900], optional: false },
];

test("an address brings back the same view", () => {
  const state: State = {
    view: { at: [100, 200], span: 3000 },
    station: "8th-avenue",
    sheet: true,
    hidden: new Set(["streets", "severe"] as const),
  };
  expect(fromHash(`#${toHash(state)}`, STATIONS)).toEqual(state);
});

test("an address with nonsense in it still opens", () => {
  const state = fromHash("#view=1,x,3&station=nowhere&sheet=1&hide=streets,nothing", STATIONS);
  expect(state).toEqual({ hidden: new Set([...HIDDEN_AT_FIRST, "streets"]) });
  expect(fromHash("", STATIONS)).toEqual({ hidden: HIDDEN_AT_FIRST });
  expect(fromHash("#view=1,2,0", STATIONS).view).toBeUndefined();
});

test("stations go from south to north", () => {
  const names = alongLine(STATIONS).map((station) => station.name);
  expect(names).toEqual(["8th Avenue", "Middle", "Queens Boulevard"]);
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
