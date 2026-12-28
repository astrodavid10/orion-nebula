import { test, expect, Page, ConsoleMessage } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import places from "./fixtures/places.json";

async function waitForApp(page: Page): Promise<void> {
  await expect(page.locator("#modal-loading")).toBeHidden({ timeout: 90_000 });
}

async function start(page: Page, url = "./"): Promise<void> {
  await page.goto(url);
  await waitForApp(page);
  await page.getByRole("button", { name: "Start exploring" }).click();
  await expect(page.locator(".intro-backdrop")).toHaveCount(0);
}

function collectErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (err) => errors.push(`pageerror: ${err.message}`));
  page.on("console", (msg: ConsoleMessage) => {
    if (msg.type() !== "error") { return; }
    const text = msg.text();
    if (/Failed to load resource|net::ERR_|status of 404/.test(text)) { return; }
    errors.push(`console: ${text}`);
  });
  return errors;
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const app = (page: Page) => page.evaluate(() => (window as any).orionApp && true);

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type OrionApp = any;

// Engine opacity (0–1) of each layer, by Place name.
const engineOpacities = (page: Page) => page.evaluate(() => {
  const a = (window as unknown as { orionApp: OrionApp }).orionApp;
  const out: Record<string, number> = {};
  for (const [key, layer] of Object.entries(a.layerByKey)) {
    out[key.split("::")[0]] = Math.round((layer as OrionApp).get_opacity() * 100) / 100;
  }
  return out;
});

const shownNames = async (page: Page) =>
  Object.entries(await engineOpacities(page)).filter(([, v]) => v > 0).map(([k]) => k).sort();

const OPENING_SET = ["Matt Harbison - HA-LRGB", "Roman - Infrared"];

test("boots with every layer on the sky, stacked widest first, opening set shown", async ({ page }) => {
  const errors = collectErrors(page);
  await page.goto("./?debug=1");
  await waitForApp(page);
  await expect(page.getByRole("dialog", { name: /Orion Nebula/ })).toBeVisible();
  // Cupola Creative Labs branding in the intro and the corner logos.
  await expect(page.locator(".intro-modal").getByRole("img", { name: "Cupola Creative Labs" })).toBeVisible();
  await expect(page.locator(".bottom-logos").getByRole("img", { name: "Cupola Creative Labs" })).toHaveCount(1);
  await expect(page.locator(".layer-row")).toHaveCount(places.length);
  await page.getByRole("button", { name: "Start exploring" }).click();
  await expect(page.locator(".description-panel .desc-title")).toHaveText("Roman - Infrared");
  await page.waitForTimeout(7000);
  // The catalog lists the stack top first; the engine draws bottom first.
  // Roman's extra-contrast rendering draws just above Roman, not as a layer.
  const names = await page.evaluate(() => (window as unknown as { orionApp: OrionApp }).orionApp.engineStackNames());
  const expected = places.slice().reverse().map((p) => p.place);
  expected.splice(expected.indexOf("Roman - Infrared") + 1, 0, "Roman - Infrared (extra contrast)");
  expect(names).toEqual(expected);
  // The panel lists the top of the stack first.
  await expect(page.locator(".layer-name").first()).toHaveText("JWST - MIRI");
  expect(await shownNames(page)).toEqual(OPENING_SET);
  // Hidden layers are disabled, not just transparent, so they fetch no tiles.
  const enabled = await page.evaluate(() => Object.entries((window as unknown as { orionApp: OrionApp }).orionApp.layerByKey)
    .filter(([, l]) => (l as OrionApp).get_enabled()).map(([k]) => k.split("::")[0]).sort());
  expect(enabled).toEqual(OPENING_SET);
  await expect(page.locator(".panel-count")).toHaveText(`2/${places.length}`);
  // The all-sky base under the stack.
  expect(await page.evaluate(() => (window as unknown as { orionApp: OrionApp }).orionApp.curBackgroundImagesetName))
    .toBe("Deep Star Maps 2020");
  expect(await app(page)).toBe(true);
  expect(errors).toEqual([]);
});

