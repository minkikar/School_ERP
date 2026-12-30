/** Captures screens for review: node shots.mjs <out-dir> <role> <desktop|phone> <path> [path…]
 *  Also reports page errors, failed requests and sideways scrolling, which a picture can hide. */
import { mkdirSync } from "node:fs";
import { chromium } from "@playwright/test";
import { BASE, PASSWORD, ROLES } from "./roles.mjs";

const [out, role, size, ...paths] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
const browser = await chromium.launch({ channel: "msedge" });
const phone = size === "phone";
const context = await browser.newContext({ viewport: phone ? { width: 390, height: 844 } : { width: 1366, height: 820 }, isMobile: phone, hasTouch: phone, timezoneId: "Asia/Kolkata", locale: "en-IN", reducedMotion: "reduce" });
const page = await context.newPage();
const problems = [];
const names = [];
let where = "sign-in";
page.on("pageerror", (e) => problems.push(`${where}: page error: ${e.message.slice(0, 160)}`));
page.on("console", (m) => m.type() === "error" && !/status of 401/.test(m.text()) && problems.push(`${where}: console: ${m.text().slice(0, 200)}`));
page.on("response", (r) => r.status() >= 400 && r.status() !== 401 && problems.push(`${where}: ${r.status()} ${r.request().method()} ${r.url().replace(BASE, "")}`));
if (role !== "nobody") {
  await page.goto(`${BASE}/login`);
  await page.getByLabel("Email or sign-in ID").fill(ROLES[role]);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 20_000 });
}
for (const target of paths) {
  // "path@label" gives the file a name; "path#text" clicks something first.
  const [path, click] = target.split("##");
  where = target;
  await page.goto(BASE + path);
  await page.waitForLoadState("networkidle", { timeout: 15_000 }).catch(() => undefined);
  if (click) for (const text of click.split("|")) { await page.getByRole("button", { name: text }).first().click({ timeout: 5000 }).catch((e) => problems.push(`${where}: could not click ${text}`)); await page.waitForTimeout(700); }
  await page.waitForFunction(() => !document.querySelector(".skeleton"), undefined, { timeout: 8000 }).catch(() => problems.push(`${where}: still loading`));
  await page.waitForTimeout(250);
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  if (wide > 1) problems.push(`${where}: scrolls sideways by ${wide}px`);
  const name = `${role}-${size}-${path.replace(/^\//, "").replace(/[^a-z0-9]+/gi, "_").slice(0, 60) || "home"}${click ? "-" + click.replace(/[^a-z0-9]+/gi, "_").slice(0, 20) : ""}.jpeg`;
  await page.screenshot({ path: `${out}/${name}`, type: "jpeg", quality: 72, fullPage: !click && !phone ? false : !click });
  names.push(name);
}
// One picture with every screen, for a quick look at them together.
const sheet = await browser.newPage({ viewport: { width: phone ? 1500 : 1600, height: 400 } });
await sheet.goto(`file:///${out}/`).catch(() => undefined);
await sheet.setContent(`<body style="margin:0;background:#888;display:grid;gap:10px;padding:10px;align-items:start;grid-template-columns:repeat(${phone ? Math.min(6, names.length) : Math.min(2, names.length)},1fr)">${names.map((n) => `<img src="file:///${out}/${n}" style="width:100%">`).join("")}</body>`);
await sheet.waitForLoadState("load");
await sheet.waitForTimeout(300);
await sheet.screenshot({ path: `${out}/sheet-${process.env.SHEET ?? `${role}-${size}`}.jpeg`, type: "jpeg", quality: 78, fullPage: true });
console.log(`${names.length} screens in sheet-${process.env.SHEET ?? `${role}-${size}`}.jpeg`);
console.log(problems.length ? `PROBLEMS\n${[...new Set(problems)].join("\n")}` : "no problems");
await browser.close();
