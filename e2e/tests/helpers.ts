import { type APIRequestContext, type Browser, type Page, expect, test as base } from "@playwright/test";
import { BASE, PASSWORD, ROLES } from "../roles.mjs";

export { expect, PASSWORD };
export type Role = keyof typeof ROLES;

/** Fails a test when the page throws or the server returns an unexpected error, even if the screen looks right. */
export const test = base.extend<{ watch: void }>({
  watch: [async ({ page }, use) => {
    const problems = watchPage(page);
    await use();
    expect(problems, "page errors or server failures").toEqual([]);
  }, { auto: true }],
});

export function watchPage(page: Page): string[] {
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(`page: ${error.message}`));
  page.on("response", (response) => response.status() >= 500 && problems.push(`${response.status()} ${response.url()}`));
  return problems;
}

export async function signIn(page: Page, role: Role) {
  await page.goto("/login");
  await page.getByLabel("Email or sign-in ID").fill(ROLES[role]);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL((url) => !url.pathname.startsWith("/login"));
}

/** Signs in without the form, to keep other tests quick. The form has its own test. */
export async function open(page: Page, role: Role, path = "/home") {
  const answer = await page.context().request.post(`${BASE}/api/v1/auth/login`, { headers: { "X-Satrika-Client": "web" }, data: { identifier: ROLES[role], password: PASSWORD } });
  expect(answer.ok(), `sign-in as ${role}`).toBeTruthy();
  await page.goto(path);
}

/** A second person in their own browser window. */
export async function as(browser: Browser, role: Role, phone = false, path = "/home"): Promise<Page> {
  const context = await browser.newContext({ baseURL: BASE, viewport: phone ? { width: 390, height: 844 } : { width: 1366, height: 860 }, isMobile: phone, hasTouch: phone, reducedMotion: "reduce" });
  const page = await context.newPage();
  await open(page, role, path);
  return page;
}

export async function api(request: APIRequestContext, role: Role) {
  const headers = { "X-Satrika-Client": "web" };
  const { access_token } = await (await request.post("/api/v1/auth/login", { headers, data: { identifier: ROLES[role], password: PASSWORD } })).json();
  const auth = { ...headers, Authorization: `Bearer ${access_token}` };
  return {
    get: async (path: string) => request.get(`/api/v1${path}`, { headers: auth }),
    json: async (path: string) => (await request.get(`/api/v1${path}`, { headers: auth })).json(),
    post: async (path: string, data: unknown = {}) => request.post(`/api/v1${path}`, { headers: auth, data }),
  };
}

export const toast = (page: Page, text: string | RegExp) => expect(page.getByRole("status").filter({ hasText: text }).or(page.getByRole("alert").filter({ hasText: text })).first()).toBeVisible();

/** Picks a record in a search-as-you-type field. */
export async function pick(page: Page, label: string | RegExp, text: string) {
  const field = page.getByRole("combobox", { name: label, exact: typeof label === "string" });
  await field.click();
  await field.fill(text);
  await page.getByRole("option").filter({ hasText: text }).first().click();
}

/** Unique within a run, so a test can be repeated on the same database. */
export const stamp = () => Date.now().toString(36).slice(-5);
/** Letters only, for names. */
export const letters = () => [...stamp()].map((c) => String.fromCharCode(97 + (c.charCodeAt(0) % 26))).join("");

/** The demo family, looked up because the generated names can change when the seed does. */
export async function family(request: APIRequestContext) {
  const parent = await api(request, "parent");
  const [older, younger] = await parent.json("/family/children");
  return { older, younger, first: older.name.split(" ")[0] as string };
}

/** The newest message to an address in the local test inbox, with the first link in it. */
export async function mail(request: APIRequestContext, to: string): Promise<string> {
  const inbox = "http://localhost:4302/api/v1";
  let link = "";
  await expect(async () => {
    const { messages } = await (await request.get(`${inbox}/search`, { params: { query: `to:${to}`, limit: 1 } })).json();
    expect(messages?.length, `no email to ${to} yet`).toBeGreaterThan(0);
    const { Text } = await (await request.get(`${inbox}/message/${messages[0].ID}`)).json();
    link = /https?:\/\/\S+/.exec(Text)?.[0] ?? "";
    expect(link).not.toBe("");
  }).toPass({ timeout: 20_000 });
  return new URL(link).pathname + new URL(link).search;
}
