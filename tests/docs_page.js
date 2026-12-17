// The page of the API in a browser without a window: GET /api/dock-door/docs as Sam (his login, which the browser
// gives when the page asks for it), Swagger UI on the description built from the class DockDoor.Api.Rest (the web
// application /api/dock-door/docs that ApiDocs.Auto made for /api/dock-door), and "Try it out" on GET /lots/next: the
// item comes filled in from the example of the method's description, "Execute" calls the API, and the page shows the
// same answer as the same call made by the page itself. Every operation of /api/dock-door/docs/openapi.json is on the
// page, and the page asks for nothing outside the app. Both addresses of the page, without and with the slash at the
// end, each in a browser of its own, where the login was given to the page only.
// Needs Node 18 or later and Playwright with its Chromium (as tests/judge_path.js):
//   NODE_PATH=$(npm root -g) node tests/docs_page.js
// APP_URL: the app (default http://localhost:52775; the gatekeeper of the online demo works too: the page of its claim
// gives the tab a seat first); SHOTS: a folder for the screens of the page (docs-page-1366x900.png) and of the answer
// of the call (docs-1366x900.png).
"use strict";
const { chromium } = require("playwright");
const path = require("path");

const APP = process.env.APP_URL || "http://localhost:52775";
const SAM = {username: "sam", password: process.env.SAM_PASSWORD || "dockdoor"};
let ok = 0, failed = 0;

function check(name, expected, got) {
  if (JSON.stringify(expected) === JSON.stringify(got)) { ok++; console.log("ok: " + name); }
  else { failed++; console.log("FAIL: " + name + ": expected " + JSON.stringify(expected) + ", got " + JSON.stringify(got)); }
}

async function tryIt(browser, address, shots) {
  const context = await browser.newContext({httpCredentials: SAM, viewport: {width: 1366, height: 900}});
  const page = await context.newPage();
  const errors = [], outside = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", m => { if (m.type() === "error") errors.push(m.text()); });
  page.on("request", r => { const u = r.url(); if (!u.startsWith("data:") && new URL(u).origin !== new URL(APP).origin) outside.push(u); });
  try {
    const start = Date.now();
    await page.goto(APP + address);
    await page.locator(".opblock").first().waitFor({state: "visible", timeout: 60000});
    console.log("time: the page " + address + " with its operations: " + ((Date.now() - start) / 1000).toFixed(2) + " s");
    if (shots) await page.screenshot({path: path.join(process.env.SHOTS, "docs-page-1366x900.png")});
    const spec = await page.evaluate(() => fetch("/api/dock-door/docs/openapi.json").then(r => r.json()));
    const ops = Object.entries(spec.paths).flatMap(([p, v]) => Object.keys(v).map(m => m.toUpperCase() + " " + p)).sort();
    const shown = (await page.locator(".opblock").evaluateAll(els => els.map(e =>
      e.querySelector(".opblock-summary-method").textContent.trim() + " " + e.querySelector(".opblock-summary-path").getAttribute("data-path")))).sort();
    check(address + ": the title of the class and every operation of openapi.json (" + ops.length + ")",
      [spec.info.title, ops], [await page.locator(".info .title").evaluate(e => e.firstChild.textContent.trim()), shown]);

    // Try it out: GET /lots/next, a call that only reads
    const op = page.locator("#operations-lots-NextLot");
    await op.locator(".opblock-summary").click();
    await op.getByRole("button", {name: "Try it out"}).click();
    const item = op.locator("tr[data-param-name='item'] input");
    check(address + ": Try it out: the item is filled in from the example of the description", "PART003", await item.inputValue());
    const t0 = Date.now();
    await op.getByRole("button", {name: "Execute"}).click();
    const status = op.locator(".live-responses-table tbody .response-col_status").first();
    await status.waitFor({state: "visible", timeout: 30000});
    console.log("time: Execute: " + ((Date.now() - t0) / 1000).toFixed(2) + " s");
    // the request the page made (Try it out also fills the optional parameters with their examples) and its answer
    const url = (await op.locator(".request-url pre").first().textContent()).trim();
    const code = (await status.textContent()).trim();
    const shown2 = await op.locator(".live-responses-table tbody .response-col_description pre").first().textContent();
    let body = null;
    try { body = JSON.parse(shown2); } catch (e) { body = shown2; }
    const direct = await page.evaluate(u => fetch(u).then(r => r.json()), url);
    console.log("Execute: GET " + url);
    check(address + ": Execute: GET /api/dock-door/lots/next?item=PART003 of this app, 200 and the same lot as the same call from the page itself",
      ["200", true, direct, "PART003"], [code, url.startsWith(new URL(APP).origin + "/api/dock-door/lots/next?item=PART003"), body, body && body.item]);
    if (shots) {
      await op.locator(".live-responses-table").first().scrollIntoViewIfNeeded();
      await page.screenshot({path: path.join(process.env.SHOTS, "docs-1366x900.png")});
    }
    check(address + ": the page asked nothing outside the app", [], outside);
    check(address + ": no error in the page", [], errors);
  } finally {
    await context.close();
  }
}

async function main() {
  const browser = await chromium.launch({headless: true});
  try {
    await tryIt(browser, "/api/dock-door/docs", !!process.env.SHOTS);
    await tryIt(browser, "/api/dock-door/docs/", false);
  } finally {
    await browser.close();
  }
  console.log(ok + " ok, " + failed + " failed");
  process.exit(failed ? 1 : 0);
}

main().catch(e => { console.log("FAIL: stopped with " + e.message); process.exit(1); });
