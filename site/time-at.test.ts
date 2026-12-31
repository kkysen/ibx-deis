import { expect, test } from "bun:test";
import { TimeAt, zoomLevel } from "./time-at.ts";

test("time is counted at the zoom level it was spent at", () => {
  const time = new TimeAt(0, true, "64");
  time.zoomed(5000, "2");
  time.zoomed(6000, "2");
  time.zoomed(20_000, "1");
  expect(time.take(21_000)).toEqual({
    visible_seconds: 21,
    active_seconds: 21,
    zoom_seconds: { "64": 5, "2": 15, "1": 1 },
    zoom_most: "2",
  });
  expect(time.take(21_000)).toBeUndefined();
});

test("a page that's left open or hidden isn't being looked at", () => {
  const time = new TimeAt(0, true, "4");
  expect(time.take(100_000)).toMatchObject({ visible_seconds: 100, active_seconds: 30 });
  expect(time.take(200_000)).toBeUndefined();
  time.shown(200_000, false);
  time.shown(500_000, true);
  time.used(501_000);
  // The time that it was open without being used still counts as visible.
  expect(time.take(502_000)).toMatchObject({ visible_seconds: 102, active_seconds: 2 });
});

test("zoom levels are powers of 2", () => {
  expect([0.26, 1, 1.5, 47].map(zoomLevel)).toEqual(["0.25", "1", "2", "64"]);
});
