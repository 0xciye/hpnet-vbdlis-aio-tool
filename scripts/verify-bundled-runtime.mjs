import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { spawn } from "node:child_process";
import path from "node:path";
import os from "node:os";

const portable = process.argv[2];
assert.ok(portable, "Pass the Portable directory.");
const worker = path.join(portable, "resources/worker/hpnet-worker.cjs");
const runtime = path.join(portable, "resources/bin/node.exe");
const child = spawn(runtime, [worker], { windowsHide: true, env: { ...process.env, HPNET_NODE_MODULES: path.join(portable, "resources/worker/node_modules") } });
let stdout = "";
let stderr = "";
child.stdout.on("data", (bytes) => { stdout += bytes; });
child.stderr.on("data", (bytes) => { stderr += bytes; });
child.stdin.end(`${JSON.stringify({ id: "packaged-smoke", method: "ping", params: {} })}\n`);
const exitCode = await new Promise((resolve, reject) => { child.once("error", reject); child.once("close", resolve); });
assert.equal(exitCode, 0, stderr);
const result = stdout.trim().split(/\r?\n/).map((line) => JSON.parse(line)).find((item) => item.type === "result");
assert.equal(result.ok, true);
assert.equal(result.data.status, "ok");
const require = createRequire(worker);
const { chromium } = require("playwright-core");
const browser = await chromium.launch({ headless: true, executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || path.join(os.homedir(), "AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe") });
try {
  const page = await browser.newPage();
  await page.goto("about:blank");
  assert.equal(page.url(), "about:blank");
} finally { await browser.close(); }
console.log("PASS: bundled Node runs worker RPC; bundled Playwright starts a blank browser session.");
