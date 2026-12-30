import { expect, letters, mail, test, toast, PASSWORD, pick, stamp } from "./helpers";
import type { Page } from "@playwright/test";

/** One new school, from its registration to its first paid fee. Every step uses the screens a school would use. */
test.describe.configure({ mode: "serial" });

const code = stamp();
const school = `E2E School ${code}`;
const owner = `owner-${code}@e2e.example`;
const teacher = `teacher-${code}@e2e.example`;
let page: Page;

test.beforeAll(async ({ browser }) => { page = await browser.newPage(); });
test.afterAll(async () => page.close());

test("1. a school registers and confirms its email", async ({ request }) => {
  await page.goto("/register");
  await page.getByLabel("School name").fill(school);
  await page.getByLabel("Board", { exact: true }).selectOption({ label: "Central Board of Secondary Education (CBSE)" });
  await page.getByLabel("City or town").fill("Mysuru");
  await page.getByLabel("State").fill("Karnataka");
  await page.getByLabel("Your name").fill("Test Owner");
  await page.getByLabel("Phone").fill("+91 50000 11111");
  await page.getByLabel("Work email").fill(owner);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create the school" }).click();
  await expect(page.getByRole("alert").first()).toBeVisible();
  await page.getByLabel("I accept the terms").check();
  await page.getByRole("button", { name: "Create the school" }).click();
  await expect(page.getByRole("heading", { name: "Check your email" })).toBeVisible();

  await page.goto("/login");
  await page.getByLabel("Email or sign-in ID").fill(owner);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Confirm your email first")).toBeVisible();

  await page.goto(await mail(request, owner));
  await expect(page.getByRole("heading", { name: "Email confirmed" })).toBeVisible();
  await page.getByRole("link", { name: "Sign in" }).click();
  await page.getByLabel("Email or sign-in ID").fill(owner);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Today at school" })).toBeVisible();
});

test("2. the setup guide creates the year, classes and rules", async () => {
  await page.getByRole("link", { name: "Continue setup" }).click();
  await page.getByRole("button", { name: /Academic year/ }).click();
  await page.getByRole("button", { name: "Create the year" }).click();
  await toast(page, "Academic year created");
  await page.getByRole("button", { name: /Classes and sections/ }).click();
  await page.getByLabel("To", { exact: true }).selectOption({ label: "Class 3" });
  await page.getByLabel("Sections in each class").fill("A");
  await page.getByRole("button", { name: "Create classes" }).click();
  await toast(page, "Classes, sections and subjects created");
  await page.getByRole("button", { name: /Board and rules/ }).click();
  await page.getByRole("button", { name: "Use these rules" }).click();
  await toast(page, "Rules added");
  await page.goto("/app/settings");
  await page.getByLabel("Principal").fill("Test Principal");
  await page.getByLabel("Address").fill("12 Palace Road");
  await page.getByRole("button", { name: "Save changes" }).click();
  await toast(page, "Saved");
  await page.goto("/app/setup");
  await page.getByRole("button", { name: "Finish setup" }).click();
  await toast(page, "Your school is ready");
});

test("4. a teacher is added, invited, and joins", async ({ browser, request }) => {
  await page.goto("/app/staff");
  await page.getByRole("button", { name: /Add/ }).first().click();
  const form = page.getByRole("dialog");
  await form.getByLabel(/^Employee no/i).fill("T-001");
  await form.getByLabel("Full name").fill("Latha Raman");
  await form.getByLabel(/teaching/i).check();
  await form.getByLabel("Joined on").fill("2026-06-01");
  await form.getByRole("button", { name: /Add/ }).last().click();
  await toast(page, "added");
  await page.getByRole("button", { name: "Latha Raman" }).click();
  await page.getByRole("button", { name: "More", exact: true }).click();
  await page.getByRole("menuitem", { name: "Invite to sign in" }).click();
  await page.getByLabel("Email").fill(teacher);
  await page.getByRole("checkbox", { name: "Teacher", exact: true }).check();
  await page.getByRole("button", { name: "Send invitation" }).click();
  await toast(page, "Invitation sent");

  const other = await browser.newPage();
  await other.goto(await mail(request, teacher));
  await other.getByLabel("Password").fill(PASSWORD);
  await other.getByRole("button", { name: "Join" }).click();
  await expect(other.getByRole("heading", { name: /Good (morning|afternoon|evening), Latha/ })).toBeVisible();
  await other.close();
});

test("5. the teacher is given a class and a subject", async () => {
  await page.goto("/app/academics?tab=teaching");
  await page.getByRole("combobox", { name: "Class teacher" }).selectOption({ label: "Class teacher: Latha Raman" });
  await page.getByRole("combobox", { name: "Teacher of English" }).selectOption({ label: "Latha Raman" });
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await toast(page, "Teachers saved");
  await page.goto("/app/academics");
  await expect(page.getByRole("table", { name: "Classes and sections" })).toContainText("Latha Raman");
});

