import * as readline from "node:readline";
import { withRunJournal } from "./runJournal";
import { runApproveDraft, type ApproveDraftParams } from "./approveDraft";
import { launchManagedBrowser, type BrowserLaunchConfig, type LoggerFn } from "./browserManager";
import { runDownloadPdf, type DownloadPdfParams } from "./downloader";
import { runUploadDraft, type UploadDraftParams } from "./uploadDraft";

interface RpcRequest {
  id: string;
  method: string;
  params: Record<string, unknown>;
}

let cancelled = false;

function emit(obj: Record<string, unknown>) {
  process.stdout.write(`${JSON.stringify(obj)}\n`);
}

const log: LoggerFn = (level, message) => {
  emit({ type: "log", level, message });
};

const progress = (current: number, total: number, stage: string) => {
  emit({ type: "progress", current, total, stage });
};

async function handleRequest(req: RpcRequest) {
  cancelled = false;
  try {
    let data: unknown;
    switch (req.method) {
      case "ping":
        data = { status: "ok", pid: process.pid };
        break;
      case "self_test": {
        const browser = req.params.browser as BrowserLaunchConfig;
        const { context, closeBrowser } = await launchManagedBrowser(browser, false, log);
        try {
          const page = context.pages()[0] || (await context.newPage());
          await page.goto("about:blank");
          data = { status: "BROWSER_SELF_TEST_OK", browser: browser.name, engine: browser.engine, mode: "ephemeral_blank" };
        } finally {
          await closeBrowser();
        }
        break;
      }
      case "upload_draft":
        data = await withRunJournal("upload_draft", log, (logger) => runUploadDraft(req.params as unknown as UploadDraftParams, logger, progress, () => cancelled));
        break;
      case "approve_draft":
        data = await withRunJournal("approve_draft", log, (logger) => runApproveDraft(req.params as unknown as ApproveDraftParams, logger, progress, () => cancelled));
        break;
      case "download_pdf":
        data = await runDownloadPdf(req.params as unknown as DownloadPdfParams, log, progress, () => cancelled);
        break;
      default:
        throw new Error(`Unknown RPC method: ${req.method}`);
    }
    emit({ type: "result", ok: true, data });
  } catch (err) {
    emit({
      type: "result",
      ok: false,
      error: err instanceof Error ? err.message : String(err),
    });
  }
}

const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
rl.on("line", (line) => {
  const trimmed = line.trim();
  if (!trimmed) return;
  try {
    const req = JSON.parse(trimmed) as RpcRequest;
    if (req.method === "cancel") {
      cancelled = true;
      return;
    }
    void handleRequest(req);
  } catch (err) {
    emit({
      type: "result",
      ok: false,
      error: `Invalid RPC payload: ${err instanceof Error ? err.message : String(err)}`,
    });
  }
});