test("each layer's slider, eye, Solo and the All/None/Reset actions set engine opacity", async ({ page }) => {
  const errors = collectErrors(page);
  await start(page, "./?debug=1");
  const hubble = page.locator(".layer-row", { hasText: "Hubble - Optical" });
  await hubble.getByRole("slider", { name: "Hubble - Optical opacity" }).fill("40");
  await expect.poll(async () => (await engineOpacities(page))["Hubble - Optical"]).toBe(0.4);
  // The eye hides it and brings it back at its last opacity.
  await hubble.getByRole("button", { name: "Show Hubble - Optical" }).click();
  await expect.poll(async () => (await engineOpacities(page))["Hubble - Optical"]).toBe(0);
  await hubble.getByRole("button", { name: "Show Hubble - Optical" }).click();
  await expect.poll(async () => (await engineOpacities(page))["Hubble - Optical"]).toBe(0.4);
  await hubble.getByRole("button", { name: "Show only Hubble - Optical" }).click();
  await expect.poll(() => shownNames(page)).toEqual(["Hubble - Optical"]);
  await page.getByRole("button", { name: "None", exact: true }).click();
  await expect.poll(() => shownNames(page)).toEqual([]);
  await page.getByRole("button", { name: "All", exact: true }).click();
  await expect.poll(async () => (await shownNames(page)).length).toBe(places.length);
  await page.getByRole("button", { name: "Reset", exact: true }).click();
  await expect.poll(() => shownNames(page)).toEqual(OPENING_SET);
  expect(errors).toEqual([]);
});

test("every fixture Place is selectable, and selecting shows a hidden layer", async ({ page }) => {
  const errors = collectErrors(page);
  await start(page, "./?debug=1");
  for (const p of places) {
    await page.locator(".layer-name", { hasText: p.place }).first().click();
    await expect(page.locator(".description-panel .desc-title")).toHaveText(p.place);
  }
  await expect.poll(async () => (await engineOpacities(page))["JWST - MIRI"], { timeout: 15_000 }).toBe(1);
  expect(errors).toEqual([]);
});

test("a failed catalog load shows the error card (O4)", async ({ page }) => {
  await page.route("**/orion.wtml", (route) => route.fulfill({ status: 404, body: "not found" }));
  await page.goto("./");
  await expect(page.getByRole("alert")).toContainText("couldn't be loaded", { timeout: 60_000 });
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
});

test("all 192 markers are plotted and toggle from the controls and the URL (O7)", async ({ page }) => {
  await start(page, "./?debug=1");
  await page.waitForTimeout(6000);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const count = () => page.evaluate(() => (window as any).orionApp.catalogEntries.length);
  expect(await count()).toBe(192);
  await page.getByRole("button", { name: "JuMBOs" }).click();
  await expect(page.getByRole("button", { name: "JuMBOs" })).toHaveAttribute("aria-pressed", "false");
  await expect.poll(() => new URL(page.url()).searchParams.get("markers")).toBe("proplyds");
  await page.goto("./?markers=jumbos");
  await waitForApp(page);
  await expect(page.getByRole("button", { name: "Proplyds" })).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByRole("button", { name: "JuMBOs" })).toHaveAttribute("aria-pressed", "true");
});

test("clicking a JuMBO opens its card with masses and separation (O12)", async ({ page }) => {
  await start(page, "./?debug=1&markers=jumbos");
  await page.evaluate(async () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const a = (window as any).orionApp;
    // JuMBO 24, published as two ~11.5 Jupiter-mass objects 28 au apart.
    await a.gotoRADecZoom({ raRad: 83.831262 * Math.PI / 180, decRad: -5.394369 * Math.PI / 180, zoomDeg: 0.3, instant: true });
  });
  await page.waitForTimeout(4000);
  const center = await page.evaluate(() => {
    const c = document.querySelector("canvas.catalog-overlay")!.getBoundingClientRect();
    return { x: c.left + c.width / 2, y: c.top + c.height / 2 };
  });
  await page.mouse.click(center.x, center.y);
  await expect(page.locator(".marker-card #marker-title")).toHaveText("JuMBO 24");
  await expect(page.locator(".marker-card")).toContainText("~11.5 and ~11.5 Jupiter masses, about 28 au apart");
  await page.keyboard.press("Escape");
  await expect(page.locator(".marker-card")).toHaveCount(0);
});

