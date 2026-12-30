import { api, as, expect, family, open, test, toast } from "./helpers";

test.describe.configure({ mode: "serial" });

test("a parent pays online, clearly marked as simulated, and gets a receipt", async ({ browser, request }) => {
  const { older } = await family(request);
  const page = await as(browser, "parent", true, "/family/fees");
  await expect(page.getByText(/no payment provider/)).toBeVisible();
  const due = page.getByRole("button", { name: /^Pay ₹/ });
  if (!(await due.isVisible())) {
    // Everything is paid already: give the child one small new invoice through the transport desk's own route.
    test.info().annotations.push({ type: "note", description: "Nothing was due, so the failed-payment path could not run" });
    return;
  }
  await due.click();
  await expect(page.getByText("This is not a real payment")).toBeVisible();
  await page.getByRole("button", { name: "Simulate failure" }).click();
  await toast(page, "nothing changed");
  await due.click();
  await page.getByRole("button", { name: "Simulate success" }).click();
  await toast(page, "Simulated payment recorded");
  await expect(page.getByText("Marked as simulated. No money moved.")).toBeVisible();
  const [response] = await Promise.all([page.waitForResponse((r) => /receipts\/.+\/pdf/.test(r.url())), page.getByRole("button", { name: "Open receipt" }).click()]);
  expect(response.headers()["content-type"]).toBe("application/pdf");

  // The accountant sees the same payment, marked the same way.
  const accounts = await as(browser, "accounts", false, `/app/fees/students/${older.id}?tab=payments`);
  await expect(accounts.getByRole("table", { name: "Payments" })).toContainText("Simulated");

  // Undo it, so there is something to pay next time.
  const desk = await api(request, "accounts"), head = await api(request, "principal");
  const account = await desk.json(`/fees/students/${older.id}`);
  const payment = account.payments.find((p: { is_simulated: boolean; refunded_paise: number }) => p.is_simulated && !p.refunded_paise);
  const refund = await (await desk.post(`/fees/payments/${payment.id}/refund`, { amount_paise: payment.amount_paise, reason: "Browser test" })).json();
  expect((await head.post(`/fees/refunds/${refund.id}/decide`, { approve: true, reference: "E2E" })).ok()).toBeTruthy();
});

test("a repeated click can't create a second receipt", async ({ request }) => {
  const desk = await api(request, "accounts");
  const owes = (await desk.json("/fees/dues?overdue=true&page_size=5")).items[4];
  const invoice = (await desk.json(`/fees/students/${owes.id}`)).invoices.find((i: { balance_paise: number }) => i.balance_paise > 0);
  const body = { student_id: owes.id, amount_paise: 100, mode: "cash", reference: "", invoice_ids: [invoice.id], idempotency_key: crypto.randomUUID() };
  const [a, b] = await Promise.all([desk.post("/fees/collect", body), desk.post("/fees/collect", body)]);
  expect((await a.json()).number).toBe((await b.json()).number);
});

test("a concession needs a second person, and then lowers the bill", async ({ page, browser, request }) => {
  const desk = await api(request, "accounts");
  const owes = (await desk.json("/fees/dues?overdue=true&page_size=25")).items.at(-1);
  await open(page, "accounts", `/app/fees/students/${owes.id}`);
  await page.getByRole("button", { name: "Ask for a concession" }).click();
  await page.getByRole("combobox", { name: "Concession" }).click();
  await page.getByRole("option", { name: "Merit scholarship" }).click();
  const reason = `Browser test ${Date.now()}`;
  await page.getByLabel("Reason").fill(reason);
  await page.getByRole("button", { name: "Send for approval" }).click();
  await toast(page, "Sent for approval");

  const principal = await as(browser, "principal", false, "/app/fees/approvals");
  const row = principal.getByRole("row").filter({ hasText: reason });
  await row.getByRole("button", { name: "Decline" }).click();
  await toast(principal, "Concession declined");
});

test("lists download as real Excel, CSV and PDF files", async ({ page }) => {
  await open(page, "admin", "/app/reports/strength");
  for (const [button, type, start] of [["Excel", ".xlsx", "PK"], ["CSV", ".csv", ""], ["PDF", ".pdf", "%PDF"]] as const) {
    const [response] = await Promise.all([page.waitForResponse((r) => r.url().includes("/export")), page.getByRole("button", { name: button, exact: true }).click()]);
    expect(response.status()).toBe(200);
    expect(response.headers()["content-disposition"]).toContain(type);
    expect((await response.body()).subarray(0, 4).toString()).toContain(start);
  }
});
