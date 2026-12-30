/**
 * Works the built page in a real browser: `CHROME=/path/to/chrome bun site/browser-test.ts [folder]`.
 * Build it first, with its `map.json`. With a folder, it also saves screenshots there.
 */

import { strict as assert } from "node:assert";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { chromium, type Download, type Page } from "playwright-core";
import { SWITCHES, switched } from "../map/layers.ts";
import * as words from "./strings.ts";

const executablePath = process.env.CHROME;
if (!executablePath) throw new Error("set $CHROME to a Chrome or Chromium program");
const shots = process.argv[2];

const BASE = "/ibx-deis/";
const server = Bun.serve({
  port: 0,
  hostname: "127.0.0.1",
  async fetch(request) {
    const { pathname } = new URL(request.url);
    const file = Bun.file(
      join(import.meta.dir, "dist", pathname.slice(BASE.length) || "index.html"),
    );
    const found = pathname.startsWith(BASE) && (await file.exists());
    return found ? new Response(file) : new Response("not found", { status: 404 });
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
    if (message.type() === "error" || message.type() === "warning") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(address + hash);
  await page.waitForSelector("#map > svg");
  await page.waitForSelector("#loading", { state: "detached" });
  await settle(page);
  return page;
}

const settle = (page: Page) => page.waitForTimeout(700);
const hash = (page: Page) => new URL(page.url()).hash;
const viewBox = async (page: Page) =>
  ((await page.locator("#map > svg").getAttribute("viewBox")) ?? "").split(" ").map(Number);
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
      const page = await open(1300, 850);
      for (const { id } of SWITCHES) {
        const box = page.locator(`#panel input[value="${id}"]`);
        const hides = () =>
          page.evaluate(
            (ids) =>
              ids.map((name) => document.getElementById(name)?.getAttribute("display") === "none"),
            switched(id),
          );
        const before = await box.isChecked();
        for (const shows of [!before, before]) {
          await box.click();
          assert.equal(await box.isChecked(), shows, id);
          assert.deepEqual(new Set(await hides()), new Set([!shows]), id);
        }
      }
      await page.getByRole("button", { name: words.NONE, exact: true }).click();
      assert.equal(await page.locator("#panel li input:checked").count(), 0);
      await page.getByRole("button", { name: words.ALL, exact: true }).click();
      assert.equal(await page.locator("#panel li input:not(:checked)").count(), 0);
      await page.getByRole("button", { name: words.RESET, exact: true }).click();
      assert.equal(await page.locator("#panel li input:not(:checked)").count(), 1);
      await shot(page, "desktop");
      await page.close();
    },
  ],
  [
    "the station picker, and only one station",
    async () => {
      const page = await open(1300, 850);
      assert.equal(await page.locator("#station option").count(), 20);
      await page.locator("#station").selectOption("atlantic-avenue");
      await settle(page);
      const [x = 0, y = 0, w = 0, h = 0] = await viewBox(page);
      assert.ok(x < 23208 && 23208 < x + w && y < 17127 && 17127 < y + h && h < 3000);
      await page.getByRole("button", { name: words.NEXT_STATION }).click();
      assert.equal(await page.locator("#station").inputValue(), "wilson-avenue");
      await page.getByRole("button", { name: words.PREVIOUS_STATION }).click();
      await page.getByLabel(words.ONLY_STATION).click();
      await settle(page);
      assert.equal(await page.locator("#map [clip-path]").count(), 1);
      assert.match(hash(page), /station=atlantic-avenue&sheet=1/);
      // The labels that the edge would cut are hidden.
      const cut = await page.evaluate(() => {
        const labels = [...document.querySelectorAll<SVGElement>("[data-box]")];
        const hidden = labels.filter((label) => label.style.visibility === "hidden").length;
        return { hidden, all: labels.length };
      });
      assert.ok(cut.hidden > 0 && cut.hidden < cut.all, JSON.stringify(cut));
      await shot(page, "station");
      await page.getByLabel(words.ONLY_STATION).click();
      assert.equal(await page.locator("#map [clip-path]").count(), 0);
      await page.close();
    },
  ],
  [
    "an address opens the same view again",
    async () => {
      const page = await open(1300, 850, "#station=remsen-avenue");
      await page.locator('#panel input[value="severe"]').click();
      await page.locator('#panel input[value="option-2"]').click();
      await page.mouse.move(800, 400);
      await page.mouse.wheel(0, -300);
      await settle(page);
      const link = hash(page);
      const before = await viewBox(page);
      const again = await open(1300, 850, link);
      assert.equal(hash(again), link);
      const after = await viewBox(again);
      assert.ok(
        before.every((n, i) => Math.abs(n - (after[i] ?? 0)) < 2),
        `${before} ${after}`,
      );
      assert.equal(await again.locator('#panel input[value="severe"]').isChecked(), false);
      assert.equal(await again.locator('#panel input[value="option-2"]').isChecked(), true);
      await page.close();
      await again.close();
    },
  ],
  [
    "panning and zooming by mouse and keyboard",
    async () => {
      const page = await open(1300, 850, "#station=linden-boulevard");
      const [x0 = 0] = await viewBox(page);
      await page.mouse.move(900, 400);
      await page.mouse.down();
      await page.mouse.move(700, 400, { steps: 8 });
      await page.mouse.up();
      await settle(page);
      const [x1 = 0, , w1 = 0] = await viewBox(page);
      assert.ok(x1 > x0);
      await page.locator("#map").focus();
      await page.keyboard.press("ArrowLeft");
      await settle(page);
      assert.ok(((await viewBox(page))[0] ?? 0) < x1);
      await page.keyboard.press("+");
      await settle(page);
      assert.ok(((await viewBox(page))[2] ?? 0) < w1);
      await page.keyboard.press("0");
      await settle(page);
      assert.ok(((await viewBox(page))[2] ?? 0) > 28736);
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
        return times.sort((a, b) => b - a)[6] ?? 0; // the slowest 5% are redraws
      });
      assert.ok(slowest < 150, `frames of ${slowest} ms`);
      console.log(`  95% of a zoom's frames took under: ${slowest.toFixed(0)} ms`);
      await page.close();
    },
  ],
  [
    "hover shows what a thing is",
    async () => {
      const page = await open(1300, 850, "#station=atlantic-avenue");
      const spot = await page.evaluate(() => {
        for (const mark of document.querySelectorAll("#staging [data-title]")) {
          const { x, y, width, height } = mark.getBoundingClientRect();
          const at = { x: x + width / 2, y: y + height / 2 };
          if (at.x > 400 && at.x < 1200 && at.y > 50 && at.y < 800) return at;
        }
        return undefined;
      });
      assert.ok(spot);
      await page.mouse.move(spot.x, spot.y);
      assert.match((await page.locator("#tooltip").textContent()) ?? "", /staging/);
      assert.equal(await page.locator("#map title").count(), 0);
      await page.close();
    },
  ],
  [
    "saved files work on their own",
    async () => {
      const page = await open(1300, 850, "#station=wilson-avenue&sheet=1&hide=buildings");
      const svg = await saved(page, words.SAVE_SVG);
      assert.equal(svg.suggestedFilename(), "ibx-map-wilson-avenue.svg");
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
      await page.getByRole("button", { name: words.OPEN_PANEL }).tap();
      assert.deepEqual(await wide(), [390, 390, 390]);
      const inner = await page.evaluate(() => {
        const panel = document.getElementById("panel");
        return panel ? panel.scrollWidth - panel.clientWidth : -1;
      });
      assert.equal(inner, 0);
      await page.locator("#station").selectOption("eliot-avenue");
      await settle(page);
      await shot(page, "phone-sheet");
      const above = await page.evaluate(() => {
        const station = document.querySelector("#ibx-stations [data-title^='Eliot']");
        const panel = document.getElementById("panel");
        const top = panel?.getBoundingClientRect().top ?? 0;
        return (station?.getBoundingClientRect().bottom ?? Infinity) < top;
      });
      assert.ok(above, "the sheet covers the station");
      await page.getByRole("button", { name: words.CLOSE_PANEL }).tap();
      assert.equal(await page.locator("#panel").isVisible(), false);
      const spot = await page.evaluate(() => {
        const box = document
          .querySelector("#ibx-stations [data-title^='Eliot']")
          ?.getBoundingClientRect();
        return box && { x: box.x + box.width / 2, y: box.y + box.height / 2 };
      });
      assert.ok(spot);
      await page.touchscreen.tap(spot.x + 5, spot.y);
      assert.match((await page.locator("#tooltip").textContent()) ?? "", /\w/);
      assert.equal(await page.locator("#tooltip").isVisible(), true);
      await page.close();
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
