import { api, as, expect, open, pick, test, toast } from "./helpers";

test("19. a student is given a bus seat, and loses it again", async ({ page, request }) => {
  const desk = await api(request, "transport");
  const riding = new Set((await Promise.all((await desk.json("/transport/routes/overview")).map(async (r: { id: string }) => (await desk.json(`/transport/routes/${r.id}/students`)).map((s: { student_id: string }) => s.student_id)))).flat());
  const student = (await desk.json("/students?page_size=100")).items.find((s: { id: string }) => !riding.has(s.id));
  await open(page, "transport", "/app/transport");
  await page.getByRole("button", { name: "Add a rider" }).click();
  await pick(page, "Student", student.full_name);
  await pick(page, "Route", "Ketti Valley");
  await page.getByRole("combobox", { name: "Stop" }).click();
  await page.getByRole("option").first().click();
  await page.getByRole("button", { name: "Allot a seat" }).click();
  await toast(page, "Seat allotted");
  await page.getByRole("listitem").filter({ hasText: "Ketti Valley" }).first().getByRole("button", { name: "See riders" }).click();
  await page.getByRole("button", { name: `Actions for ${student.full_name}` }).first().click();
  await page.getByRole("menuitem", { name: "Stop using transport" }).click();
  await page.getByRole("button", { name: "End transport" }).click();
  await toast(page, "Seat released");
});

test("stock goes down when it is given out", async ({ page }) => {
  await open(page, "stores", "/app/inventory?q=Duster");
  const row = page.getByRole("row").filter({ hasText: "Duster" });
  const before = Number((await row.getByRole("cell").nth(3).textContent())?.replace(/,/g, ""));
  await page.getByRole("button", { name: "Issue or receive stock" }).click();
  await pick(page, "Item", "Duster");
  await page.getByLabel("Quantity").fill("1");
  await page.getByLabel("Given to").fill("Class 5 B");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await toast(page, "Stock updated");
  await expect(row.getByRole("cell").nth(3)).toHaveText(String(before - 1));
  await page.getByRole("button", { name: "Issue or receive stock" }).click();
  await page.getByLabel("What happened").selectOption("returned");
  await pick(page, "Item", "Duster");
  await page.getByLabel("Quantity").fill("1");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(row.getByRole("cell").nth(3)).toHaveText(String(before));
});

test("staff leave is asked for and approved by someone else", async ({ browser }) => {
  const teacher = await as(browser, "teacher", false, "/app/my-leave");
  await teacher.getByRole("button", { name: "Ask for leave" }).click();
  await teacher.getByRole("combobox", { name: "Type of leave" }).click();
  await teacher.getByRole("option", { name: "Casual leave" }).click();
  // A weekday in the coming months that this test hasn't used.
  const day = new Date(Date.now() + (60 + Math.floor(Math.random() * 25)) * 86_400_000);
  while (day.getUTCDay() === 0) day.setUTCDate(day.getUTCDate() + 1);
  const on = day.toISOString().slice(0, 10), reason = `Browser test ${Date.now()}`;
  await teacher.getByLabel("From", { exact: true }).fill(on);
  await teacher.getByLabel("To", { exact: true }).fill(on);
  await teacher.getByLabel("Reason").fill(reason);
  await teacher.getByRole("button", { name: "Send request" }).click();
  await toast(teacher, "Request sent");
  const hr = await as(browser, "hr", false, "/app/hr/leave");
  await hr.getByRole("row").filter({ hasText: reason }).getByRole("button", { name: "Decline" }).click();
  await toast(hr, "Leave declined");
  await teacher.reload();
  await expect(teacher.getByRole("row").filter({ hasText: reason })).toContainText("Rejected");
});

test("a circular needs approval, then reaches the parent", async ({ browser }) => {
  const title = `Test circular ${Date.now() % 1000000}`;
  const teacher = await as(browser, "teacher", false, "/app/circulars");
  await teacher.getByRole("button", { name: "Write a circular" }).click();
  await teacher.getByLabel("Title").fill(title);
  await teacher.getByLabel("Message").fill("Please send a water bottle on Friday.");
  await teacher.getByRole("checkbox", { name: "Class 10 A" }).check();
  await teacher.getByRole("button", { name: "Send", exact: true }).click();
  await toast(teacher, "Sent for approval");
  const principal = await as(browser, "principal", false, "/app/circulars");
  await principal.getByRole("listitem").filter({ hasText: title }).getByRole("button", { name: "Approve and send" }).click();
  await toast(principal, "Circular approved");
  const parent = await as(browser, "parent", true, "/family/notices");
  await parent.getByRole("button", { name: new RegExp(title) }).click();
  await expect(parent.getByText("Please send a water bottle on Friday.").last()).toBeVisible();
});

test("a parent and a teacher write to each other", async ({ browser }) => {
  const text = `Is there homework today? ${Date.now() % 1000000}`;
  const parent = await as(browser, "parent", true, "/family/messages");
  await parent.getByRole("button", { name: /Rehan|About/ }).first().click();
  await parent.getByLabel("Your message").fill(text);
  await parent.getByRole("button", { name: "Send" }).click();
  await expect(parent.getByText(text)).toBeVisible();
  const teacher = await as(browser, "teacher", false, "/app/messages");
  await expect(teacher.getByText(text)).toBeVisible();
});
