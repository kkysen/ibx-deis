import { describe, expect, test } from "bun:test";
import { away, type Box, bounds, pathBox, touches } from "./boxes.ts";
import { ink } from "./ink.ts";
import { LAYERS, type Layer, type LayerId, LIFT, STAIRS, SWITCHES, switched } from "./layers.ts";
import { LEGEND_BOXES } from "./legends.ts";
import {
  type Label,
  MARK_LAYERS,
  type MapData,
  type Mark,
  type Point,
  SHAPE_LAYERS,
  type Station,
  type Stop,
} from "./mapdata.ts";
import {
  edges,
  isStationName,
  PLACE_REACH,
  place,
  placeNames,
  placeStops,
  STOP_LINE,
  spread,
} from "./place.ts";
import { render } from "./render.ts";
import { tagsAlong } from "./tags.ts";
import { ends, outline, simplify } from "./temporal.ts";
import { boldWidth } from "./text.ts";
import { tiled } from "./tiles.ts";

const MAP: MapData = {
  width: 28736,
  height: 30000,
  feet_per_pixel: 1.5638,
  shapes: {
    "ibx-tracks": [{ d: "M100 100l10 0 0 10z" }, { d: "M5000 5000l10 0 0 10z" }],
    buildings: [{ d: "M200 200l10 0 0 10z" }],
    "property-full": [{ d: "M100 100L120 100L120 120z", title: 'A & B <"1">' }],
    "tunnel-works": [{ d: "M100 100L120 100", title: "Proposed tunnel wall" }],
  },
  marks: {
    severe: [{ at: [150, 150], radius: 9 }],
    "option-1-names": [{ at: [300, 300], label: "NW1" }],
    "bridges-new": [{ at: [300, 300], label: "1", title: "1. Bridge", approximate: true }],
  },
  labels: [
    { text: "1st Avenue", at: [100, 400], angle: 0, size: 36, length: 200, bold: false },
    { text: "Far Avenue", at: [9000, 9000], angle: 0, size: 36, length: 200, bold: false },
  ],
  stations: [{ name: "Here", at: [150, 150], optional: false }],
  sheets: [],
  stops: [{ name: "36 St", at: [600, 600], system: "subway", routes: ["D", "N"] }],
  curves: [],
  study_curves: [],
  temporal_separation: {
    line: [
      [7000, 7000],
      [8000, 7000],
      [9000, 7500],
    ],
    starts: "A",
    ends: "B",
  },
  forecasts: { stations: [], lirr: [], subway: [], buses: [], near: {} },
  corridor: [],
};