test("?image= deep link opens on that image", async ({ page }) => {
  await start(page, `./?image=${encodeURIComponent("Hubble - Optical")}`);
  await expect(page.locator(".description-panel .desc-title")).toHaveText("Hubble - Optical");
});

test("?layers= opens on that blend and is kept in sync with the sliders", async ({ page }) => {
  const errors = collectErrors(page);
  await start(page, `./?debug=1&image=${encodeURIComponent("Hubble - Optical")}&layers=hubble-optical:40,roman-infrared`);
  await expect(page.locator(".description-panel .desc-title")).toHaveText("Hubble - Optical");
  await page.waitForTimeout(5000);
  expect(await shownNames(page)).toEqual(["Hubble - Optical", "Roman - Infrared"]);
  expect((await engineOpacities(page))["Hubble - Optical"]).toBe(0.4);
  await page.locator(".layer-row", { hasText: "JWST - MIRI" }).getByRole("slider").fill("25");
  await expect.poll(() => new URL(page.url()).searchParams.get("layers"))
    .toBe("jwst-miri:25,hubble-optical:40,roman-infrared");
  // Back to the opening set: the parameter goes away.
  await page.getByRole("button", { name: "Reset", exact: true }).click();
  await expect.poll(() => new URL(page.url()).searchParams.get("layers")).toBe(null);
  expect(errors).toEqual([]);
});

// Engine opacity and enabled state of Roman and its extra-contrast rendering.
const romanPair = (page: Page) => page.evaluate(() => {
  const a = (window as unknown as { orionApp: OrionApp }).orionApp;
  const key = Object.keys(a.layerByKey).find((k) => k.startsWith("Roman - Infrared::")) as string;
  const base = a.layerByKey[key]; const alt = a.variantLayerByKey[key];
  const r = (x: number) => Math.round(x * 100) / 100;
  return { base: r(base.get_opacity()), alt: r(alt.get_opacity()), baseOn: base.get_enabled(), altOn: alt.get_enabled() };
});

test("Roman's thumbnail toggle swaps in the extra-contrast rendering, kept in the URL", async ({ page }) => {
  const errors = collectErrors(page);
  await start(page, "./?debug=1");
  await page.waitForTimeout(3000);
  expect(await romanPair(page)).toEqual({ base: 1, alt: 0, baseOn: true, altOn: false });
  const roman = page.locator(".layer-row", { hasText: "Roman - Infrared" });
  const toggle = roman.getByRole("button", { name: "Extra contrast: Roman - Infrared" });
  await expect(toggle).toHaveAttribute("aria-pressed", "false");
  // Only Roman has one, and it is not a row of its own.
  await expect(page.locator(".variant-toggle:visible")).toHaveCount(1);
  await expect(page.locator(".layer-row")).toHaveCount(places.length);
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  await expect.poll(() => romanPair(page)).toEqual({ base: 0, alt: 1, baseOn: false, altOn: true });
  await expect.poll(() => new URL(page.url()).searchParams.get("contrast")).toBe("roman-infrared");
  // Its slider now drives the contrast rendering.
  await roman.getByRole("slider").fill("50");
  await expect.poll(() => romanPair(page)).toEqual({ base: 0, alt: 0.5, baseOn: false, altOn: true });
  await toggle.click();
  await expect.poll(() => romanPair(page)).toEqual({ base: 0.5, alt: 0, baseOn: true, altOn: false });
  await expect.poll(() => new URL(page.url()).searchParams.get("contrast")).toBe(null);
  // And a link opens on it.
  await page.goto("./?debug=1&contrast=roman-infrared");
  await waitForApp(page);
  await expect(page.locator(".variant-toggle:visible")).toHaveAttribute("aria-pressed", "true");
  await expect.poll(() => romanPair(page)).toEqual({ base: 0, alt: 1, baseOn: false, altOn: true });
  expect(errors).toEqual([]);
});

