import { api, expect, letters, open, test, toast } from "./helpers";

test.describe.configure({ mode: "serial" });

const child = `Mira ${letters().replace(/^./, (c) => c.toUpperCase())}`;
let number = "", tracking = "";

test("a family applies online and can follow the application", async ({ page }) => {
  await page.goto("/apply/nilgiri-valley-school");
  await expect(page.getByRole("heading", { name: "Apply to Nilgiri Valley School" })).toBeVisible();
  await page.getByRole("button", { name: "Send application" }).click();
  await expect(page.getByText("This is required.").first()).toBeVisible();
  await page.getByLabel("Class applied for").selectOption({ label: "Class 3" });
  await page.getByLabel("Child's name").fill(child);
  await page.getByLabel("Gender").selectOption("female");
  await page.getByLabel("Date of birth").fill("2018-03-09");
  await page.getByLabel("Parent or guardian").fill("Test Guardian");
  await page.getByLabel("Phone").fill("+91 50000 33333");
  await page.getByRole("button", { name: "Send application" }).click();
  await expect(page.getByRole("heading", { name: "Application received" })).toBeVisible();
  [number, tracking] = await page.locator("dd strong").allTextContents();
  await page.goto("/apply/nilgiri-valley-school");
  await page.getByLabel("Application number").fill(number);
  await page.getByLabel("Tracking code").fill(tracking);
  await page.getByRole("button", { name: "Check" }).click();
  await expect(page.getByText(`${child}:`)).toBeVisible();
});

test("the office reviews, offers a seat and enrols the child", async ({ page, request }) => {
  await open(page, "admin");
  await page.goto(`/app/admissions?q=${number}`);
  await page.getByRole("link", { name: new RegExp(child) }).click();
  await page.getByRole("button", { name: "Start review" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Start review" }).click();
  await toast(page, "Application moved");
  await page.getByRole("button", { name: "Offer a seat", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Offer a seat", exact: true }).click();
  await toast(page, "Application moved");
  await page.getByRole("button", { name: "Enrol the student" }).click();
  const section = page.getByRole("dialog").getByLabel("Section");
  await section.selectOption({ index: 1 });
  await page.getByRole("dialog").getByRole("button", { name: "Enrol" }).click();
  await toast(page, "Student enrolled");
  await expect(page.getByRole("heading", { name: child })).toBeVisible();
  await expect(page.getByText("Class 3")).toBeVisible();

  // Fees that apply from today were issued with the enrolment.
  const admin = await api(request, "admin");
  const { items } = await admin.json(`/students?q=${encodeURIComponent(child)}`);
  const account = await admin.json(`/fees/students/${items[0].id}`);
  expect(account.invoices.length).toBeGreaterThan(0);

  // The child leaves again, so the demo school keeps its size.
  const left = await admin.post(`/students/${items[0].id}/leave-school`, { status: "withdrawn", on: new Date().toISOString().slice(0, 10), reason: "Browser test" });
  expect(left.ok()).toBeTruthy();
});
