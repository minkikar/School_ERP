/** Puts chosen screenshots side by side: node montage.mjs <dir> <out-name> <columns> <file> [file…] */
import { chromium } from "@playwright/test";
const [dir, out, columns, ...files] = process.argv.slice(2);
const browser = await chromium.launch({ channel: "msedge" });
const page = await browser.newPage({ viewport: { width: 1600, height: 400 } });
await page.goto(`file:///${dir}/`).catch(() => undefined);
await page.setContent(`<body style="margin:0;background:#888;display:grid;gap:10px;padding:10px;align-items:start;grid-template-columns:repeat(${columns},1fr)">${files.map((f) => `<img src="file:///${dir}/${f}" style="width:100%">`).join("")}</body>`);
await page.waitForLoadState("load");
await page.waitForTimeout(300);
await page.screenshot({ path: `${dir}/${out}`, type: "jpeg", quality: 78, fullPage: true });
await browser.close();