test("on a phone the contrast toggle sits in Roman's slider row and still works", async ({ page }) => {
  await page.setViewportSize({ width: 448, height: 900 });
  await start(page, "./?debug=1");
  const roman = page.locator(".layer-row", { hasText: "Roman - Infrared" });
  const toggle = roman.getByRole("button", { name: "Extra contrast: Roman - Infrared" });
  await expect(toggle).toHaveCount(1);
  await expect(toggle).toHaveClass(/in-row/);
  // Every row's name starts at the same x.
  const lefts = await page.locator(".layer-name").evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().left)));
  expect(new Set(lefts).size).toBe(1);
  await toggle.click();
  await expect.poll(() => romanPair(page)).toEqual({ base: 0, alt: 1, baseOn: false, altOn: true });
});

test("guided tour steps through stops, each a scene of layers", async ({ page }) => {
  await page.goto("./?debug=1");
  await waitForApp(page);
  await page.getByRole("button", { name: /Take the guided tour/ }).click();
  await expect(page.locator(".tour-label")).toContainText("1 of 7");
  await expect.poll(() => shownNames(page), { timeout: 15_000 }).toEqual(["Matt Harbison - HA-LRGB"]);
  await page.getByRole("button", { name: /^Next/ }).click();
  await expect(page.locator(".tour-label")).toContainText("2 of 7");
  await expect.poll(() => shownNames(page), { timeout: 15_000 }).toEqual(["Matt Harbison - HA-LRGB", "Roman - Infrared"]);
});

test("kiosk mode reaches the attract loop after idling", async ({ page }) => {
  await page.goto("./?kiosk=1&kioskIdle=5");
  await waitForApp(page);
  await expect(page.locator(".kiosk-hint")).toBeVisible({ timeout: 30_000 });
  await page.mouse.click(400, 400);
  await expect(page.locator(".kiosk-hint")).toHaveCount(0);
});

test("kiosk stats panel loads on its own", async ({ page }) => {
  await page.goto("./?kioskStats=1");
  await expect(page.locator(".kiosk-stats")).toBeVisible();
});

