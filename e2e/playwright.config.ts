import { defineConfig } from "@playwright/test";
import { BASE } from "./roles.mjs";

/** Uses the Edge that is already installed, without a window. Set BROWSER_CHANNEL=chrome to use Chrome instead. */
export default defineConfig({
  testDir: "tests",
  outputDir: "results",
  timeout: 45_000,
  expect: { timeout: 10_000 },
  workers: 2,
  // Files run side by side. Tests inside one file run in order, because later steps build on earlier ones.
  fullyParallel: false,
  retries: 0,
  reporter: [["list"], ["json", { outputFile: "results/report.json" }]],
  use: { baseURL: BASE, channel: process.env.BROWSER_CHANNEL ?? "msedge", locale: "en-IN", timezoneId: "Asia/Kolkata", viewport: { width: 1366, height: 860 }, screenshot: "only-on-failure", trace: "off", reducedMotion: "reduce" } as never,
});
