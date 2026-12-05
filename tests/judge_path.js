// The judge's path in a browser without a window, one problem from the data to the screen: Sam's first screen ->
// "Call first" on the first truck to call -> the supplier's page of its question -> the supplier answers with a new
// date -> Sam's first screen again. After each step it checks the lines of the page, at the end SCO itself (its REST
// API): the new date of the supply shipment and the issue closed with the supplier's name. It prints the time of each
// step and begins the recorded day again before and after (POST /api/dock-door/day/start-over, user superuser).
// Needs Node 18 or later and Playwright with its Chromium (npm install -g playwright && npx playwright install chromium):
//   NODE_PATH=$(npm root -g) node tests/judge_path.js
// APP_URL: the app (default http://localhost:52775); SHOTS: a folder for the last screen at 1366x900 and 390x844.
"use strict";
const { chromium } = require("playwright");
const path = require("path");

const APP = process.env.APP_URL || "http://localhost:52775";
const AUTH = "Basic " + Buffer.from("superuser:SYS").toString("base64");
const DOT = " " + String.fromCharCode(183) + " ", DASH = " " + String.fromCharCode(8212) + " ";
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const dm = iso => { const d = new Date(iso + "T00:00:00Z"); return d.getUTCDate() + " " + MONTHS[d.getUTCMonth()]; };
const part = name => String(name).replace(/\s*\([^)]*\)\s*$/, "");
let ok = 0, failed = 0;

function check(name, expected, got) {
  if (JSON.stringify(expected) === JSON.stringify(got)) { ok++; console.log("ok: " + name); }
  else { failed++; console.log("FAIL: " + name + ": expected " + JSON.stringify(expected) + ", got " + JSON.stringify(got)); }
}

async function api(p, method) {
  const r = await fetch(APP + p, {method: method || "GET", headers: {Authorization: AUTH}});
  return {status: r.status, body: await r.json().catch(() => null)};
}

// the door once the supplier processes have caught up with the clock: every question asked, none silent and not yet
// handed to Sam, every answered one closed
async function settled(timeout) {
  const end = Date.now() + (timeout || 30000);
  for (;;) {
    const {status, body} = await api("/api/dock-door/door/today");
    if (status === 200 && body.missing.every(m => m.issueId && !["opened", "silent"].includes(m.process.state)
      && (!m.answer || m.process.state === "answered"))) return body;
    if (Date.now() > end) throw new Error("the questions of the door were not all asked in " + (timeout || 30000) / 1000 + " s");
    await new Promise(r => setTimeout(r, 300));
  }
}

// one step of the path: its time in seconds
async function step(name, fn) {
  const start = Date.now();
  await fn();
  console.log("time: " + name + ": " + ((Date.now() - start) / 1000).toFixed(2) + " s");
}