test("no serious accessibility violations (O6)", async ({ page }) => {
  await page.goto("./");
  await waitForApp(page);
  for (const phase of ["intro", "main"]) {
    if (phase === "main") {
      await page.getByRole("button", { name: "Start exploring" }).click();
      await expect(page.locator(".intro-backdrop")).toHaveCount(0);
    }
    const results = await new AxeBuilder({ page }).exclude("canvas").analyze();
    const serious = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
    expect(serious.map((v) => `${phase}: ${v.id}: ${v.help} at ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
  }
});

for (const [w, h] of [[375, 667], [844, 390], [768, 1024]]) {
  test(`no overlapping panels at ${w}x${h} (O13)`, async ({ browser }) => {
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, hasTouch: true });
    const page = await ctx.newPage();
    await start(page);
    await expect(page.locator(".description-panel")).toBeVisible();
    await page.waitForTimeout(400);
    const boxes = await page.evaluate(() => {
      const r = (sel: string) => {
        const b = document.querySelector(sel)?.getBoundingClientRect();
        return b ? { sel, l: b.left, r: b.right, t: b.top, b: b.bottom } : null;
      };
      return [r(".description-panel"), r(".layer-panel"), r(".top-left-controls")].filter(Boolean);
    });
    const hits: string[] = [];
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i]!, b = boxes[j]!;
        if (a.l < b.r - 1 && b.l < a.r - 1 && a.t < b.b - 1 && b.t < a.b - 1) { hits.push(`${a.sel} × ${b.sel}`); }
      }
    }
    expect(hits).toEqual([]);
    await ctx.close();
  });
}

// One layer alone at a spot, once its tiles have arrived.
async function settledView(page: Page, layer: string, ra: number, dec: number, heightArcsec: number): Promise<Buffer> {
  await page.evaluate(([name, r, d, h]) => {
    const a = (window as unknown as { orionApp: OrionApp }).orionApp;
    for (const key of Object.keys(a.layerByKey)) { a.setOpacity(key, key.startsWith(`${name}::`) ? 100 : 0); }
    const D2R = Math.PI / 180;
    // zoomDeg is 6 times the height of the view in degrees.
    a.gotoRADecZoom({ raRad: Number(r) * D2R, decRad: Number(d) * D2R, zoomDeg: Number(h) / 3600 * 6, instant: true });
  }, [layer, ra, dec, heightArcsec] as [string, number, number, number]);
  // Wait for the sharp tiles: until the view stops changing.
  let last = Buffer.alloc(0);
  let still = 0;
  for (let i = 0; i < 40 && still < 3; i++) {
    await page.waitForTimeout(1000);
    const shot = await page.screenshot();
    still = shot.equals(last) ? still + 1 : 0;
    last = shot;
  }
  return last;
}

// Registration (README): stars from Gaia DR3 must sit on their published
// positions in every image that shows them. Read off the rendered view, so it
// covers the placements in orion.wtml, the warps in registration.json and the
// engine patches in src/registration.ts together. Before them the sharp images
// missed these stars by 0.08" to 0.29", and Harbison's by several arcseconds.
async function starOffset(page: Page, layer: string, ra: number, dec: number, heightArcsec: number): Promise<number> {
  const shot = await settledView(page, layer, ra, dec, heightArcsec);
  // Brightness centroid within a gaussian window that starts at the centre.
  return page.evaluate(async ([png, height]) => {
    const img = new Image();
    img.src = `data:image/png;base64,${png}`;
    await img.decode();
    const canvas = document.createElement("canvas");
    const half = 80;
    canvas.width = canvas.height = 2 * half;
    const ctx = canvas.getContext("2d") as CanvasRenderingContext2D;
    ctx.drawImage(img, half - img.width / 2, half - img.height / 2);
    const px = ctx.getImageData(0, 0, 2 * half, 2 * half).data;
    const light = Array.from({ length: 4 * half * half }, (_, i) => px[4 * i] + px[4 * i + 1] + px[4 * i + 2]);
    const sky = light.slice().sort((p, q) => p - q)[Math.floor(light.length / 2)];
    let x = half;
    let y = half;
    for (let n = 0; n < 40; n++) {
      let sum = 0;
      let sx = 0;
      let sy = 0;
      light.forEach((v, i) => {
        const dx = (i % (2 * half)) + 0.5 - x;
        const dy = Math.floor(i / (2 * half)) + 0.5 - y;
        const w = Math.max(0, v - sky) * Math.exp(-(dx * dx + dy * dy) / (2 * 14 * 14));
        sum += w;
        sx += w * dx;
        sy += w * dy;
      });
      if (sum <= 0) { return Infinity; }
      x += 2 * sx / sum;
      y += 2 * sy / sum;
    }
    return Math.hypot(x - half, y - half) * Number(height) / img.height;
  }, [shot.toString("base64"), heightArcsec] as [string, number]);
}

test("stars land on their Gaia positions in every image", async ({ page }) => {
  test.setTimeout(600_000);
  await start(page, "./?debug=1&markers=none&layers=none");
  await page.waitForTimeout(4000);
  await page.addStyleTag({ content: "#main-content > *:not(.wwtelescope-component) { display: none !important; }" });
  for (const [ra, dec] of [[83.76738, -5.37344], [83.821506, -5.446015], [83.803281, -5.344174]]) {
    for (const layer of ["JWST - NIRCam Short-wavelength", "Hubble - Optical", "Roman - Infrared"]) {
      expect(await starOffset(page, layer, ra, dec, 16), `${layer} at ${ra}, ${dec}`).toBeLessThan(0.06);
    }
  }
  // Within one of Harbison's pixels, 1.64". The first star is right on a join
  // between his panels, the hardest place (1.3"). The others are in strips beside
  // joins, which a smoother warp leaves 3" to 5" off.
  for (const [ra, dec] of [[83.859051, -5.804626], [83.019822, -5.169212], [84.538771, -5.174914], [84.085705, -5.69434]]) {
    expect(await starOffset(page, "Matt Harbison - HA-LRGB", ra, dec, 300), `Harbison at ${ra}, ${dec}`).toBeLessThan(1.64);
  }
});

// The warp bends a sharp tile's edges, so a coarser tile beside it has to bend
// the same way or the sky shows through the gap as a thin line. Some of the
// tiles are held back to put coarse and sharp ones side by side, as they are
// while loading, and the sky behind is painted green.
test("no gaps between coarse and sharp tiles", async ({ page }) => {
  test.setTimeout(300_000);
  const cors = { "access-control-allow-origin": "*" };
  const green = Buffer.from(await page.evaluate(() => {
    const c = document.createElement("canvas");
    c.width = c.height = 256;
    const ctx = c.getContext("2d") as CanvasRenderingContext2D;
    ctx.fillStyle = "#00ff00";
    ctx.fillRect(0, 0, 256, 256);
    return c.toDataURL("image/png").split(",")[1];
  }), "base64");
  let skies = 0;
  await page.route(/_dsm2020\//, (route) => {
    skies++;
    return route.fulfill({ status: 200, contentType: "image/png", headers: cors, body: green });
  });
  let held = 0;
  await page.route(/(7_year_orion|heic0601a)\/\d+\/\d+\/\d+_\d+\.png/, (route) => {
    const [, level, y, x] = (route.request().url().match(/(\d+)\/(\d+)\/\d+_(\d+)\.png/) ?? []).map(Number);
    // A fixed but scattered 40% of them.
    const roll = ((y * 73856093 ^ x * 19349663 ^ level * 83492791) >>> 0) % 100;
    if (level < 3 || roll >= 40) { return route.continue(); }
    held++;
    return route.fulfill({ status: 404, headers: cors, body: "" });
  });

  // Narrow enough for every view to stay inside its image.
  await page.setViewportSize({ width: 720, height: 1280 });
  await start(page, "./?debug=1&markers=none&layers=none");
  await page.waitForTimeout(4000);
  await page.addStyleTag({ content: "#main-content > *:not(.wwtelescope-component) { display: none !important; }" });
  for (const [layer, ra, dec, height] of [
    ["Matt Harbison - HA-LRGB", 87, 4, 12],
    ["Matt Harbison - HA-LRGB", 80, 1, 7],
    ["Matt Harbison - HA-LRGB", 83.85, -5.4, 4.5],
    ["Matt Harbison - HA-LRGB", 83.85, -5.4, 1.5],
    ["Hubble - Optical", 83.8, -5.42, 0.12],
  ] as [string, number, number, number][]) {
    const shot = await settledView(page, layer, ra, dec, height * 3600);
    const gap = await page.evaluate(async (png) => {
      const img = new Image();
      img.src = `data:image/png;base64,${png}`;
      await img.decode();
      const canvas = document.createElement("canvas");
      canvas.width = img.width;
      canvas.height = img.height;
      const ctx = canvas.getContext("2d") as CanvasRenderingContext2D;
      ctx.drawImage(img, 0, 0);
      const px = ctx.getImageData(0, 0, img.width, img.height).data;
      let n = 0;
      for (let i = 0; i < px.length; i += 4) {
        if (px[i + 1] - Math.max(px[i], px[i + 2]) > 18) { n++; }
      }
      return n;
    }, shot.toString("base64"));
    // A stray pixel can slip through where tiles meet, warp or no warp; a gap
    // is hundreds.
    expect(gap, `green pixels in ${layer} at ${ra}, ${dec}`).toBeLessThan(10);
  }
  expect(held).toBeGreaterThan(0);
  expect(skies).toBeGreaterThan(0);
});
