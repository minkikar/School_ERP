import { BASE } from "../roles.mjs";
import { api, as, expect, family, open, signIn, test } from "./helpers";

test("one school can't see another's records, on screen or through the API", async ({ page, request }) => {
  const nilgiri = await api(request, "admin");
  const coral = await api(request, "coral");
  const student = (await nilgiri.json("/students?page_size=1")).items[0];
  const invoice = await nilgiri.json(`/fees/students/${student.id}`);
  for (const path of [`/students/${student.id}`, `/fees/students/${student.id}`, `/employees/${(await nilgiri.json("/employees?page_size=1")).items[0].id}/profile`, `/exams/${(await nilgiri.json("/exams"))[0].id}`])
    expect((await coral.get(path)).status(), path).toBe(404);
  expect((await coral.json(`/students?q=${encodeURIComponent(student.full_name)}&status=all`)).items.map((s: { id: string }) => s.id)).not.toContain(student.id);
  expect(invoice.student.id).toBe(student.id);

  await open(page, "coral");
  await expect(page.getByText("Coral Coast Academy").first()).toBeVisible();
  await page.goto(`/app/students/${student.id}`);
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.getByText(student.full_name)).toHaveCount(0);
});

test("people see only the menus and pages their role allows", async ({ browser }) => {
  const teacher = await as(browser, "teacher");
  const menu = teacher.getByRole("navigation", { name: "Main" });
  await expect(menu.getByRole("link", { name: "Attendance", exact: true })).toBeVisible();
  for (const hidden of ["Payroll", "Fees", "Settings", "Counselling"]) await expect(menu.getByRole("link", { name: hidden, exact: true })).toHaveCount(0);
  await teacher.goto("/app/payroll");
  await expect(teacher.getByText(/permission|don't have access/i).first()).toBeVisible();

  const admin = await as(browser, "admin");
  await expect(admin.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Counselling" })).toHaveCount(0);
});

test("the API refuses what the screens hide", async ({ request }) => {
  const teacher = await api(request, "teacher"), parent = await api(request, "parent"), student = await api(request, "student"), admin = await api(request, "admin");
  const other = (await admin.json("/students?page_size=1")).items[0].id;
  const { older } = await family(request);
  for (const [who, path] of [[teacher, "/payroll"], [teacher, "/fees/summary"], [teacher, "/counselling"], [teacher, "/audit"], [admin, "/counselling"], [parent, "/students"], [student, "/students"], [parent, "/reports"], [admin, "/platform/schools"]] as const)
    expect((await who.get(path)).status(), path).toBe(403);
  expect((await parent.get(`/family/${older.id}/home`)).status()).toBe(200);
  if (other !== older.id) expect((await parent.get(`/family/${other}/home`)).status()).toBe(404);
  expect((await request.get("/api/v1/students")).status()).toBe(401);
});

test("a signed-out person is sent to sign in, then back to the page", async ({ page }) => {
  await page.goto("/app/students");
  await expect(page).toHaveURL(/\/login\?next=%2Fapp%2Fstudents/);
  await page.goto("/login?next=//example.com");
  await page.getByLabel("Email or sign-in ID").fill("admin@nilgiri.example");
  await page.getByLabel("Password").fill("not the password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await signIn(page, "library");
  expect(new URL(page.url()).host).toBe(new URL(BASE).host);
});

test("each role opens its own home", async ({ browser }) => {
  for (const [role, heading] of [["principal", "Principal's desk"], ["hr", "People"], ["exams", "Examination desk"], ["transport", "Transport"], ["hostel", "Hostel"], ["counsellor", "Counselling"], ["stores", "Stock and assets"], ["owner", "Satrika platform"]] as const) {
    const page = await as(browser, role);
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
    await page.context().close();
  }
});