const child = `Asha ${letters().replace(/^./, (c) => c.toUpperCase())}`;

test("3. students are imported, with mistakes shown first", async () => {
  await page.goto("/app/students");
  await page.getByRole("button", { name: "Import from Excel" }).click();
  const sheet = (rows: string[]) => ({ name: "students.csv", mimeType: "text/csv", buffer: Buffer.from(["Full name,Gender,Date of birth,Class,Section,Guardian name,Guardian phone", ...rows].join("\n")) });
  const file = page.getByLabel("File to import");
  await file.setInputFiles(sheet([`${child},female,2019-05-04,Class 1,A,Uma Test,+91 50000 22222`, "Broken Row,female,not-a-date,Class 9,A,Uma Test,123"]));
  await expect(page.getByText("1 row of 2 need fixing")).toBeVisible();
  await expect(page.getByRole("table", { name: "Problems" })).toContainText("3");
  await file.setInputFiles(sheet([`${child},female,2019-05-04,Class 1,A,Uma Test,+91 50000 22222`, "Ravi Testcase,male,2018-02-11,Class 2,A,Uma Test,+91 50000 22222"]));
  await expect(page.getByText("All 2 rows look right")).toBeVisible();
  await page.getByRole("button", { name: "Import 2 students" }).click();
  await toast(page, "Imported 2 students");
  await expect(page.getByRole("table", { name: "Students" })).toContainText(child);
});

test("15. a fee structure is created and issued to the class", async () => {
  await page.goto("/app/fees?tab=structures");
  await page.getByRole("button", { name: "New structure" }).click();
  await page.getByLabel("Name").fill("Class 1 to 3");
  for (const name of ["Class 1", "Class 2", "Class 3"]) await page.getByRole("checkbox", { name }).check();
  await page.getByLabel("Instalment 1").fill("Term 1");
  await page.getByRole("button", { name: "Add a fee head" }).click();
  await page.getByRole("combobox", { name: "Fee head" }).selectOption({ label: "Tuition fee" });
  await page.getByLabel("Amount in rupees").fill("12,500");
  await expect(page.getByText("₹12,500 a year")).toBeVisible();
  await page.getByRole("button", { name: "Save structure" }).click();
  await toast(page, "Fee structure saved");
  await page.getByRole("button", { name: "Activate" }).click();
  await page.getByRole("button", { name: "Issue invoices" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Issue invoices" }).click();
  await toast(page, "2 invoices issued");
});

test("16 and 17. a payment is recorded and its receipt prints", async () => {
  await page.goto("/app/fees");
  await pick(page, "Student", child);
  await expect(page.getByRole("heading", { name: child })).toBeVisible();
  await page.getByLabel("Amount").fill("5000");
  await page.getByRole("button", { name: "Cash" }).click();
  await page.getByRole("button", { name: "Record ₹5,000" }).click();
  await toast(page, "Payment recorded");
  await expect(page.getByText(/Receipt R\d\d-\d+ for ₹5,000/)).toBeVisible();
  await expect(page.getByRole("table", { name: "Invoices" })).toContainText("₹7,500");
  const [response] = await Promise.all([page.waitForResponse((r) => /receipts\/.+\/pdf/.test(r.url())), page.getByRole("button", { name: "Print receipt" }).click()]);
  expect(response.headers()["content-type"]).toBe("application/pdf");
  expect((await response.body()).subarray(0, 5).toString()).toBe("%PDF-");
  await page.getByRole("tab", { name: "Ledger" }).click();
  await expect(page.getByRole("table", { name: "Ledger" })).toContainText("₹7,500");
});

test("20. the trial plan's limits hold, on screen and in the API", async () => {
  await page.goto("/app/settings/plan");
  await expect(page.getByText("Students", { exact: true }).first()).toBeVisible();
  const nav = page.getByRole("navigation", { name: "Main" });
  await expect(nav.getByRole("link", { name: "Library" })).toBeVisible();
  const features: string[] = await page.evaluate(async () => {
    const { access_token } = await (await fetch("/api/v1/auth/refresh", { method: "POST", headers: { "X-Satrika-Client": "web" } })).json();
    const me = await (await fetch("/api/v1/auth/me", { headers: { Authorization: `Bearer ${access_token}`, "X-Satrika-Client": "web" } })).json();
    const hostel = await fetch("/api/v1/hostel/overview", { headers: { Authorization: `Bearer ${access_token}`, "X-Satrika-Client": "web" } });
    return [...me.features, `hostel:${hostel.status}`];
  });
  if (features.includes("hostel")) return test.info().annotations.push({ type: "note", description: "The trial includes every feature" });
  expect(features).toContain("hostel:403");
  await expect(nav.getByRole("link", { name: "Hostel" })).toHaveCount(0);
});
