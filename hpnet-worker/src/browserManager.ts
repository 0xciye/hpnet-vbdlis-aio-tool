import * as fs from "node:fs";
import type { Browser, BrowserContext, Page } from "playwright-core";
import { isHpnetLoginUrl, isHpnetUrl } from "./hpnetShared";

export interface BrowserLaunchConfig {
  id: string;
  name: string;
  engine: "chromium" | "firefox";
  executablePath: string;
}

export type LoggerFn = (level: "info" | "warn" | "error", msg: string) => void;

const ALLOWED_AUTOMATION_HOSTS = [
  "qlvb.hpnet.vn",
  "qlvb2.hpnet.vn",
  "hpnet.haiphong.gov.vn",
  "id.vneid.gov.vn",
  "vneid.gov.vn",
  "sso.haiphong.gov.vn",
  "dangnhap.haiphong.gov.vn",
];

export function isAllowedAutomationUrl(rawUrl: string): boolean {
  if (!rawUrl || rawUrl === "about:blank") {
    return true;
  }
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol !== "https:") {
      return false;
    }
    const host = parsed.hostname.toLowerCase();
    return ALLOWED_AUTOMATION_HOSTS.some((h) => host === h || host.endsWith(`.${h}`));
  } catch {
    return false;
  }
}

function loadPlaywright() {
  const modulesRoot = process.env.HPNET_NODE_MODULES;
  const candidates = [
    modulesRoot ? `${modulesRoot}/playwright-core` : "",
    modulesRoot ? `${modulesRoot}/playwright` : "",
    "playwright-core",
    "playwright",
  ].filter(Boolean);

  for (const mod of candidates) {
    try {
      // eslint-disable-next-line @typescript-eslint/no-require-imports
      return require(mod) as typeof import("playwright-core");
    } catch {
      // try next
    }
  }
  throw new Error("Không tìm thấy module playwright-core trong worker.");
}

export async function launchManagedBrowser(
  browser: BrowserLaunchConfig,
  acceptDownloads: boolean,
  log: LoggerFn,
): Promise<{ context: BrowserContext; closeBrowser: () => Promise<void> }> {
  if (!browser.executablePath || !fs.existsSync(browser.executablePath)) {
    throw new Error(`Không tìm thấy file chạy trình duyệt ${browser.name}: ${browser.executablePath}`);
  }

  const pw = loadPlaywright();
  log("info", `Đang mở ${browser.name} (${browser.engine}) ở chế độ phiên trắng (không lưu VNeID)...`);

  let browserInstance: Browser;
  let context: BrowserContext;

  if (browser.engine === "firefox") {
    browserInstance = await pw.firefox.launch({
      executablePath: browser.executablePath,
      headless: false,
    });
    context = await browserInstance.newContext({
      acceptDownloads,
      viewport: { width: 1360, height: 840 },
    });
  } else {
    browserInstance = await pw.chromium.launch({
      executablePath: browser.executablePath,
      headless: false,
      args: ["--start-maximized", "--disable-background-mode"],
    });
    context = await browserInstance.newContext({
      acceptDownloads,
      viewport: null,
    });
  }

  log("info", `${browser.name} đã sẵn sàng (phiên trắng).`);

  const closeBrowser = async () => {
    await context.close().catch(() => {});
    await browserInstance.close().catch(() => {});
  };

  return { context, closeBrowser };
}

export async function ensureHpnetLoggedIn(
  initialPage: Page,
  context: BrowserContext,
  targetUrl: string,
  readySelector: string,
  urlPattern: RegExp,
  browserName: string,
  log: LoggerFn,
  isCancelled: () => boolean,
): Promise<Page> {
  let page = initialPage;
  await page.goto(targetUrl, { waitUntil: "domcontentloaded", timeout: 60000 });
  await page.bringToFront();
  const deadline = Date.now() + 20 * 60 * 1000;
  let announced = false;

  while (true) {
    if (isCancelled()) throw new Error("Người dùng đã hủy khi chờ đăng nhập VNeID.");
    const pages = context.pages();
    const ready = pages.find(
      (item) => isHpnetUrl(item.url()) && !isHpnetLoginUrl(item.url()) && urlPattern.test(item.url()),
    );
    if (ready && (await ready.locator(readySelector).count().catch(() => 0)) > 0) {
      return ready;
    }

    if (!announced) {
      log(
        "info",
        `Hãy chọn Đăng nhập bằng VNeID trong ${browserName} và hoàn tất xác thực. Công cụ sẽ tự tiếp tục khi quay lại HPNet.`,
      );
      announced = true;
    }
    if (Date.now() > deadline) {
      throw new Error("Hết thời gian chờ đăng nhập VNeID/HPNet (20 phút).");
    }

    const returned = pages.find((item) => isHpnetUrl(item.url()) && !isHpnetLoginUrl(item.url()));
    if (returned) {
      page = returned;
      if (!urlPattern.test(page.url())) {
        await page.goto(targetUrl, { waitUntil: "domcontentloaded", timeout: 60000 }).catch(() => {});
      }
    } else {
      const authPage = pages.find((item) => !isHpnetUrl(item.url()) && !/^about:blank$/i.test(item.url()));
      if (authPage) {
        if (!isAllowedAutomationUrl(authPage.url())) {
          log("warn", `Cảnh báo: tab đang điều hướng tới domain ngoài danh sách cho phép (${authPage.url()}).`);
        }
        page = authPage;
      }
    }
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
}