describe("the layer table", () => {
  test("covers every layer in the map data", () => {
    const table: readonly Layer[] = LAYERS;
    const drawn = new Set(
      table.flatMap(({ id, parts }) => [id, ...(parts ?? []).map((p) => p.from)]),
    );
    expect([...SHAPE_LAYERS, ...MARK_LAYERS].filter((id) => !drawn.has(id))).toEqual([]);
  });

  test("has no repeated ids", () => {
    const ids = LAYERS.map((layer) => layer.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  test("gives every layer one switch, apart from those that only hold others", () => {
    const ids = SWITCHES.flatMap((layer) => switched(layer.id));
    expect(new Set(ids).size).toBe(ids.length);
    const holders = LAYERS.filter((layer) => !ids.includes(layer.id)).map((layer) => layer.id);
    expect(holders).toEqual(["property", "existing-rail", "bridges"]);
  });

  test("gives each row of a legend one place", () => {
    const places = SWITCHES.flatMap(({ legend }) => {
      if (!legend) return [];
      return [
        legend.box === "deis" ? `deis ${legend.column} ${legend.row}` : `project ${legend.row}`,
      ];
    });
    expect(places.length).toBe(22 + 35);
    expect(new Set(places).size).toBe(places.length);
  });
});

const apart = (boxes: readonly Box[]) =>
  boxes.every((a, i) => boxes.slice(i + 1).every((b) => !touches(a, b)));

describe("placement", () => {
  test("spread() keeps names off bridges and each other", () => {
    const names: Mark[] = Array.from({ length: 6 }, (_, i) => ({
      at: [i * 5, 0],
      label: `NW${i}`,
    }));
    const placed = spread(names, [[0, 0]], boldWidth);
    expect(apart([[-24, -24, 24, 24], ...placed.map(({ box }) => box)])).toBe(true);
  });

  test("keeps the names of places off their signs, each other, and what's taken", () => {
    const signs: [number, number][] = [
      [1000, 1000],
      [1060, 1010],
    ];
    const marks = signs.map((at, i): Mark => ({ at, title: `Hospital ${i}` }));
    const taken: Box[] = [[1040, 900, 1400, 1100]];
    const placed = placeNames(MAP, [marks], { signs, taken }, boldWidth).flat();
    expect(placed.map(({ text }) => text)).toEqual(["Hospital 0", "Hospital 1"]);
    const reach = signs.map(
      ([x, y]): Box => [x - PLACE_REACH, y - PLACE_REACH, x + PLACE_REACH, y + PLACE_REACH],
    );
    const names = placed.map(({ box }) => box);
    expect(apart(names)).toBe(true);
    for (const name of names) {
      expect([...reach, ...taken].some((other) => touches(name, other))).toBe(false);
    }
  });

  test("spread() leaves a name with room where it is", () => {
    expect(spread([{ at: [500, 500], label: "NW1" }], [[0, 0]], boldWidth)[0]?.at).toEqual([
      500, 500,
    ]);
  });

  test("place() stays on the page and off what's there", () => {
    const page: Box = [0, 0, 1000, 1000];
    const taken: Box[] = [[100, 0, 1000, 1000]];
    const box = place([60, 500], [40, 20], { page, taken: [], dots: [], others: [] });
    expect(
      bounds([
        [box[0], box[1]],
        [0, 0],
      ])[0],
    ).toBe(0);
    const crowded = place([500, 500], [200, 60], { page, taken, dots: [], others: [] });
    const free = place([500, 500], [200, 60], {
      page,
      taken: [[540, 0, 1000, 1000]],
      dots: [],
      others: [],
    });
    expect(crowded).toHaveLength(4);
    expect(free[2]).toBeLessThanOrEqual(540);
  });

  test("place() avoids dots", () => {
    const at = [500, 500] as [number, number];
    const right: [number, number][] = [
      [600, 505],
      [620, 490],
      [640, 520],
    ];
    const surroundings = { page: [0, 0, 1000, 1000] as const, taken: [], others: [] };
    const box = place(at, [200, 60], { ...surroundings, dots: right });
    const covers = right.filter(([x, y]) => x > box[0] && x < box[2] && y > box[1] && y < box[3]);
    expect(covers).toEqual([]);
  });
});

describe("render()", () => {
  test("a station's platforms show above property shading, including under the tactile dots", () => {
    const shapes = {
      ...MAP.shapes,
      platforms: [{ d: "M120 120L140 120L140 340L120 340z" }],
      "platform-dots": [{ d: "M124 124L128 124L128 128z" }],
    };
    const svg = render({ ...MAP, shapes }, { legends: false });
    expect(svg.indexOf('id="platforms"')).toBeGreaterThan(svg.indexOf('id="property-full"'));
    expect(svg).toContain("<title>IBX platform at Here (~345 ft long, ~31 ft wide)</title>");
    expect(svg).toMatch(/id="platform-dots"[^>]*pointer-events="none"/);
  });

  test("keeps only what a crop touches", () => {
    const svg = render(MAP, { area: [0, 0, 1000, 1000], legends: false });
    expect(svg).toContain('viewBox="0 0 1000 1000"');
    expect(svg).toContain("M100 100l10 0 0 10z");
    expect(svg).toContain("1st Avenue");
    expect(svg).toContain("36 St");
    expect(svg).not.toContain("M5000 5000");
    expect(svg).not.toContain("Far Avenue");
  });

  test("keeps a shape that surrounds the crop", () => {
    const shapes = { ground: [{ d: "M0 0l9000 0 0 9000 -9000 0z" }] };
    expect(render({ ...MAP, shapes }, { area: [400, 400, 500, 500], legends: false })).toContain(
      "M0 0l9000",
    );
  });

  test("hides what's outside a box, and labels that its edge would cut", () => {
    const svg = render(MAP, { within: [-50, -50, 350, 350], legends: false });
    expect(svg).toContain('clip-path="url(#within)"');
    const names = (right: number) =>
      render(MAP, { within: [-500, -500, right, 1000], legends: false }).includes("1st Avenue");
    expect([names(1000), names(250)]).toEqual([true, false]);
    expect(svg).not.toContain("M5000 5000");
  });

  test("leaves hidden layers out, or keeps them for a script", () => {
    const hidden = new Set(["ibx-tracks"] as const);
    expect(render(MAP, { hidden, legends: false })).not.toContain('id="ibx-tracks"');
    expect(render(MAP, { hidden })).toMatch(/id="ibx-tracks"[^>]*display="none"/);
    expect(render(MAP)).toMatch(/id="option-2"[^>]*display="none"/);
  });

  test("escapes text, and doesn't repeat a layer's hover text on its shapes", () => {
    const svg = render(MAP);
    expect(svg).toContain("<title>A &amp; B &lt;&quot;1&quot;&gt;</title>");
    expect(svg.match(/<title>Proposed tunnel wall<\/title>/g)).toHaveLength(1);
  });

  test("shows what each way into a station is", () => {
    const marks = {
      "existing-entrances": [
        { at: [500, 500] as [number, number], title: "36 St: Stair, NW corner" },
        { at: [600, 500] as [number, number], title: "36 St: Easement - Street" },
      ],
      "existing-elevators": [{ at: [700, 500] as [number, number], title: "36 St: Elevator" }],
    };
    const svg = render({ ...MAP, marks }, { legends: false });
    expect(svg.split(STAIRS)).toHaveLength(2);
    expect(svg.split(LIFT)).toHaveLength(2);
    expect(svg).toContain('cx="600"');
  });

  test("names every layer its legends work", () => {
    const svg = render(MAP);
    for (const [, layers = ""] of svg.matchAll(/data-layer="([^"]*)"/g)) {
      for (const id of layers.split(" ")) expect(svg).toContain(`<g id="${id}"`);
    }
  });

  test("keeps names out of the legends", () => {
    const [legend] = LEGEND_BOXES;
    if (!legend) throw new Error("no legend");
    const at: [number, number] = [legend[0] - 30, legend[1] + 500];
    const stop = { name: "Beside the legend", at, system: "subway", routes: [] } as const;
    const svg = render({ ...MAP, stops: [{ ...stop, routes: [] }] });
    const x = Number(/<text x="(\d+)"[^>]*>Beside/.exec(svg)?.[1]);
    expect(x + boldWidth(stop.name, 60)).toBeLessThanOrEqual(legend[0]);
  });
});

describe("IBX station names", () => {
  const station: Station = { name: "Wilson Av", at: [1000, 1000], optional: false };
  const small = (words: string, bold: boolean, x = 950): Label => ({
    text: words,
    at: [x, 1000],
    angle: 0,
    size: 20,
    length: 100,
    bold,
  });

  test("finds the DEIS's small names, even split and abbreviated", () => {
    for (const words of ["Wilson Ave", "Station", "Ave Station"]) {
      expect(isStationName(small(words, true), [station])).toBe(true);
    }
  });

  test("finds them however either one is abbreviated", () => {
    for (const [name, words] of [
      ["4 Av", "4th Ave"],
      ["E 16 St", "East 16th"],
      ["Linden Blvd", "Linden Boulevard"],
      ["Flatbush-Nostrand Avs", "Nostrand Ave"],
    ] as const) {
      expect(isStationName(small(words, true), [{ ...station, name }])).toBe(true);
    }
  });

  test("keeps street names, other words, and names far away", () => {
    expect(isStationName(small("Wilson Avenue", false), [station])).toBe(false);
    expect(isStationName(small("Moffat Street", true), [station])).toBe(false);
    expect(isStationName(small("Station", true, 2000), [station])).toBe(false);
  });

  test("replaces the small name with a big one and an X bullet", () => {
    const labels = [small("Wilson Ave", true), small("Wilson Avenue", false, 3000)];
    const drawing = render({ ...MAP, stations: [station], labels }, { legends: false });
    expect(drawing).not.toContain(">Wilson Ave<");
    expect(drawing).toContain(">Wilson Avenue<");
    expect(drawing).toContain(">Wilson Av<");
    expect(drawing).toMatch(/id="ibx-stations"[\s\S]*fill="#f04e98"[\s\S]*>X</);
  });

  test("say when a station is optional, in place of the DEIS's small words", () => {
    const optional: Station = { ...station, name: "Queens Blvd", optional: true };
    const labels = [small("(Optional", true), small("Station)", true), small("(Optional", false)];
    expect(labels.map((each) => isStationName(each, [optional]))).toEqual([true, true, false]);
    expect(isStationName(small("(Optional", true), [station])).toBe(false);
    const drawing = render({ ...MAP, stations: [optional], labels: [] }, { legends: false });
    const at = (words: string) =>
      drawing
        .match(new RegExp(`<text x="([\\d.]+)" y="([\\d.]+)"[^>]*>${words}<`))
        ?.slice(1)
        .map(Number);
    const [name, note] = [at("Queens Blvd"), at("\\(Optional Station\\)")];
    expect(note?.[0]).toBe(name?.[0]);
    expect(note?.[1]).toBeCloseTo((name?.[1] ?? 0) + STOP_LINE, 0);
    expect(render({ ...MAP, stations: [station] }, { legends: false })).not.toContain("Optional");
  });

  test("go right beside the platform, even far from the station's middle", () => {
    // A long slanted platform, with a wide box around it that is mostly empty.
    const d = "M850 700L890 700L1190 1300L1150 1300z";
    const shapes = { ...MAP.shapes, platforms: [{ d }] };
    const [placed] = placeStops({ ...MAP, shapes, stations: [station], stops: [] }, [], boldWidth);
    if (!placed) throw new Error("the station has no name");
    const gap = Math.min(
      ...edges([d])
        .flat()
        .map((point) => away(point, placed.box)),
    );
    expect(gap).toBeGreaterThanOrEqual(16);
    expect(gap).toBeLessThan(30);
  });

  test("can go beside the line where the temporal separation ends", () => {
    const temporal_separation = {
      line: [
        [1000, 1000],
        [2000, 1000],
      ] as [number, number][],
      starts: "A",
      ends: "B",
    };
    const [start] = ends(temporal_separation, boldWidth);
    if (!start) throw new Error("the stretch has no start");
    const beside: Box = [1020, 1060, 1100, 1140];
    expect(touches(beside, start.box)).toBe(true);
    expect(start.taken.some((box) => touches(beside, box))).toBe(false);
    expect(start.taken.some((box) => touches([990, 1060, 1010, 1140], box))).toBe(true);
    // Nor is the pointer on the words there, or beside the mark below them.
    for (const { box } of start.lines) {
      expect(touches(beside, box)).toBe(false);
      expect(touches([1020, 800, 1100, 1000], box)).toBe(false);
    }
  });

  test("stay off platforms and substations", () => {
    const platform = "M900 990L1100 990L1100 1010L900 1010z";
    const other = "M900 1040L1100 1040L1100 1060L900 1060z";
    const substation = "M960 900L1040 900L1040 970L960 970z";
    const shapes = {
      ...MAP.shapes,
      platforms: [{ d: platform }, { d: other }],
      substations: [{ d: substation }],
    };
    const [placed] = placeStops({ ...MAP, shapes, stations: [station], stops: [] }, [], boldWidth);
    if (!placed) throw new Error("the station has no name");
    for (const d of [platform, other, substation]) {
      expect(touches(placed.box, pathBox(d))).toBe(false);
    }
  });

  test("are placed before the other names, without overlapping them", () => {
    const stops: Stop[] = [
      { name: "Wilson Av", at: [1000, 1000], system: "subway", routes: ["L"] },
    ];
    const placed = placeStops({ ...MAP, stations: [station], stops }, [], boldWidth);
    expect(placed.map(({ system }) => system)).toEqual(["ibx", "subway"]);
    const [ibx, subway] = placed.map(({ box }) => box);
    expect(ibx && subway && touches(ibx, subway)).toBe(false);
  });
});

test("pathBox() reads relative and absolute paths", () => {
  expect(pathBox("M10 10l5 0 0 5zM20 20l1 1z")).toEqual([10, 10, 21, 21]);
  expect(pathBox("M1.5 2.0L-3 4z")).toEqual([-3, 2, 1.5, 4]);
  expect(pathBox("M10 10l-.5 -2.25 1 0")).toEqual([9.5, 7.75, 10.5, 10]);
  expect(() => pathBox("M0 0C1 1 2 2 3 3")).toThrow();
});

test("tiled() joins shapes that look the same, unless they overlap", () => {
  const [a, b, over, far] = [
    "M0 0l5 0 0 5z",
    "M10 0l5 0 0 5z",
    "M2 0l5 0 0 5z",
    "M9000 0l5 0 0 5z",
  ];
  expect(tiled([a, b, over, far].map((d) => ({ d })))).toEqual([
    { d: a + b },
    { d: over },
    { d: far },
  ]);
  expect(tiled([{ d: a, title: "A" }, { d: b }])).toEqual([{ d: a, title: "A" }, { d: b }]);
});

test("the Temporal Separation outline runs beside its line", () => {
  expect(
    simplify(
      [
        [0, 0],
        [50, 1],
        [100, 0],
      ],
      1.5,
    ),
  ).toEqual([
    [0, 0],
    [100, 0],
  ]);
  expect(
    outline({
      line: [
        [0, 0],
        [100, 0],
      ],
      starts: "",
      ends: "",
    }),
  ).toEqual([
    [0, 105],
    [100, 105],
    [100, -105],
    [0, -105],
  ]);
});

describe("a label and what it names", () => {
  const [left, top, right, bottom] = [100, 100, 1500, 1200];
  const outline = `M${left} ${top}L${right} ${top}L${right} ${bottom}L${left} ${bottom}z`;
  const map: MapData = {
    ...MAP,
    shapes: {
      "existing-boxes": [
        { d: outline, title: "36 St" },
        { d: "M100 5000L200 5000L200 5100z", title: "Elsewhere" },
      ],
      "option-1-reflective": [
        { d: "M300 310L400 310L400 320L300 320z", title: "Reflective wall" },
        { d: "M900 310L950 310L950 320L900 320z", title: "Reflective wall" },
      ],
    },
  };
  const all = ink(map).cells.flat();
  const words = (text: string) => all.find((each) => each.words?.text === text);
  const partsOf = (group: number | undefined) =>
    all.filter((each) => group !== undefined && each.group === group);

  test("are one thing, with the same hover text", () => {
    const name = words("36 St");
    expect(name).toMatchObject({ title: "36 St", hover: "words" });
    expect(partsOf(name?.group).some(({ path }) => path?.includes("L1500"))).toBe(true);
    const wall = words("NW1");
    expect(wall?.title).toBe("Reflective wall");
    const paths = partsOf(wall?.group).flatMap(({ path }) => path ?? []);
    expect(paths).toHaveLength(1);
    expect(paths[0]).toContain("300 310");
  });

  test("only the name can be hit, and not the whole box around it and its bullets", () => {
    const parts = partsOf(words("36 St")?.group);
    const hit = parts.filter(({ hover, path }) => hover !== "none" && !path?.includes("L1500"));
    expect(hit.map(({ words: name }) => name?.text)).toEqual(["36 St"]);
  });

  test("each bullet is of its own line", () => {
    const [letter, bullet] = [
      words("D"),
      all.find(({ title, path }) => title === "D train" && path),
    ];
    expect(letter).toMatchObject({ hover: "none", lines: ["subway D"] });
    expect(bullet).toMatchObject({ lines: ["subway D"] });
    expect(bullet?.hover).toBeUndefined();
  });

  test("a bridge and its diamond are one thing", () => {
    const title = "5. 14th Avenue: bridge to be replaced";
    const bridge = "M600 2000L700 2000L700 2060L600 2060z";
    const { cells } = ink({
      ...map,
      shapes: { "bridges-replace": [{ d: bridge, title }] },
      marks: { "bridges-replace": [{ at: [650, 2030], label: "5", title }] },
    });
    const parts = cells.flat().filter((each) => each.title === title);
    expect(parts.length).toBeGreaterThan(1);
    expect(new Set(parts.map(({ group }) => group)).size).toBe(1);
  });

  test("a label whose thing isn't on the map can't be hit", () => {
    const { cells } = ink({ ...map, shapes: {} });
    const name = cells.flat().find((each) => each.words?.text === "36 St");
    expect(name?.hover).toBe("none");
  });
});

test("tracks past the edge of the page are listed apart from the rest", () => {
  const right = MAP.width;
  const crossing = `M${right - 100} 500L${right + 900} 500`;
  const outside = `M${right + 900} 500L${right + 2000} 500`;
  const shapes: MapData["shapes"] = {
    "existing-subway": [{ d: "M100 500L900 500" }, { d: crossing }],
    "existing-lirr": [{ d: outside }],
    streets: [{ d: crossing }],
  };
  const { header, beyond } = ink({ ...MAP, shapes });
  const found = beyond.map(({ path, layers }) => [header.layers[layers]?.at(-1), path]);
  expect(found).toHaveLength(2);
  expect(found).toContainEqual(["existing-subway", crossing]);
  expect(found).toContainEqual(["existing-lirr", outside]);
});

test("entrances, platforms, and outlines have the lines that stop there", () => {
  const stop = (at: Point, routes: string[]) =>
    ({ name: "23 St", at, system: "subway", routes }) as const;
  const { header, cells } = ink({
    ...MAP,
    stops: [stop([500, 500], ["F", "M"]), stop([1500, 500], ["6"])],
    shapes: {
      "existing-boxes": [{ d: "M1400 400L1600 400L1600 600L1400 600z", title: "23 St" }],
      "existing-platforms": [{ d: "M480 400L520 400L520 600z", title: "23 St - Uptown Platform" }],
      "existing-subway": [{ d: "M100 100L200 100", title: "Track BMT-A-3" }],
    },
    marks: { "existing-entrances": [{ at: [900, 500], title: "23 St: Stair", routes: ["F"] }] },
  });
  const routesOf = (id: LayerId) =>
    cells.flat().find((each) => header.layers[each.layers]?.at(-1) === id)?.routes;
  expect(routesOf("existing-boxes")).toEqual(["6"]);
  expect(routesOf("existing-platforms")).toEqual(["F", "M"]);
  expect(routesOf("existing-entrances")).toEqual(["F"]);
  expect(routesOf("existing-subway")).toBeUndefined(); // which has the MTA's code for a line
});

test("each route on a street has its own tag, repeated along it, but not over tracks or other names", () => {
  const street = { d: "M0 500L6000 500", names: ["B6", "B11", "B44+", "Q53+"] };
  const around = { apart: 1300, tracks: [], taken: [], page: [6000, 1000] as const };
  const tags = tagsAlong([street], around, boldWidth);
  const [first, second, , fourth] = tags;
  expect(tags.slice(0, 4).map(({ name }) => name)).toEqual(street.names);
  expect(second?.box[0]).toBeGreaterThan(first?.box[2] ?? Infinity); // side by side
  expect(fourth?.box[1]).toBeGreaterThan(first?.box[3] ?? Infinity); // and then below
  const lefts = tags.filter(({ name }) => name === "B6").map(({ box }) => box[0]);
  expect(lefts.length).toBeGreaterThan(3);
  lefts.sort((a, b) => a - b);
  expect(Math.min(...lefts.slice(1).map((x, i) => x - (lefts[i] ?? 0)))).toBeGreaterThanOrEqual(
    1300,
  );

  const taken = [[0, 400, 2000, 600]] as const;
  const tracks = [{ d: "M3000 0L3000 1000" }];
  for (const { box } of tagsAlong([street], { ...around, tracks, taken }, boldWidth)) {
    expect(box[0]).toBeGreaterThan(2000);
  }
});

test("tracks and tags know which whole lines they're of", () => {
  const track = { d: "M100 100L900 100", title: "Track IND-B-1", routes: ["B", "D"] };
  const shapes = {
    ...MAP.shapes,
    "existing-subway": [track, { d: "M100 120L900 120", title: "Track IND-B-1", routes: ["B"] }],
    "existing-lirr": [{ d: "M0 700L1000 700", title: "Main Line", routes: ["Main Line"] }],
    "bus-routes": [{ d: "M0 300L1000 300", title: "B6 and B11 buses" }],
  };
  const inks = ink({ ...MAP, shapes }).cells.flat();
  const known = new Set(inks.flatMap(({ lines, title }) => (lines ? [`${title}: ${lines}`] : [])));
  for (const each of [
    "Track IND-B-1: subway B,subway D",
    "Track IND-B-1: subway B",
    "Main Line: lirr Main Line",
    "B6 and B11 buses: bus B6,bus B11",
  ]) {
    expect(known).toContain(each);
  }
});

test("an LIRR station's name and its platforms are one thing, apart from the subway's", () => {
  const at = (y: number) => `M500 ${y}L900 ${y}L900 ${y + 20}L500 ${y + 20}z`;
  const { cells } = ink({
    ...MAP,
    stops: [{ name: "East New York", at: [700, 700], system: "lirr", routes: [] }],
    shapes: {
      "existing-platforms": [
        { d: at(690) },
        { d: at(730), title: "Platform B" },
        { d: at(760), title: "Atlantic Av - Island Platform" },
        { d: at(5000) },
      ],
    },
  });
  const inks = cells.flat();
  const name = inks.find(({ words }) => words?.text.startsWith("East"));
  expect(name).toMatchObject({ title: "East New York (LIRR)", hover: "words" });
  const parts = inks.filter(({ group, path }) => path && group === name?.group);
  expect(new Set(parts.map(({ title }) => title))).toEqual(new Set([name?.title]));
  const paths = parts.map(({ path }) => path).join("");
  expect(["690", "730", "760", "5000"].map((y) => paths.includes(`M500 ${y}`))).toEqual([
    true,
    true,
    false,
    false,
  ]);
});
