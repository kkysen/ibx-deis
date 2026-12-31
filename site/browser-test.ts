/**
 * Works the built page in a real browser: `CHROME=/path/to/chrome bun site/browser-test.ts [folder]`.
 * Build it first, with its `map.json`. With a folder, it also saves screenshots there.
 */

import { strict as assert } from "node:assert";
import { execFileSync } from "node:child_process";
import { mkdtemp, readdir, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { chromium, type Download, type Page } from "playwright-core";
import { pathBox } from "../map/boxes.ts";
import { rings } from "../map/cut.ts";
import type { Ink } from "../map/ink.ts";
import { BUS, LIRR, SWITCHES } from "../map/layers.ts";
import type { MapData, Peak, Point, Year } from "../map/mapdata.ts";
import { routeColor } from "../map/render.ts";
import { routesIn, tagsAlong } from "../map/tags.ts";
import { boldWidth } from "../map/text.ts";
import { DOCUMENTS, STUDY } from "./documents.ts";
import { fullness, type Network } from "./forecasts.ts";
import * as words from "./strings.ts";
import { HIDDEN_AT_FIRST, isOption, slug } from "./view.ts";

const executablePath = process.env.CHROME;
if (!executablePath) throw new Error("set $CHROME to a Chrome or Chromium program");
const shots = process.argv[2];

const DIST = join(import.meta.dir, "dist");
const folder = (await readdir(DIST)).find((name) => name.startsWith("files-"));
if (!folder) throw new Error("the page isn't built");
const map: MapData = await Bun.file(join(DIST, folder, "map.json")).json();
/** A station by the start of its name, however the rest of it is written. */
function station(start: string): { at: Point; id: string } {
  const found = map.stations.find(({ name }) => name.startsWith(start));
  if (!found) throw new Error(`no station starts with ${start}`);
  return { at: found.at, id: slug(found.name) };
}

/** The middle of the first line of a label. */
async function nameOf(text: string): Promise<Point> {
  for (const file of new Bun.Glob("cells/*.json").scanSync(join(DIST, folder ?? ""))) {
    const inks: Ink[] = await Bun.file(join(DIST, folder ?? "", file)).json();
    const name = inks.find(({ words: line, hover }) => line?.text === text && hover === "words");
    if (!name?.at) continue;
    const { size = 0, length = 0 } = name.words ?? {};
    return [name.at[0] + length / 2, name.at[1] - size / 3];
  }
  throw new Error(`no label says ${text}`);
}

const BASE = "/ibx-deis/";
const PUBLISHED = "https://kkysen.github.io";

/** An event as the page sends it. */
interface Sent {
  event: string;
  properties: Readonly<Record<string, unknown>>;
}

const served: string[] = [];
const server = Bun.serve({
  port: 0,
  hostname: "127.0.0.1",
  async fetch(request) {
    const { pathname } = new URL(request.url);
    const file = Bun.file(
      join(import.meta.dir, "dist", pathname.slice(BASE.length) || "index.html"),
    );
    const found = pathname.startsWith(BASE) && (await file.exists());
    if (!found) return new Response("not found", { status: 404 });
    served.push(pathname);
    // Browsers may keep it, but would ask again each time, as they do after a while on GitHub Pages.
    return new Response(file, { headers: { "cache-control": "max-age=0", etag: `"${pathname}"` } });
  },
});
const address = new URL(BASE, server.url).href;
const browser = await chromium.launch({ executablePath });
const errors: string[] = [];

async function open(width: number, height: number, hash = "", dark = false): Promise<Page> {
  const phone = width < 768;
  const page = await browser.newPage({
    viewport: { width, height },
    hasTouch: phone,
    isMobile: phone,
    colorScheme: dark ? "dark" : "light",
  });
  page.on("console", (message) => {
    // An address that hides some layers has no use for the picture that the page starts from.
    if (/overview\.webp was preloaded .* but not used/.test(message.text())) return;
    if (message.type() === "error" || message.type() === "warning") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(address + hash);
  await settle(page);
  return page;
}

/** Waits until every tile in view is drawn, and the address says where that is. */
const settle = async (page: Page) => {
  await page.waitForTimeout(700);
  await page.waitForSelector('#map[aria-busy="false"]');
  await page.waitForTimeout(100);
};
const hash = (page: Page) => new URL(page.url()).hash;
/** The middle of the view on the map, and how much of the map is across its shorter side. */
const view = (page: Page): [number, number, number] => {
  const [x = 0, y = 0, span = 0] = (/view=([^&]*)/.exec(hash(page))?.[1] ?? "")
    .split(",")
    .map(Number);
  return [x, y, span];
};
/** The same point of the map stays centered as the panel opens and closes. */
const middle = (page: Page) =>
  page.locator("#map").evaluate((map) => {
    const { left, top, width, height } = map.getBoundingClientRect();
    return { x: left + width / 2, y: top + height / 2 };
  });

/** Whether the map looks different than when this was last called with `keep`. */
const differs = async (page: Page, keep = false): Promise<boolean> => {
  await settle(page);
  return page.evaluate((keeps) => {
    const canvas = document.querySelector<HTMLCanvasElement>("#map canvas");
    if (!canvas) throw new Error("there's no map");
    // Chrome warns about reading the page's own canvas more than once.
    const copy = new OffscreenCanvas(canvas.width, canvas.height).getContext("2d", {
      willReadFrequently: true,
    });
    if (!copy) throw new Error("this browser can't draw");
    copy.drawImage(canvas, 0, 0);
    const pixels = copy.getImageData(0, 0, canvas.width, canvas.height).data;
    const kept = window as unknown as { before?: Uint8ClampedArray };
    if (keeps) kept.before = pixels;
    const { before = pixels } = kept;
    // Blending the same edges again can be a shade off.
    return pixels.some((value, i) => Math.abs(value - (before[i] ?? 0)) > 8);
  }, keep);
};

const shot = async (page: Page, name: string) => {
  if (shots) await page.screenshot({ path: join(shots, `${name}.png`) });
};
const saved = async (page: Page, press: string): Promise<Download> => {
  const waiting = page.waitForEvent("download");
  await page.getByRole("button", { name: press }).click();
  return waiting;
};

const checks: [string, () => Promise<void>][] = [
  [
    "each layer's switch works both ways",
    async () => {
      const page = await open(1300, 850, `#station=${station("Eliot").id}`);
      await page.getByRole("button", { name: words.LAYERS, exact: true }).click();
      const here = new Set(["buildings", "streets", "ibx-tracks", "platforms"]); // drawn at this station
      for (const { id } of SWITCHES) {
        if (isOption(id)) continue; // which has its own check
        const box = page.locator(`#panel input[value="${id}"]`);
        const listed = () => new RegExp(`(hide|show)=([^&]*,)?${id}(,|&|$)`).test(hash(page));
        const settled = async (keep = false) => {
          if (here.has(id)) return differs(page, keep);
          await page.waitForTimeout(450);
          return false;
        };
        assert.equal(await box.isChecked(), !HIDDEN_AT_FIRST.has(id), id);
        await settled(true);
        await box.click();
        assert.equal(await box.isChecked(), HIDDEN_AT_FIRST.has(id), id);
        assert.equal(await settled(), here.has(id), `${id} draws nothing`);
        assert.ok(listed(), `${id} isn't in ${hash(page)}`);
        await box.click();
        assert.ok(!(await settled()), `${id} doesn't come back`);
        assert.ok(!listed(), `${id} is still in ${hash(page)}`);
      }
      await page.getByRole("button", { name: words.NONE, exact: true }).click();
      assert.equal(await page.locator("#panel li input:checked").count(), 0);
      await page.getByRole("button", { name: words.ALL, exact: true }).click();
      assert.equal(await page.locator("#panel li input:not(:checked)").count(), 0);
      await page.getByRole("button", { name: words.RESET, exact: true }).click();
      assert.equal(
        await page.locator("#panel li input:not(:checked)").count(),
        [...HIDDEN_AT_FIRST].filter((id) => !isOption(id)).length,
      );
      await shot(page, "desktop");
      await page.close();
    },
  ],
  [
    "only one noise abatement option shows at a time",
    async () => {
      const [deck] = rings(map.shapes["option-1-deck"]?.[0]?.d ?? ""); // which only one of them has
      const [x = 0, y = 0] = deck?.[0]?.map(Math.round) ?? [];
      const page = await open(1300, 850, `#view=${x},${y},800`);
      await page.getByRole("button", { name: words.LAYERS, exact: true }).click();
      const all = page.getByRole("checkbox", { name: words.GROUPS.abatement });
      const shown = () =>
        page
          .locator('#section-layers .choice button[aria-pressed="true"]')
          .evaluateAll((buttons) => buttons.map((each) => each.getAttribute("value")));
      const pick = (id: "option-1" | "option-2") =>
        page.locator(`#panel button[value="${id}"]`).click();
      assert.deepEqual(await shown(), ["option-1"]);
      await differs(page, true);
      await pick("option-2");
      assert.ok(await differs(page), "the second option draws nothing else");
      assert.deepEqual(await shown(), ["option-2"]);
      assert.match(hash(page), /show=option-2/);
      await shot(page, "options");
      await all.click();
      assert.deepEqual(await shown(), []);
      await all.click();
      assert.deepEqual(await shown(), ["option-2"], "the choice is lost when they're hidden");
      await page.getByRole("button", { name: words.ALL, exact: true }).click();
      assert.deepEqual(await shown(), ["option-2"]);
      await pick("option-1");
      assert.deepEqual(await shown(), ["option-1"]);
      await settle(page);
      assert.ok(!hash(page).includes("option"), hash(page));
      await page.close();
    },
  ],
  [
    "the build version, commit, and date",
    async () => {
      const page = await open(1300, 850);
      const git = (...args: string[]) =>
        execFileSync("git", args, { cwd: join(import.meta.dir, ".."), encoding: "utf8" }).trim();
      const version = page.locator(".version");
      assert.match(
        (await version.locator("summary").textContent()) ?? "",
        new RegExp(`^v\\d+\\.\\d+\\.${git("rev-list", "--count", "HEAD")}( \\(modified\\))?$`),
      );
      const byline = page.locator(".brand p a");
      assert.deepEqual(
        await byline.evaluateAll((links) => links.map((a) => a.getAttribute("href"))),
        ["https://www.etany.org/about-us#:~:text=Khyber%20Sen", "https://www.etany.org"],
      );
      await version.locator("summary").click();
      const commit = git("rev-parse", "HEAD");
      assert.equal(
        await version.locator("a").getAttribute("href"),
        `https://github.com/kkysen/ibx-deis/commit/${commit}`,
      );
      assert.equal(
        await version.locator("time").getAttribute("datetime"),
        git("log", "-1", "--format=%cI"),
      );
      await page.close();
    },
  ],
  [
    "the station picker, and only one station",
    async () => {
      const page = await open(1300, 850);
      assert.equal(await page.locator("#station option").count(), 20);
      const atlantic = station("Atlantic");
      await page.locator("#station").selectOption(atlantic.id);
      await settle(page);
      const [x, y, span] = view(page);
      assert.ok(Math.hypot(x - atlantic.at[0], y - atlantic.at[1]) < 5 && span < 3000);
      await page.getByRole("button", { name: words.NEXT_STATION }).click();
      assert.equal(await page.locator("#station").inputValue(), station("Wilson").id);
      await page.getByRole("button", { name: words.PREVIOUS_STATION }).click();
      await differs(page, true);
      await page.getByLabel(words.ONLY_STATION).click();
      assert.ok(await differs(page), "nothing was cut off");
      assert.ok(hash(page).includes(`station=${atlantic.id}&sheet=1`), hash(page));
      await shot(page, "station");
      await page.getByLabel(words.ONLY_STATION).click();
      await settle(page);
      assert.ok(!hash(page).includes("sheet"), hash(page));
      await page.close();
    },
  ],
  [
    "an address opens the same view again",
    async () => {
      const page = await open(1300, 850, `#station=${station("Remsen").id}`);
      await page.getByRole("button", { name: words.LAYERS, exact: true }).click();
      await page.locator('#panel input[value="severe"]').click();
      await page.locator('#panel button[value="option-2"]').click();
      await page.mouse.move(800, 400);
      await page.mouse.wheel(0, -300);
      await settle(page);
      const link = hash(page);
      const before = view(page);
      const again = await open(1300, 850, link);
      assert.equal(hash(again), link);
      const after = view(again);
      assert.ok(
        before.every((n, i) => Math.abs(n - (after[i] ?? 0)) < 2),
        `${before} ${after}`,
      );
      assert.equal(await again.locator('#panel input[value="severe"]').isChecked(), false);
      const option = again.locator('#panel button[value="option-2"]');
      assert.equal(await option.getAttribute("aria-pressed"), "true");
      await page.close();
      await again.close();
    },
  ],
  [
    "panning and zooming by mouse and keyboard",
    async () => {
      const page = await open(1300, 850, `#station=${station("Linden").id}`);
      const [x0] = view(page);
      await page.mouse.move(900, 400);
      await page.mouse.down();
      await page.mouse.move(700, 400, { steps: 8 });
      await page.mouse.up();
      await settle(page);
      const [x1, , span1] = view(page);
      assert.ok(x1 > x0);
      await page.locator("#map").focus();
      await page.keyboard.press("ArrowLeft");
      await settle(page);
      assert.ok(view(page)[0] < x1);
      await page.keyboard.press("+");
      await settle(page);
      assert.ok(view(page)[2] < span1);
      await page.keyboard.press("0");
      await settle(page);
      assert.ok(view(page)[2] > 28000);
      // Zooms in to the limit, and back.
      const slowest = await page.evaluate(async () => {
        const map = document.getElementById("map");
        const times: number[] = [];
        let last = performance.now();
        for (let i = 0; i < 130; i++) {
          const at = { clientX: 800, clientY: 400, deltaY: i < 80 ? -40 : 40, cancelable: true };
          map?.dispatchEvent(new WheelEvent("wheel", at));
          await new Promise(requestAnimationFrame);
          times.push(performance.now() - last);
          last = performance.now();
        }
        return times.sort((a, b) => b - a)[6] ?? 0;
      });
      assert.ok(slowest < 50, `frames of ${slowest} ms`);
      console.log(`  95% of a zoom's frames took under: ${slowest.toFixed(0)} ms`);
      await page.close();
    },
  ],
  [
    "all three Brooklyn Army Terminal platforms can be tapped through the property shading",
    async () => {
      const page = await open(390, 844, "#view=2018,24758,500");
      const { x, y } = await middle(page);
      const [cx, cy, span] = view(page);
      const scale = 390 / span;
      for (const [px, py] of [
        [1881, 24971],
        [2015, 24802],
        [2097, 24698],
      ] as const) {
        await page.touchscreen.tap(x + (px - cx) * scale, y + (py - cy) * scale);
        await page
          .getByText(/^IBX platform at Brooklyn Army Terminal \(~3\d\d ft long, ~\d\d ft wide\)$/)
          .waitFor();
        // The station's forecasts open, which leaves less room for the map.
        await page.getByRole("button", { name: words.CLOSE_PANEL }).tap();
        await page.keyboard.press("Escape");
        await settle(page);
      }
      await page.close();
    },
  ],
  [
    "a tap's own click doesn't press what the tap opened",
    async () => {
      const page = await open(390, 844, "#view=2018,24758,500");
      const { x, y } = await middle(page);
      const close = page.getByRole("button", { name: words.CLOSE_PANEL });
      // The browser sends the click at once or a moment later, so this sends it at the worst time.
      const late = (wait: number) =>
        page.evaluate(
          async ([x, y, wait]) => {
            const touch = { bubbles: true, pointerId: 9, pointerType: "touch", isPrimary: true };
            const at = { ...touch, clientX: x, clientY: y };
            const canvas = document.elementFromPoint(x, y);
            // Browsers refuse this for a finger that they don't know of.
            Element.prototype.setPointerCapture = () => undefined;
            canvas?.dispatchEvent(new PointerEvent("pointerdown", at));
            canvas?.dispatchEvent(new PointerEvent("pointerup", at));
            const panel = document.querySelector<HTMLElement>("#panel");
            while (panel?.hidden) await new Promise(requestAnimationFrame);
            await new Promise((done) => setTimeout(done, wait));
            const tab = document.querySelector("nav button");
            tab?.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
          },
          [x - 2.3, y + 34.3, wait] as const,
        );
      await late(0); // the first time, this also waits for the forecasts
      if (await close.isVisible()) await close.tap();
      await page.keyboard.press("Escape");
      await settle(page);
      await late(0);
      assert.ok(await close.isVisible(), "the tap's own click closed the panel");
      await page.waitForTimeout(600);
      await page.getByRole("button", { name: "Stations" }).tap();
      await close.waitFor({ state: "hidden" });
      await page.close();
    },
  ],
  [
    "the 2022 study's platforms show until they're hidden",
    async () => {
      const sutter = map.shapes["pel-platforms"]?.find(({ title }) => title?.includes("Sutter Av"));
      assert.ok(sutter);
      const [left, top, right, bottom] = pathBox(sutter.d);
      const spot = [(left + right) / 2, (top + bottom) / 2].map(Math.round).join(",");
      for (const hide of ["", "&hide=pel"]) {
        const page = await open(1300, 850, `#view=${spot},500${hide}`);
        const { x, y } = await middle(page);
        await page.mouse.move(x, y, { steps: 3 });
        await settle(page);
        const text = (await page.locator("#tooltip").textContent()) ?? "";
        assert.equal(text.includes("had a station here at Sutter Av"), hide === "", text);
        await shot(page, `pel${hide ? "-hidden" : ""}`);
        await page.close();
      }
    },
  ],
  [
    "the smallest of the areas on top of each other is the one that's clicked",
    async () => {
      const page = await open(1300, 850, "#view=1545,25015,1500");
      const { x, y } = await middle(page);
      const tooltip = page.locator("#tooltip");
      await page.mouse.click(x, y);
      await tooltip.filter({ hasText: "Operations facility" }).waitFor();
      assert.equal(await tooltip.textContent(), "Operations facility and storage yard");
      // Beside the yard, on the same tax lot.
      await page.mouse.click(x - 135, y - 105);
      await tooltip.filter({ hasText: "6224 2nd Avenue" }).waitFor();
      await page.close();
    },
  ],
  [
    "the IBX's tracks can be tapped without hitting them exactly",
    async () => {
      const page = await open(390, 844, "#view=2084,24690,1500");
      const { x, y } = await middle(page);
      // Beside the two tracks at Brooklyn Army Terminal, over the property shading.
      await page.touchscreen.tap(x - 14, y - 11);
      await page.getByText("IBX alignment", { exact: true }).waitFor();
      await page.close();
    },
  ],
  [
    "a phone's title card shrinks, and stays that way",
    async () => {
      const page = await open(390, 844);
      const title = page.getByRole("heading", { name: words.TITLE });
      assert.ok(await title.isVisible());
      await page.getByRole("button", { name: words.HIDE_TITLE }).click();
      assert.ok(!(await title.isVisible()));
      await page.reload();
      await settle(page);
      assert.ok(!(await title.isVisible()));
      await page.getByRole("button", { name: words.SHOW_TITLE }).click();
      assert.ok(await title.isVisible());
      await page.close();
    },
  ],
  [
    "the simplified line can be turned off",
    async () => {
      const page = await open(1300, 850);
      await differs(page, true);
      await page.getByRole("button", { name: words.LAYERS, exact: true }).click();
      await page.getByLabel(words.SIMPLE).click();
      assert.ok(await differs(page), "the line is still simplified");
      assert.match(hash(page), /detailed=1/);
      await page.close();
    },
  ],
  [
    "a page from before an update loads itself again",
    async () => {
      const page = await browser.newPage();
      const index = await Bun.file(join(DIST, "index.html")).text();
      // The first answer is what a browser kept, and its files are gone.
      let asked = 0;
      await page.route(address, (route) => {
        const old = route.request().isNavigationRequest() && asked++ === 0;
        const body = old ? index.replaceAll(folder, "files-old") : index;
        return route.fulfill({ contentType: "text/html", body });
      });
      await page.goto(address);
      await page.waitForSelector('#map[aria-busy="false"]');
      assert.equal(asked, 2);
      await page.close();
    },
  ],
  [
    "an old page that still works switches to the new version by itself, in the same place",
    async () => {
      const page = await browser.newPage();
      const index = await Bun.file(join(DIST, "index.html")).text();
      await page.route("**/files-old/**", async (route) => {
        const url = route.request().url().replace("files-old", folder);
        await route.fulfill({ response: await route.fetch({ url }) });
      });
      let asked = 0;
      await page.route(address, (route) => {
        const old = route.request().isNavigationRequest() && asked++ === 0;
        const body = old ? index.replaceAll(folder, "files-old") : index;
        return route.fulfill({ contentType: "text/html", body });
      });
      const { id } = station("Utica");
      await page.goto(`${address}#station=${id}`);
      await page.waitForSelector(`script[src^="${folder}/"]`, { state: "attached" });
      await settle(page);
      assert.equal(asked, 2);
      assert.ok(hash(page).includes(`station=${id}`), hash(page));
      assert.ok(await page.locator(".update").isHidden());
      await page.close();
    },
  ],
  [
    "a page that keeps getting an old version doesn't keep loading",
    async () => {
      const page = await browser.newPage();
      const index = await Bun.file(join(DIST, "index.html")).text();
      let asked = 0;
      await page.route(address, (route) => {
        const opening = route.request().isNavigationRequest();
        if (opening) asked++;
        const body = opening ? index : index.replaceAll(folder, "files-new");
        return route.fulfill({ contentType: "text/html", body });
      });
      await page.goto(address);
      await page.locator(".update").waitFor();
      await settle(page);
      assert.equal(asked, 2);
      await page.close();
    },
  ],
  [
    "a page left open offers to reload to a new version",
    async () => {
      for (const [width, height] of [
        [390, 844],
        [1300, 850],
      ] as const) {
        const page = await open(width, height);
        const update = page.locator(".update");
        assert.ok(await update.isHidden());
        const index = await Bun.file(join(DIST, "index.html")).text();
        const body = index.replaceAll(folder, "files-new");
        await page.route(address, (route) => route.fulfill({ contentType: "text/html", body }));
        await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
        await update.waitFor();
        await shot(page, `update-${width}`);
        await page.unroute(address);
        const loaded = page.waitForEvent("load");
        await update.getByRole("button", { name: words.RELOAD }).click();
        await loaded;
        await settle(page);
        assert.ok(await update.isHidden());
        await page.close();
      }
    },
  ],
  [
    "tapping a station on the whole line goes to it",
    async () => {
      const page = await open(390, 844);
      const { x, y } = await middle(page);
      const [cx, cy, span] = view(page);
      const { at, id } = station("Utica");
      const scale = 390 / span;
      await page.touchscreen.tap(x + (at[0] - cx) * scale, y + (at[1] - cy) * scale);
      await settle(page);
      assert.ok(hash(page).includes(`station=${id}`), hash(page));
      const [nowX, nowY, nowSpan] = view(page);
      assert.ok(Math.hypot(nowX - at[0], nowY - at[1]) < 5 && nowSpan < 3000);
      await page.close();
    },
  ],
  [
    "hover shows what a thing is",
    async () => {
      const [staging] = map.marks.staging ?? [];
      assert.ok(staging);
      const page = await open(1300, 850, `#view=${staging.at.map(Math.round).join(",")},600`);
      const { x, y } = await middle(page);
      await page.mouse.move(x, y);
      await page.waitForSelector("#tooltip:not([hidden])");
      assert.match((await page.locator("#tooltip").textContent()) ?? "", /staging/i);
      await page.close();
    },
  ],
  [
    "the map's files are only asked for once",
    async () => {
      const page = await open(1300, 850, `#station=${station("Wilson").id}`);
      const files = () => served.filter((path) => /\/files-.*\.(json|webp)$/.test(path));
      const before = files().length;
      assert.ok(before > 0);
      await page.reload();
      await settle(page);
      // The page's own link asks for the overview before any script can say to use the copy.
      const again = files()
        .slice(before)
        .filter((path) => !path.endsWith("/overview.webp"));
      assert.deepEqual(again, [], "it asks for files that it has");
      await page.close();
    },
  ],
  [
    "hover outlines what it names",
    async () => {
      const [staging] = map.marks.staging ?? [];
      assert.ok(staging);
      const page = await open(1300, 850, `#view=${staging.at.map(Math.round).join(",")},600`);
      await differs(page, true);
      const { x, y } = await middle(page);
      await page.mouse.move(x, y);
      await page.waitForSelector("#tooltip:not([hidden])");
      assert.ok(await differs(page), "there's no outline");
      await page.mouse.move(5, 5);
      await page.waitForSelector("#tooltip", { state: "hidden" });
      assert.ok(!(await differs(page)), "the outline stays");
      await page.close();
    },
  ],
  [
    "a label and what it names highlight each other",
    async () => {
      const at: Point = [2015, 24802]; // one of the platforms at Brooklyn Army Terminal
      const page = await open(1300, 850, `#view=${at.join(",")},1200`);
      const { x, y } = await middle(page);
      await differs(page, true);
      const tooltip = page.locator("#tooltip");
      await page.mouse.move(x, y);
      await tooltip.waitFor();
      const title = await tooltip.textContent();
      assert.match(title ?? "", /^IBX platform at Brooklyn Army Terminal/);
      await differs(page, true); // with both outlined
      await shot(page, "label");
      const name = await nameOf("Brooklyn Army Terminal");
      const scale = 850 / 1200;
      await page.mouse.move(5, 5);
      await tooltip.waitFor({ state: "hidden" });
      await page.mouse.move(x + (name[0] - at[0]) * scale, y + (name[1] - at[1]) * scale);
      await tooltip.waitFor();
      assert.ok(!(await differs(page)), "the name highlights something else than the platform");
      await page.close();
    },
  ],
  [
    "an LIRR station's name highlights its platforms, and a click shows its ridership",
    async () => {
      const at = (await nameOf("East New York (LIRR)")).map(Math.round);
      const page = await open(1300, 850, `#view=${at.join(",")},1200`);
      const { x, y } = await middle(page);
      await differs(page, true);
      await page.mouse.move(x, y);
      const tooltip = page.locator("#tooltip");
      await tooltip.filter({ hasText: "East New York (LIRR)" }).waitFor();
      assert.ok(await differs(page), "there's no outline");
      await page.mouse.click(x, y);
      await page.locator("#ridership").getByText("305,714").waitFor();
      await settle(page);
      await shot(page, "lirr");
      await page.close();
    },
  ],
  [
    "what's clicked stays selected while the map moves",
    async () => {
      const page = await open(1300, 850, `#station=${station("Eliot").id}`);
      const { x, y } = await middle(page);
      const tooltip = page.locator("#tooltip");
      const place = async () => {
        const box = await tooltip.boundingBox();
        assert.ok(box, "nothing is selected");
        return box;
      };
      await page.mouse.click(x, y);
      await tooltip.waitFor();
      const title = await tooltip.textContent();
      const before = await place();
      const same = async (when: string) => {
        await settle(page);
        assert.ok(await tooltip.isVisible(), `deselected by ${when}`);
        assert.equal(await tooltip.textContent(), title, `replaced by ${when}`);
      };

      await page.mouse.down();
      await page.mouse.move(x + 60, y + 40, { steps: 4 });
      await page.mouse.up();
      await same("panning");
      const after = await place();
      assert.ok(Math.abs(after.x - before.x - 60) < 2 && Math.abs(after.y - before.y - 40) < 2);
      await page.mouse.move(x - 200, y + 150);
      await same("pointing at something else");
      await page.mouse.move(x + 60, y + 40);
      await page.mouse.wheel(0, 200);
      await same("the wheel");
      await page.getByRole("button", { name: words.ZOOM_IN, exact: true }).click();
      await same("the zoom button");
      await page.getByRole("button", { name: words.WHOLE_LINE, exact: true }).click();
      await same("showing the whole line");
      await page.keyboard.press("Escape");
      await tooltip.waitFor({ state: "hidden" });
      await page.close();
    },
  ],
  [
    "clicking an entrance shows its forecasts, and a link to it opens them again",
    async () => {
      const wilson = map.forecasts.stations.find(({ name }) => name === "Wilson Av");
      const doorway = wilson?.doorways[0];
      const stair = wilson?.ways.find(({ code }) => code === doorway?.code);
      assert.ok(doorway && stair);
      const page = await open(1300, 850, `#view=${doorway.at.map(Math.round).join(",")},500`);
      await page.getByRole("button", { name: words.LAYERS, exact: true }).click();
      const { x, y } = await middle(page);
      await page.mouse.click(x, y);
      const tables = page.locator("#ridership");
      const own = (each: Page) =>
        each.getByRole("figure", { name: words.THIS_ENTRANCE }).locator(".rated");
      await own(page).waitFor(); // which switches from the layers to the stations
      const full = (year: Year, peak: Peak) => {
        const use = stair.built[year]?.[peak];
        assert.ok(use);
        return fullness(use);
      };
      assert.ok((await own(page).textContent())?.includes(full("2035", "am")));
      const bullet = tables.locator("h2 .routes > span");
      assert.equal(await bullet.textContent(), "L");
      const titles = tables.locator("h3");
      assert.deepEqual(await titles.allTextContents(), [words.THIS_ENTRANCE]);
      const color = await bullet.evaluate((each) => getComputedStyle(each).backgroundColor);
      assert.equal(color, "rgb(167, 169, 172)"); // the L's own gray
      const press = (name: string) => tables.getByRole("button", { name }).click();
      await press("2050");
      const text = await own(page).textContent();
      assert.ok(
        text?.includes(full("2035", "am")) && text.includes(full("2050", "am")),
        text ?? "",
      );
      await press("2035");
      await press("2050"); // which stays on, as the last one
      await press(words.PEAKS.pm);
      await press(words.PEAKS.am);
      const last = await own(page).textContent();
      assert.ok(last?.includes(full("2050", "pm")));
      assert.ok(!last?.includes(words.TODAY.repeat(2)) && !last?.includes("2035"));
      const table = tables.getByRole("table", { name: words.THIS_ENTRANCE });
      assert.equal(await table.count(), 0);
      await tables.getByText(words.SHOW_NUMBERS).click();
      assert.ok((await table.textContent())?.includes(full("2050", "pm")));
      await settle(page);
      await shot(page, "entrance");
      const link = hash(page);
      assert.match(link, /selected=/);

      for (const [wide, tall] of [
        [1300, 850],
        [390, 844],
      ] as const) {
        const again = await open(wide, tall, link);
        await own(again).waitFor();
        assert.match((await again.locator("#tooltip").textContent()) ?? "", /^Wilson Av: /);
        assert.ok(await again.locator("#tooltip").isVisible());
        assert.equal(await again.locator("#tooltip .routes").textContent(), "L");
        assert.match(hash(again), /selected=/);
        await shot(again, `entrance-${wide}`);
        await again.close();
      }
      await page.locator("#map").focus();
      await page.keyboard.press("Escape");
      await own(page).waitFor({ state: "detached" });
      await settle(page);
      assert.ok(!hash(page).includes("selected"), hash(page));
      await page.close();
    },
  ],
  [
    "the panel shows the forecasts of what's pointed at, and then goes back",
    async () => {
      const wilson = map.forecasts.stations.find(({ name }) => name === "Wilson Av");
      const doorway = wilson?.doorways[0];
      assert.ok(doorway);
      const link = `#view=${doorway.at.map(Math.round).join(",")},500`;
      const page = await open(1300, 850, link);
      const { x, y } = await middle(page);
      const tables = page.locator("#ridership");
      const tooltip = page.locator("#tooltip");
      const point = () => page.mouse.move(x, y, { steps: 3 });
      const away = () => page.mouse.move(100, 700);
      await point();
      await tables.getByRole("heading", { name: words.THIS_ENTRANCE }).waitFor();
      assert.equal(await tooltip.getByText(words.CLICK_FOR_RIDERSHIP).count(), 0);
      assert.ok(!hash(page).includes("selected"), "pointing isn't choosing");
      await away();
      await tables
        .getByRole("heading", { name: words.THIS_ENTRANCE })
        .waitFor({ state: "detached" });
      await page.close();

      // With a station chosen, that's what the panel goes back to.
      const chosen = await open(1300, 850, `${link}&station=${station("Atlantic").id}`);
      const shown = chosen.locator("#ridership h2").first();
      await shown.filter({ hasText: "Atlantic Av" }).waitFor();
      await chosen.mouse.move(x, y, { steps: 3 });
      await shown.filter({ hasText: "Wilson Av" }).waitFor();
      await shot(chosen, "preview");
      await chosen.mouse.move(100, 700);
      await shown.filter({ hasText: "Atlantic Av" }).waitFor();

      // Other sections stay, so the hover text says that there's more.
      await chosen.getByRole("button", { name: words.LAYERS, exact: true }).click();
      await chosen.mouse.move(x, y, { steps: 3 });
      await chosen.locator("#tooltip").getByText(words.CLICK_FOR_RIDERSHIP).waitFor();
      await shot(chosen, "preview-hint");
      assert.ok(await chosen.locator("#section-layers").isVisible());
      await chosen.close();
    },
  ],
  [
    "forecasts can be opened again after the panel is closed",
    async () => {
      const wilson = map.forecasts.stations.find(({ name }) => name === "Wilson Av");
      const doorway = wilson?.doorways[0];
      assert.ok(doorway);
      const page = await open(390, 844, `#view=${doorway.at.map(Math.round).join(",")},500`);
      const { x, y } = await middle(page);
      await page.touchscreen.tap(x, y);
      const heading = page.getByRole("heading", { name: words.THIS_ENTRANCE });
      await heading.waitFor();
      const again = page.getByRole("button", { name: words.SEE_RIDERSHIP });
      assert.equal(await again.count(), 0);
      await page.getByRole("button", { name: words.CLOSE_PANEL }).tap();
      await again.waitFor();
      await settle(page);
      const link = hash(page);
      assert.match(link, /selected=/);
      await shot(page, "see-forecasts");
      await again.tap();
      await heading.waitFor();
      await settle(page);
      assert.ok(await heading.isVisible());
      assert.equal(/selected=[^&]*/.exec(hash(page))?.[0], /selected=[^&]*/.exec(link)?.[0]);
      await page.close();
    },
  ],
  [
    "only the station itself shows all of its forecasts, and an entrance without any shows none",
    async () => {
      const at = map.marks["existing-entrances"]?.find(({ title }) =>
        title?.startsWith("Avenue I: Stair, NW corner of McDonald Ave and Avenue J"),
      )?.at;
      assert.ok(at);
      const page = await open(1300, 850, `#view=${at.map(Math.round).join(",")},300`);
      const { x, y } = await middle(page);
      await page.mouse.click(x, y);
      await page
        .locator("#tooltip")
        .filter({ hasText: /^Avenue I: Stair/ })
        .waitFor();
      await settle(page);
      assert.equal(await page.locator("#ridership h3").count(), 0);
      await page.close();

      const name = await nameOf("Avenue I");
      const whole = await open(1300, 850, `#view=${name.map(Math.round).join(",")},600`);
      const spot = await middle(whole);
      await whole.mouse.click(spot.x, spot.y);
      await whole.getByRole("figure", { name: words.TRAINS }).waitFor();
      const found = await whole.locator("#ridership h3").allTextContents();
      assert.deepEqual(found, [words.TRANSFERS, words.CROWDING, words.TRAINS]);
      await whole.close();
    },
  ],
  [
    "clicking a street that buses run on shows their riders",
    async () => {
      const streets = (map.shapes["bus-routes"] ?? []).map(({ d, title = "" }) => ({
        d,
        names: routesIn(title),
      }));
      const size = [map.width, map.height] as const;
      const around = { apart: 1300, tracks: [], taken: [], page: size };
      const [tag] = tagsAlong(
        streets.filter(({ names }) => names.length === 1),
        around,
        boldWidth,
      );
      assert.ok(tag);
      const [left, top, right, bottom] = tag.box;
      const name = { at: [(left + right) / 2, (top + bottom) / 2], title: `${tag.name} bus` };
      const link = `#view=${name.at.map(Math.round).join(",")},800`;
      const page = await open(1300, 850, `${link}&hide=bus-routes`);
      const tooltip = page.locator("#tooltip");
      const { x, y } = await middle(page);
      await page.mouse.click(x, y);
      await settle(page);
      assert.notEqual(await tooltip.textContent(), name.title);
      const again = await open(1300, 850, link);
      await again.mouse.click(x, y);
      await again.locator("#tooltip").filter({ hasText: name.title }).waitFor();
      const rows = again.getByRole("figure", { name: words.STREET_BUSES }).locator(".rated");
      await rows.first().waitFor();
      const names = await rows.locator("h4").allTextContents();
      assert.deepEqual(names.sort(), [...routesIn(name.title)].sort());
      await shot(again, "bus");
      await page.close();
      await again.close();
    },
  ],
  [
    "pointing at a route's name highlights all of it",
    async () => {
      const network = async (name: string): Promise<Network> =>
        Bun.file(join(DIST, folder, name)).json();
      const signs = [...(await network("buses.json")).signs, ...(await network("rail.json")).signs];
      for (const [line, title, color] of [
        ["bus B103", "B103 bus", BUS.color],
        ["subway F", "F train", routeColor("F")],
        ["lirr Atlantic Branch", "LIRR Atlantic Branch", LIRR],
      ] as const) {
        const its = signs.filter((sign) => sign.line === line);
        const [left, top, right, bottom] = its[Math.floor(its.length / 2)]?.box ?? [0, 0, 0, 0];
        const at = [(left + right) / 2, (top + bottom) / 2].map(Math.round);
        const page = await open(1300, 850, `#view=${at.join(",")},4000`);
        const { x, y } = await middle(page);
        // How much of the map is in the line's own color.
        const colored = () =>
          page.evaluate((wanted) => {
            const canvas = document.querySelector<HTMLCanvasElement>("#map canvas");
            const copy =
              canvas && new OffscreenCanvas(canvas.width, canvas.height).getContext("2d");
            if (!copy) throw new Error("there's no map");
            copy.drawImage(canvas, 0, 0);
            const { data } = copy.getImageData(0, 0, canvas.width, canvas.height);
            const rgb = [1, 3, 5].map((i) => Number.parseInt(wanted.slice(i, i + 2), 16));
            let count = 0;
            for (let i = 0; i < data.length; i += 4) {
              if (rgb.every((value, k) => Math.abs(value - (data[i + k] ?? 0)) < 6)) count++;
            }
            return count;
          }, color);
        const before = await colored();
        await page.mouse.move(x, y, { steps: 3 });
        await page.locator("#tooltip").filter({ hasText: title }).waitFor();
        await settle(page);
        const after = await colored();
        assert.ok(after > before + 1000, `${line}: ${before} pixels, and then ${after}`);
        await shot(page, `line-${line.split(" ")[0]}`);
        await page.close();
      }
    },
  ],
  [
    "a chosen station's bus routes are highlighted, if buses show at all",
    async () => {
      for (const hide of ["&hide=bus-routes", ""]) {
        const page = await open(1300, 850, `#station=${station("Flatbush").id}${hide}`);
        await page.getByRole("figure", { name: words.BUSES }).waitFor();
        await settle(page);
        const asked = await page.evaluate(() =>
          performance.getEntriesByType("resource").some(({ name }) => name.includes("buses.json")),
        );
        assert.equal(asked, hide === "");
        if (!hide) await shot(page, "station-buses");
        await page.close();
      }
    },
  ],
  [
    "a chosen IBX station shows its transfers and buses",
    async () => {
      const page = await open(1300, 850, `#station=${station("Flatbush").id}`);
      const rows = (name: string) => page.getByRole("figure", { name }).locator(".rated");
      await rows(words.BUSES).first().waitFor();
      assert.equal(await rows(words.TRANSFERS).count(), 1);
      assert.ok((await rows(words.BUSES).count()) > 4);
      const inner = await page
        .locator("#section-stations")
        .evaluate((section) => section.scrollWidth - section.clientWidth);
      assert.equal(inner, 0, "the charts are too wide");
      await shot(page, "ibx-station");
      await page.locator("#station").selectOption(station("Eliot").id);
      await page.getByText(words.NO_FORECASTS).waitFor();
      await page.close();
    },
  ],
  [
    "saved files work on their own",
    async () => {
      const page = await open(1300, 850, `#station=${station("Wilson").id}&sheet=1&hide=buildings`);
      await page.getByRole("button", { name: words.SAVE, exact: true }).click();
      const svg = await saved(page, words.SAVE_SVG);
      assert.equal(svg.suggestedFilename(), `ibx-map-${station("Wilson").id}.svg`);
      const file = join(await mkdtemp(join(tmpdir(), "ibx-")), "saved.svg");
      await svg.saveAs(file);
      const text = await Bun.file(file).text();
      assert.ok(!text.includes('id="buildings"') && text.includes("data:font/woff2"));
      assert.ok(text.includes("OpenStreetMap") && text.length < 2e6);
      const alone = await browser.newPage();
      alone.on("request", (request) => {
        if (/^https?:/.test(request.url())) errors.push(`a saved SVG asked for ${request.url()}`);
      });
      await alone.goto(`file://${file}`);
      assert.ok((await alone.locator("svg path").count()) > 100);
      await alone.close();
      await rm(dirname(file), { recursive: true });
      await page.locator("#png-size").selectOption("4000");
      const png = await saved(page, words.SAVE_PNG);
      const bytes = new DataView(await Bun.file(await png.path()).arrayBuffer());
      const size = [bytes.getUint32(16), bytes.getUint32(20)];
      assert.equal(Math.max(...size), 4000);
      if (shots) await png.saveAs(join(shots, "saved.png"));
      await page.close();
    },
  ],
  [
    "a link to a document shows its archived copy, by mouse, keyboard, and long press",
    async () => {
      const copy = `https://web.archive.org/web/${DOCUMENTS[STUDY].archived}/`;
      const parts = (page: Page) => {
        const cited = page.locator("#section-layers .group li", { hasText: words.SWITCHES.pel });
        const link = cited.locator(".cited > a");
        const tip = cited.locator(".source-tip");
        return { link, tip, archive: tip.locator("a") };
      };
      const page = await open(1300, 850);
      await page.getByRole("button", { name: words.LAYERS, exact: true }).click();
      const { link, tip, archive } = parts(page);
      const address = await link.getAttribute("href");
      assert.equal(address, "https://www.mta.info/document/114891#page=992");
      assert.equal(await archive.getAttribute("href"), copy + address);
      await link.scrollIntoViewIfNeeded();
      assert.equal(await tip.isVisible(), false);
      await link.hover();
      assert.ok(await tip.isVisible(), "hovering doesn't open the box");
      await shot(page, "source");
      await archive.hover();
      await page.waitForTimeout(300);
      assert.ok(await tip.isVisible(), "the pointer can't reach the box");
      await page.mouse.move(900, 400);
      await tip.waitFor({ state: "hidden" });

      await page.locator('#panel input[value="pel"]').focus();
      await page.keyboard.press("Tab");
      assert.ok(await tip.isVisible(), "the keyboard doesn't open the box");
      await page.keyboard.press("Tab");
      assert.ok(await archive.evaluate((each) => each === document.activeElement));
      await page.keyboard.press("Escape");
      assert.equal(await tip.isVisible(), false);
      assert.ok(await link.isVisible(), "it closed the panel too");
      assert.ok(await link.evaluate((each) => each === document.activeElement));
      await page.close();

      const phone = await open(390, 800);
      await phone.getByRole("button", { name: words.LAYERS, exact: true }).tap();
      const held = parts(phone);
      await held.link.scrollIntoViewIfNeeded();
      const box = await held.link.boundingBox();
      assert.ok(box);
      const session = await phone.context().newCDPSession(phone);
      const touch = (type: "touchStart" | "touchEnd", x = 0, y = 0) =>
        session.send("Input.dispatchTouchEvent", {
          type,
          touchPoints: type === "touchStart" ? [{ x, y }] : [],
        });
      await touch("touchStart", box.x + 10, box.y + box.height / 2);
      await phone.waitForTimeout(800);
      await touch("touchEnd");
      await phone.waitForTimeout(300);
      assert.ok(await held.tip.isVisible(), "a long press doesn't open the box");
      assert.equal(phone.context().pages().length, 1, "a long press follows the link too");
      await shot(phone, "source-phone");
      await touch("touchStart", 200, 5);
      await touch("touchEnd");
      await held.tip.waitFor({ state: "hidden" });
      await phone.close();
    },
  ],
  [
    "a phone",
    async () => {
      const page = await open(390, 800, "", true);
      const wide = () =>
        page.evaluate(() => [
          document.documentElement.scrollWidth,
          document.body.scrollWidth,
          innerWidth,
        ]);
      assert.deepEqual(await wide(), [390, 390, 390]);
      assert.equal(await page.locator("#panel").isVisible(), false);
      await shot(page, "phone");
      const covered = await page.evaluate(() => {
        const map = document.getElementById("map")?.getBoundingClientRect();
        return map ? innerHeight - map.height : innerHeight;
      });
      assert.equal(covered, 0, "something takes room from the map");
      await page.getByRole("button", { name: words.STATIONS, exact: true }).tap();
      assert.deepEqual(await wide(), [390, 390, 390]);
      const inner = await page.evaluate(() => {
        const panel = document.getElementById("panel");
        return panel ? panel.scrollWidth - panel.clientWidth : -1;
      });
      assert.equal(inner, 0);
      await page.locator("#station").selectOption(station("Eliot").id);
      await settle(page);
      await shot(page, "phone-sheet");
      const [x, y] = view(page);
      const { at } = station("Eliot");
      assert.ok(Math.hypot(x - at[0], y - at[1]) < 5, "the sheet covers the station");
      await page.getByRole("button", { name: words.CLOSE_PANEL }).tap();
      assert.equal(await page.locator("#panel").isVisible(), false);
      await settle(page);
      const spot = await middle(page);
      const [afterX, afterY] = view(page);
      assert.ok(Math.hypot(afterX - x, afterY - y) < 5, "the center moved on close");
      await page.touchscreen.tap(spot.x + 5, spot.y);
      await page.waitForSelector("#tooltip:not([hidden])");
      assert.match((await page.locator("#tooltip").textContent()) ?? "", /\w/);
      await page.close();
    },
  ],
  [
    "what the page is used for is counted, and only on its own site",
    async () => {
      const sent: Sent[] = [];
      const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
      page.on("pageerror", (error) => errors.push(error.message));
      // As if it were published and opened by a person. Nothing leaves this computer.
      await page.addInitScript(() =>
        Object.defineProperty(Navigator.prototype, "webdriver", { get: () => false }),
      );
      await page.route("**/*", async (route) => {
        const url = new URL(route.request().url());
        if (url.host === "us.i.posthog.com") {
          sent.push(...route.request().postDataJSON().batch);
          return route.fulfill({ json: {} });
        }
        if (url.origin !== PUBLISHED) return route.abort();
        const path = join(DIST, url.pathname.slice(BASE.length) || "index.html");
        return (await Bun.file(path).exists())
          ? route.fulfill({ path })
          : route.fulfill({ status: 404 });
      });
      const events = (name: string) =>
        sent.filter(({ event }) => event === name).map(({ properties }) => properties);

      await page.goto(PUBLISHED + BASE);
      await settle(page);
      await page.getByRole("button", { name: words.ZOOM_IN, exact: true }).click();
      await page.getByRole("button", { name: words.LAYERS, exact: true }).click();
      await page.locator('#panel input[value="severe"]').click();
      await page.getByRole("button", { name: words.STATIONS, exact: true }).click();
      await page.locator("#station").selectOption(station("Wilson").id);
      await settle(page);
      const { x, y } = await middle(page);
      await page.mouse.click(x, y);
      await page.getByRole("button", { name: words.SAVE, exact: true }).click();
      await saved(page, "SVG");
      await page.waitForTimeout(3500); // until the clicks are sent

      const [opened] = events("$pageview");
      assert.equal(opened?.site, "ibx-deis");
      assert.equal(opened?.$device_type, "Desktop");
      assert.ok(Number(events("map_ready")[0]?.ms) > 0);
      assert.deepEqual(
        events("control_used").map(({ control }) => control),
        ["zoom_in"],
      );
      assert.deepEqual(events("layers_changed")[0]?.layers, ["severe"]);
      assert.equal(events("layers_changed")[0]?.on, false);
      assert.deepEqual(
        events("section_opened").map(({ section }) => section),
        ["layers", "stations", "save"],
      );
      assert.equal(events("station_chosen")[0]?.station, station("Wilson").id);
      assert.equal(events("map_clicked").length, 1);
      assert.equal(events("picture_saved")[0]?.format, "svg");
      assert.equal(events("picture_saved")[0]?.ok, true);

      await page.evaluate(() => window.dispatchEvent(new Event("pagehide")));
      await page.waitForTimeout(200);
      const [spent] = events("time_spent");
      assert.ok(Number(spent?.active_seconds) > 3);
      assert.ok(Object.keys(spent?.zoom_seconds ?? {}).length >= 2, "only one zoom level");
      assert.ok(Number(spent?.loads) > 0);
      const wilson = events("station_time").find(({ station: id }) => id === station("Wilson").id);
      assert.ok(Number(wilson?.selected_seconds) > 3, "no time with the station chosen");
      assert.ok(Number(wilson?.middle_seconds) > 3, "no time with the station in the middle");
      if (process.env.VERBOSE) console.log(JSON.stringify(sent, undefined, 1));
      await page.close();

      const local = await browser.newPage();
      let asked = 0;
      await local.route("https://us.i.posthog.com/**", (route) => {
        asked++;
        return route.abort();
      });
      await local.goto(address);
      await settle(local);
      await local.waitForTimeout(3500);
      assert.equal(asked, 0, "a local copy sends events");
      await local.close();
    },
  ],
];

let failed = 0;
try {
  for (const [name, check] of checks) {
    try {
      await check();
      console.log(`ok: ${name}`);
    } catch (error) {
      failed++;
      console.error(`FAILED: ${name}\n`, error);
    }
  }
  if (errors.length) {
    failed++;
    console.error("FAILED: errors in the console\n", errors);
  }
} finally {
  await browser.close();
  await server.stop(true);
}
process.exit(failed ? 1 : 0);
