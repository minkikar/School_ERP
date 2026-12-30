import { api, as, expect, family, open, stamp, test, toast } from "./helpers";

/** One small test for Class 10, from date sheet to the parent's phone. */
test.describe.configure({ mode: "serial" });

const name = `Unit test ${stamp()}`;
let exam = "";
type Sheet = { id: string; section: string; subject: string; status: string; exam_id: string };

test("an examination is planned and announced", async ({ page, request }) => {
  await open(page, "exams", "/app/exams?new=1");
  await page.getByLabel("Name").fill(name);
  await page.getByLabel("Type").selectOption("unit_test");
  await page.getByLabel("Weight in the year, %").fill("0");
  await page.getByRole("button", { name: "Create examination" }).click();
  await toast(page, "Examination created");
  exam = page.url().split("/").at(-1) as string;
  await page.getByRole("button", { name: "Add classes" }).first().click();
  await page.getByRole("checkbox", { name: "Class 10" }).check();
  await page.getByLabel("One written test out of").fill("20");
  await page.getByRole("button", { name: "Add papers" }).click();
  await toast(page, "Papers added");

  // A schedule can't be announced until every paper has a date.
  await page.getByRole("button", { name: "Announce the schedule" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Announce the schedule" }).click();
  await toast(page, "Give every paper a date");
  const desk = await api(request, "exams");
  const { papers } = await desk.json(`/exams/${exam}`);
  const auth = await (await request.post("/api/v1/auth/login", { headers: { "X-Satrika-Client": "web" }, data: { identifier: "exams@nilgiri.example", password: (await import("../roles.mjs")).PASSWORD } })).json();
  for (const [i, paper] of papers.entries()) {
    const day = new Date(Date.now() + (200 + i) * 86_400_000).toISOString().slice(0, 10);
    const saved = await request.patch(`/api/v1/exam-papers/${paper.id}`, { headers: { Authorization: `Bearer ${auth.access_token}`, "X-Satrika-Client": "web" }, data: { date: day, starts_at: "09:00", minutes: 40 } });
    expect(saved.ok()).toBeTruthy();
  }
  await page.reload();
  await page.getByRole("button", { name: "Announce the schedule" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Announce the schedule" }).click();
  await toast(page, "Scheduled");
  await page.getByRole("button", { name: "Open marks entry" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Open marks entry" }).click();
  await toast(page, "Marks entry");
});

test("a teacher enters marks with the keyboard and submits them", async ({ page, request }) => {
  const mine = ((await (await api(request, "teacher")).json(`/mark-sheets?exam_id=${exam}`)) as Sheet[]).find((s) => s.section === "Class 10 A" && s.subject === "Science")!;
  await open(page, "teacher", `/app/exams/marks/${mine.id}`);
  const cells = page.getByRole("textbox", { name: /^Written test for/ });
  await cells.first().click();
  await page.keyboard.type("25");
  await expect(page.getByText("Some marks are above the maximum")).toBeVisible();
  await expect(page.getByRole("button", { name: "Save", exact: true })).toBeDisabled();
  await cells.first().fill("18");
  const total = await cells.count();
  for (let i = 1; i < total; i++) { await page.keyboard.press("Enter"); await page.keyboard.type(String(8 + (i % 12))); }
  await page.getByRole("combobox", { name: /^Status of/ }).last().selectOption("absent");
  await page.getByRole("button", { name: "Submit for verification" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Submit", exact: true }).click();
  await toast(page, "Marks submitted");
});

test("13 and 14. marks are verified by someone else, results worked out, approved and published", async ({ page, browser, request }) => {
  const desk = await api(request, "exams"), admin = await api(request, "admin"), teacher = await api(request, "teacher");
  const sheets = (await desk.json(`/mark-sheets?exam_id=${exam}`)) as Sheet[];
  const science = sheets.find((s) => s.status === "submitted")!;
  expect((await teacher.post(`/mark-sheets/${science.id}/review`, { approve: true, remarks: "" })).status()).toBe(403);
  await open(page, "exams", `/app/exams/marks/${science.id}`);
  await page.getByRole("button", { name: "Verify marks" }).click();
  await toast(page, "Marks verified");

  // The other sheets go through the API, entered by one person and verified by another.
  const token = async (who: string) => ({ Authorization: `Bearer ${(await (await request.post("/api/v1/auth/login", { headers: { "X-Satrika-Client": "web" }, data: { identifier: `${who}@nilgiri.example`, password: (await import("../roles.mjs")).PASSWORD } })).json()).access_token}`, "X-Satrika-Client": "web" });
  const writer = await token("admin");
  for (const sheet of sheets.filter((s) => s.id !== science.id)) {
    const { students } = await admin.json(`/mark-sheets/${sheet.id}`);
    const saved = await request.put(`/api/v1/mark-sheets/${sheet.id}`, { headers: writer, data: { submit: true, rows: students.map((s: { id: string }, i: number) => ({ student_id: s.id, state: "scored", marks: { TH: String(10 + (i % 10)) } })) } });
    expect(saved.ok(), await saved.text()).toBeTruthy();
    expect((await desk.post(`/mark-sheets/${sheet.id}/review`, { approve: true, remarks: "" })).ok()).toBeTruthy();
  }
  await page.goto(`/app/exams/${exam}`);
  await page.getByRole("button", { name: "Close marks entry" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Close marks entry" }).click();
  await toast(page, "In review");
  await expect(page.getByRole("button", { name: "Approve results" })).toHaveCount(0);

  const principal = await as(browser, "principal", false, `/app/exams/${exam}?tab=results`);
  await expect(principal.getByText("Average by subject").first()).toBeVisible();
  for (const [button, result] of [["Approve results", "Approved"], ["Publish results", "Published"]]) {
    await principal.getByRole("button", { name: button }).click();
    await principal.getByRole("dialog").getByRole("button", { name: button }).click();
    await toast(principal, result);
  }
});

test("the parent sees the result, and it adds up", async ({ browser, request }) => {
  const { older } = await family(request);
  const results = await (await api(request, "parent")).json(`/family/${older.id}/results`);
  const mine = results.exams.find((e: { exam: string }) => e.exam === name);
  const sum = mine.subjects.reduce((all: number, s: { total: number }) => all + s.total, 0);
  expect(mine.total).toBeCloseTo(sum, 2);
  expect(mine.percent).toBeCloseTo((sum / mine.max_marks) * 100, 1);
  const parent = await as(browser, "parent", true, "/family/results");
  await expect(parent.getByText(name)).toBeVisible();
  await expect(parent.getByText("Science").first()).toBeVisible();
});

test("a report card opens as a PDF", async ({ page }) => {
  await open(page, "exams", "/app/report-cards");
  await page.getByRole("combobox", { name: "Section" }).selectOption({ label: "Class 10 A" });
  await page.getByRole("button", { name: /^Actions for/ }).first().click();
  const [response] = await Promise.all([page.waitForResponse((r) => /report-cards\/.+\/pdf/.test(r.url())), page.getByRole("menuitem", { name: "Open PDF" }).click()]);
  expect(response.headers()["content-type"]).toBe("application/pdf");
});