async function main() {
  check("start over: the day from 09:00", 200, (await api("/api/dock-door/day/start-over", "POST")).status);
  const d = await settled();
  const call = d.needsSam.find(x => x.kind === "call_first");
  const sid = call.shipmentId, short = sid.slice(0, 8), c = call.covers;
  const newDate = new Date(Date.parse(d.asOf + "T00:00:00Z") + 86400000).toISOString().slice(0, 10);
  const due = String(Number(d.clock.slice(0, 2)) + 2).padStart(2, "0") + d.clock.slice(2);
  console.log("path: " + call.supplier + ", truck " + short + ", " + part(c.part) + " " + c.stock + " of " + c.floor + "; new date " + newDate);

  const browser = await chromium.launch({headless: true});
  const page = await browser.newPage({viewport: {width: 1366, height: 900}});
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  page.on("console", m => { if (m.type() === "error") errors.push(m.text()); });
  const missingRow = () => page.locator("#missing .row").filter({hasText: "truck " + short});
  try {
    await step("1. Sam's first screen", async () => {
      await page.goto(APP + "/dock-door/");
      await page.locator("#today").waitFor({state: "visible"});
    });
    check("1. the first screen: the title, the first truck to call in Needs Sam",
      [d.title, true], [await page.locator("#title").textContent(),
        await page.locator("#needs .need.call").first().textContent().then(t => t.includes("truck " + short))]);

    const called = "called first by Sam " + d.clock + DOT + "answer due by " + due + DOT + "then yours";
    await step("2. Call first", async () => {
      await page.locator("#needs .need.call").filter({hasText: "truck " + short}).getByRole("button", {name: "Call first"}).click();
      await missingRow().getByText(called).waitFor();
    });
    check("2. Call first: the line of the truck says \"" + called + "\"; Needs Sam has no Call first for it any more",
      [true, 0], [await missingRow().textContent().then(t => t.includes(called)),
        await page.locator("#needs .need.call").filter({hasText: "truck " + short}).count()]);

    await step("3. the supplier's page of the question", async () => {
      await missingRow().getByRole("link", {name: "supplier's page"}).click();
      await page.locator("#page").waitFor({state: "visible"});
    });
    check("3. the supplier's page: " + call.supplier + ", truck " + short + ", Sam's call on it",
      [call.supplier, true, true], [await page.locator("#who").textContent(),
        await page.locator("#trucks").textContent().then(t => t.includes("Truck " + short)),
        await page.locator("#question").textContent().then(t => t.includes("called you first at " + d.clock))]);

    await step("4. the supplier answers " + newDate, async () => {
      await page.locator("form.answer input[type=date]").first().fill(newDate);
      await page.getByRole("button", {name: "Send new date"}).click();
      await page.getByText("Thank you. The warehouse now expects truck " + short).waitFor();
    });

    const dueLine = "Due " + dm(newDate) + DASH + "new date from " + call.supplier;
    const closed = "issue closed by " + call.supplier;
    const above = part(c.part) + " back above the floor on " + dm(newDate) + ": " + c.after + " of " + c.floor;
    await step("5. Sam's first screen again, the issue closed", async () => {
      const end = Date.now() + 15000;
      for (;;) {
        await page.goto(APP + "/dock-door/");
        await page.locator("#today").waitFor({state: "visible"});
        if ((await missingRow().textContent()).includes(closed) || Date.now() > end) break;
        await page.waitForTimeout(300);
      }
    });
    const text = await missingRow().textContent();
    check("5. the line of the truck: \"" + dueLine + "\", \"" + closed + "\", \"" + above + "\"",
      [true, true, true], [text.includes(dueLine), text.includes(closed), text.includes(above)]);

    const after = await api("/api/dock-door/door/today");
    const m = after.body.missing.find(x => x.shipmentId === sid);
    const ship = await api("/api/SC/scdata/v1/supplyshipments/" + sid);
    const issue = await api("/api/SC/scdata/v1/issues/" + m.issueId);
    check("6. SCO itself: the supply shipment expected on " + newDate + ", its issue closed with the supplier's name",
      [newDate, "closed", call.supplier],
      [String(ship.body.estimatedTimeOfArrival).slice(0, 10), issue.body.status, issue.body.resolutionUser]);
    check("no error in the pages", [], errors);

    if (process.env.SHOTS) {
      await page.screenshot({path: path.join(process.env.SHOTS, "p1-1366x900.png"), fullPage: true});
      await page.setViewportSize({width: 390, height: 844});
      await page.reload();
      await page.locator("#today").waitFor({state: "visible"});
      await page.screenshot({path: path.join(process.env.SHOTS, "p1-390x844.png"), fullPage: true});
      const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
      check("the last screen at 390 px: no horizontal scroll", false, wide);
    }
  } finally {
    await browser.close();
    check("start over: the day from 09:00 again", 200, (await api("/api/dock-door/day/start-over", "POST")).status);
  }
  console.log(ok + " ok, " + failed + " failed");
  process.exit(failed ? 1 : 0);
}

main().catch(e => { console.log("FAIL: stopped with " + e.message); process.exit(1); });
