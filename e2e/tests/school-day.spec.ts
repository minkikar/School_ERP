import { api, as, expect, family, open, pick, test, toast } from "./helpers";

test.describe.configure({ mode: "serial" });

test("a teacher marks attendance on a phone and the parent sees it", async ({ browser, request }) => {
  const { older, first } = await family(request);
  const teacher = await as(browser, "teacher", true);
  await teacher.goto("/app/attendance/mark");
  await teacher.getByRole("combobox", { name: "Section" }).selectOption({ label: "Class 10 A" });
  await expect(teacher.getByRole("heading", { name: /Class 10 A/ })).toBeVisible();
  const child = teacher.getByRole("button", { name: new RegExp(`^${older.name}, roll number`) });
  await expect(child).toBeVisible();
  if ((await child.getAttribute("aria-pressed")) === "true") await child.click();
  await child.click();
  await expect(child).toHaveAttribute("aria-pressed", "true");
  await teacher.getByRole("button", { name: /Save/ }).click();
  await toast(teacher, "Attendance saved for Class 10 A");

  const parent = await as(browser, "parent", true);
  await expect(parent.getByRole("heading", { name: `${first} was marked absent today` })).toBeVisible();

  // Put it right again, so the test can be repeated.
  await teacher.goto("/app/attendance/mark");
  await teacher.getByRole("combobox", { name: "Section" }).selectOption({ label: "Class 10 A" });
  await teacher.getByRole("button", { name: new RegExp(`^${older.name}, roll number`) }).click();
  await teacher.getByRole("button", { name: "Save changes" }).click();
  await toast(teacher, "Attendance saved");
  await parent.goto("/family");
  await expect(parent.getByRole("heading", { name: `${first} is at school` })).toBeVisible();
});

test("a parent asks for leave and the class teacher approves it", async ({ browser }) => {
  const parent = await as(browser, "parent");
  await parent.goto("/family/attendance");
  await parent.getByRole("button", { name: "Ask for leave" }).click();
  const day = new Date(Date.now() + 40 * 86_400_000 + Math.floor(Math.random() * 20) * 86_400_000).toISOString().slice(0, 10);
  await parent.getByLabel("From").fill(day);
  await parent.getByLabel("To", { exact: true }).fill(day);
  const reason = `Cousin's wedding ${day}`;
  await parent.getByLabel("Reason").fill(reason);
  await parent.getByRole("button", { name: "Send request" }).click();
  await toast(parent, "Leave request sent");

  const teacher = await as(browser, "teacher");
  await teacher.goto("/app/attendance?tab=leave");
  const row = teacher.getByRole("row").filter({ hasText: reason });
  await row.getByRole("button", { name: "Approve" }).click();
  await toast(teacher, "Leave approved");
  await parent.reload();
  await expect(parent.getByRole("listitem").filter({ hasText: reason })).toContainText("Approved");
});

test("the timetable is copied, changed as a draft and shown to a teacher", async ({ page, browser }) => {
  await open(page, "admin");
  await page.goto("/app/timetable");
  await expect(page.getByRole("table", { name: "Weekly timetable" })).toContainText("English");
  await page.getByRole("button", { name: "More actions" }).first().click();
  await page.getByRole("menuitem", { name: "Copy to a new draft" }).click();
  await page.getByLabel("Name").fill("Trial timetable");
  await page.getByRole("button", { name: "Create draft" }).click();
  await toast(page, "Draft created");
  await page.getByRole("combobox", { name: "Section" }).selectOption({ label: "Class 1 A" });
  await page.getByRole("button", { name: /Change English/ }).first().click();
  await expect(page.getByRole("dialog")).toContainText("Subject");
  await page.getByRole("button", { name: "Cancel" }).click();
  await page.getByRole("button", { name: "More actions" }).first().click();
  await page.getByRole("menuitem", { name: "Delete this draft" }).click();
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await toast(page, "Draft deleted");

  const teacher = await as(browser, "teacher");
  await teacher.goto("/app/timetable");
  await expect(teacher.getByRole("table", { name: "Weekly timetable" })).toContainText("Class 10 A");
});

test("the library issues a book and takes it back", async ({ page, request }) => {
  const reader = (await (await api(request, "library")).json("/students?q=a&page_size=5")).items[3];
  await open(page, "library");
  await page.goto("/app/library?tab=copies");
  await page.getByRole("combobox", { name: "Status" }).selectOption("available");
  const code = (await page.getByRole("row").nth(1).getByText(/^L-\d+/).first().textContent())?.trim() as string;
  await page.goto("/app/library");
  await pick(page, "Reader", reader.full_name);
  await page.getByLabel("Book number").fill(code);
  await page.getByRole("button", { name: "Issue book" }).click();
  await toast(page, "Issued. Due back on");
  await page.getByLabel("Reader, title or number").fill(code);
  const loan = page.getByRole("row").filter({ hasText: code });
  await loan.getByRole("button", { name: "Return" }).click();
  await page.getByRole("button", { name: "Return book" }).click();
  await toast(page, "Book returned");
});

test("a visitor is signed in and out at the front office", async ({ page }) => {
  await open(page, "reception");
  await page.getByRole("button", { name: "Sign in a visitor" }).click();
  const name = `Test Visitor ${Date.now() % 100000}`;
  await page.getByLabel("Name").fill(name);
  await page.getByLabel("Phone").fill("+91 50000 99999");
  await page.getByRole("dialog").getByRole("button", { name: "Sign in" }).click();
  await toast(page, "Visitor signed in");
  await page.getByRole("listitem").filter({ hasText: name }).getByRole("button", { name: "Sign out" }).click();
  await toast(page, "Visitor signed out");
});
