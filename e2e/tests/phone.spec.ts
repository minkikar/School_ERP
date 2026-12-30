import AxeBuilder from "@axe-core/playwright";
import { type Role, as, expect, test, watchPage } from "./helpers";

/** 24. Every portal at phone size: nothing scrolls sideways, the menu works, and the pages pass an accessibility scan. */
const PAGES: [Role | "nobody", string[]][] = [
  ["nobody", ["/", "/pricing", "/features", "/register", "/login", "/apply/nilgiri-valley-school"]],
  ["teacher", ["/app", "/app/attendance/mark", "/app/timetable", "/app/courses", "/app/messages", "/app/exams/marks"]],
  ["parent", ["/family", "/family/attendance", "/family/fees", "/family/results", "/family/meetings", "/family/privacy"]],
  ["student", ["/learn", "/learn/courses", "/learn/assignments", "/learn/results", "/learn/timetable", "/learn/library"]],
  ["admin", ["/app", "/app/students", "/app/students/new", "/app/fees", "/app/reports", "/app/settings/roles"]],
  ["accounts", ["/app", "/app/fees?tab=collection", "/app/fees/receipts", "/app/expenses"]],
  ["owner", ["/console", "/console/schools", "/console/plans", "/console/system"]],
];

for (const [role, paths] of PAGES) test(`${role === "nobody" ? "the public site" : `the ${role}'s screens`} on a phone`, async ({ browser }) => {
  const page = role === "nobody" ? await (await browser.newContext({ viewport: { width: 360, height: 780 }, isMobile: true, hasTouch: true, baseURL: test.info().project.use.baseURL, reducedMotion: "reduce" })).newPage() : await as(browser, role, true);
  const problems = watchPage(page);
  await page.setViewportSize({ width: 360, height: 780 });
  for (const path of paths) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForFunction(() => !document.querySelector(".skeleton"));
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), `${path} scrolls sideways`).toBeLessThanOrEqual(0);
    const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
    expect(violations.map((v) => `${path}: ${v.id} (${v.nodes.length}) ${v.nodes[0].target.join(" ")}`)).toEqual([]);
  }
  if (role !== "nobody") {
    await page.getByRole("button", { name: "Menu" }).click();
    await expect(page.getByRole("dialog", { name: "Menu" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog", { name: "Menu" })).toHaveCount(0);
  }
  expect(problems).toEqual([]);
  await page.context().close();
});
