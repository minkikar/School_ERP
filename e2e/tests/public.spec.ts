import { api, expect, test } from "./helpers";

test("the landing page demo and prices are live", async ({ page, request }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("The school year, kept in one book.");
  await page.getByRole("button", { name: "Tara Singh, present" }).click();
  await expect(page.getByText("Tara was marked absent today")).toBeVisible();
  const plans = await (await request.get("/api/v1/public/plans")).json();
  await page.goto("/pricing");
  for (const plan of plans) await expect(page.getByRole("table", { name: "Plans" })).toContainText(plan.name);
  await page.getByRole("button", { name: "Pay for a year" }).click();
  await expect(page.getByRole("table", { name: "Plans" })).toContainText(new Intl.NumberFormat("en-IN").format(plans[0].annual_paise / 100));
});

test("every public page opens", async ({ page }) => {
  for (const path of ["/features", "/erp", "/lms", "/about", "/contact", "/terms", "/privacy", "/register", "/forgot-password", "/verify"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 }), path).toBeVisible();
  }
  await page.goto("/nothing-here");
  await expect(page.getByRole("heading", { name: "This page isn't in the book" })).toBeVisible();
});

test("a certificate can be checked by anyone, and a made-up code can't", async ({ page, request }) => {
  const admin = await api(request, "admin");
  const student = (await admin.json("/students?page_size=1")).items[0];
  const issued = await (await admin.post("/certificates", { kind: "bonafide", student_id: student.id, details: { purpose: "Browser test" } })).json();
  const code = issued.verify_code ?? (await admin.json("/certificates")).find((c: { id: string }) => c.id === issued.id).verify_code;
  await page.goto(`/verify/${code}`);
  await expect(page.getByText("This certificate is genuine")).toBeVisible();
  await expect(page.getByText(student.full_name)).toBeVisible();
  await admin.post(`/certificates/${issued.id}/revoke`, { reason: "Browser test" });
  await page.reload();
  await expect(page.getByText("This certificate has been revoked")).toBeVisible();
  await page.goto("/verify/0123456789abcdef");
  await expect(page.getByText("We can't find this certificate")).toBeVisible();
});
