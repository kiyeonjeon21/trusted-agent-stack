import { chromium } from "playwright";
import { mkdir } from "node:fs/promises";

const outputDirectory = new URL("../../artifacts/screenshots/", import.meta.url);
await mkdir(outputDirectory, { recursive: true });

const browser = await chromium.launch({
  headless: true,
  executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
});
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });

await page.goto("http://127.0.0.1:5173/", { waitUntil: "networkidle" });
await page.screenshot({
  path: new URL("booth-idle.png", outputDirectory).pathname,
  fullPage: true,
});

await page.getByRole("button", { name: "AI에게 결제 요청 보내기" }).click();
await page.locator(".lane.trusted.verified").waitFor({ timeout: 30_000 });
await page.screenshot({
  path: new URL("booth-verified.png", outputDirectory).pathname,
  fullPage: true,
});

await browser.close();
