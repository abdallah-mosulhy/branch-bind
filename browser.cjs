// Optional browser regression suite. Requires Playwright with locally installed browsers.
const { chromium, firefox, webkit } = require("playwright");
const { pathToFileURL } = require("node:url");
const { resolve } = require("node:path");
const { execFileSync } = require("node:child_process");
const { readFileSync } = require("node:fs");
const assert = require("node:assert/strict");
const py =
  process.env.PYTHON || (process.platform === "win32" ? "py" : "python3");
const args = py === "py" ? ["-3"] : [];
const report = JSON.parse(
  execFileSync(py, [...args, "-I", "-B", "branch_bind.py", "--demo", "--json"]),
);
const file = (buffer) => ({
  name: "report.json",
  mimeType: "application/json",
  buffer,
});
const upload = (page, data) =>
  page.locator("#file").setInputFiles(file(Buffer.from(JSON.stringify(data))));
async function test(engine) {
  const browser = await engine.launch(
    engine === chromium && process.env.CHROME_CHANNEL
      ? { channel: process.env.CHROME_CHANNEL }
      : {},
  );
  try {
    const page = await browser.newPage({
      viewport: { width: 1360, height: 1010 },
      acceptDownloads: true,
    });
    page.setDefaultTimeout(6000);
    const network = [],
      errors = [];
    page.on("request", (r) => {
      if (!/^(file|blob):/.test(r.url())) network.push(r.url());
    });
    page.on("pageerror", (error) => errors.push(String(error)));
    await page.goto(pathToFileURL(resolve("index.html")).href);
    const content = (sel) => page.locator(sel).innerText();
    const wait = async (text) =>
      page
        .getByText(text, { exact: true })
        .first()
        .waitFor({ state: "visible" });
    await page
      .locator(".wires svg path")
      .first()
      .waitFor({ state: "attached" });
    assert.equal(await content("#total"), "4");
    assert.equal(await page.locator(".wires svg path").count(), 4);
    assert.equal(await page.locator(".item").count(), 4);
    const controls = await page.locator(".wires svg").boundingBox();
    assert.ok(controls.width > 50 && controls.height > 100);
    const first = await page.locator(".terminal").first().boundingBox(),
      second = await page.locator(".terminal").nth(1).boundingBox();
    assert.ok(Math.abs(first.x + first.width - controls.x) < 1);
    assert.ok(Math.abs(second.x - controls.x - controls.width) < 1);
    if (engine === chromium && process.env.SAVE_PREVIEW)
      await page.screenshot({ path: "preview.png", fullPage: true });
    await page.locator(".item").nth(1).focus();
    await page.keyboard.press("Enter");
    assert.match(await content("#detail"), /multiple values/);
    await page.selectOption("#who", "stock");
    assert.equal(await page.locator(".item").count(), 1);
    await wait("**options[region]");
    const save = page.waitForEvent("download");
    await page.locator("#save").click();
    const saved = await save;
    const body = readFileSync(await saved.path(), "utf8");
    assert.match(body, /warehouse.py:2/);
    assert.doesNotMatch(body, /checkout.py/);
    await page.selectOption("#which", "gap");
    await wait("No matching items");
    await page.selectOption("#who", "");
    await wait("unpacked arguments");
    const live = structuredClone(report);
    live.base = "a".repeat(40);
    live.agents = {
      client: "1".repeat(40),
      api: "b".repeat(40),
      stock: "c".repeat(40),
    };
    const danger = '<img src="https://invalid.invalid/" onerror="alert(1)">';
    live.paths.checkout = danger;
    live.findings = Array.from({ length: 9 }, (_, i) => ({
      ...report.findings[0],
      line: i + 15,
    }));
    live.evaluatedPairs = 9;
    await upload(page, live);
    await wait("1–6 of 10");
    assert.match(await content("#rows"), /<img/);
    assert.equal(await page.locator("img").count(), 0);
    await page.click("#next");
    await wait("7–10 of 10");
    await page.click("#prev");
    await wait("1–6 of 10");
    await upload(page, { format: "branch-bind/1" });
    await page.locator("#error").waitFor({ state: "visible" });
    assert.equal(await content("#total"), "9");
    await page.locator("#file").setInputFiles(file(Buffer.alloc(5242881)));
    await page.locator("#error").filter({ hasText: "5 MiB" }).waitFor();
    await upload(page, {
      ...report,
      findings: [],
      gaps: [],
      evaluatedPairs: 0,
    });
    await wait("No reported findings");
    assert.match(await content("#detail"), /Zero pairs/);
    await upload(page, report);
    await wait("1–4 of 4");
    for (const width of [320, 375, 690, 768, 900, 1200]) {
      await page.setViewportSize({ width, height: 860 });
      const sizes = await page.evaluate(() => ({
        w: document.documentElement.scrollWidth,
        wire: document.querySelector(".wires svg").getBoundingClientRect()
          .width,
      }));
      assert.ok(
        sizes.w <= width && sizes.wire > 15,
        JSON.stringify({ width, ...sizes }),
      );
    }
    await page.click("#demo");
    await page.locator(".wires path").first().waitFor({ state: "attached" });
    assert.deepEqual(network, []);
    assert.deepEqual(errors, []);
    console.log(engine.name(), browser.version(), "passed");
  } finally {
    await browser.close();
  }
}
(async () => {
  for (const engine of [chromium, firefox, webkit]) await test(engine);
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
