import { as, expect, open, test, toast } from "./helpers";

test("the platform owner suspends a school and restores it", async ({ page }) => {
  await open(page, "owner", "/console/schools?q=River+Bend");
  await page.getByRole("link", { name: /River Bend School/ }).click();
  await expect(page.getByText("A school's own records stay private to the school.")).toBeVisible();
  await page.getByRole("button", { name: "Suspend" }).click();
  await page.getByLabel("Reason").fill("Browser test");
  await page.getByRole("button", { name: "Suspend school" }).click();
  await toast(page, "Saved");
  await expect(page.getByText("Suspended").first()).toBeVisible();
  await page.getByRole("button", { name: "Restore access" }).click();
  await toast(page, "Saved");
  await page.goto("/console/audit");
  await expect(page.getByRole("table", { name: "Audit log" })).toContainText("River Bend School");
});

test("finance staff can't suspend a school or change prices", async ({ page }) => {
  await open(page, "finance", "/console/schools?q=River+Bend");
  await page.getByRole("link", { name: /River Bend School/ }).click();
  await expect(page.getByRole("heading", { name: "River Bend School" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Suspend" })).toHaveCount(0);
  await page.goto("/console/plans");
  await expect(page.getByRole("button", { name: "Edit" })).toHaveCount(0);
});

test("a demo request from the public site reaches the console", async ({ page, browser }) => {
  const name = `Lead ${Date.now() % 1000000}`;
  await page.goto("/demo");
  await page.getByLabel("Your name").fill(name);
  await page.getByLabel("Email").fill("lead@school.example");
  await page.getByLabel("School", { exact: true }).fill("Test School");
  await page.getByRole("button", { name: "Ask for a demo" }).click();
  await expect(page.getByText("Thank you, we have your message")).toBeVisible();
  const owner = await as(browser, "owner", false, "/console/leads");
  const row = owner.getByRole("row").filter({ hasText: name });
  await row.getByRole("combobox").selectOption("contacted");
  await toast(owner, "Saved");
});

test("system health shows every service working", async ({ page }) => {
  await open(page, "owner", "/console/system");
  await expect(page.getByText("PostgreSQL")).toBeVisible();
  await expect(page.getByText("Down")).toHaveCount(0);
});
