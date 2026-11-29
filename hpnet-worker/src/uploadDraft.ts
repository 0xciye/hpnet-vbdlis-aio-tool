import * as fsp from "node:fs/promises";
import * as os from "node:os";
import * as path from "node:path";
import type { BrowserContext, Dialog, Page } from "playwright-core";
import { BrowserLaunchConfig, ensureHpnetLoggedIn, launchManagedBrowser, LoggerFn } from "./browserManager";
import {
  atomicWriteJson,
  HPNET_DRAFT_MAIN_URL,
  normalizePersonName,
  normalizeText,
  queryDraftRecords,
  selectPersonExact,
  sha256File,
} from "./hpnetShared";

export interface UploadBatch {
  folder: string;
  abstract: string;
}

export interface UploadDraftParams {
  browser: BrowserLaunchConfig;
  batches: UploadBatch[];
  reviewerLevel1: string;
  forceUpload?: boolean;
  skipExistingParcels?: boolean;
  reuploadModified?: boolean;
  dryRun?: boolean;
}

export interface ParcelKey {
  commune: string;
  sheet: string;
  parcel: string;
  suffix: string;
}

const PARCEL_BODY =
  "(?:CHUACOGIAY|CHUACAPGIAY)_(\\d+)_(\\d+(?:\\.\\d+)*)_(\\d+(?:\\.\\d+)*)-(\\p{L}[\\p{L}\\p{N}]*)";
const PARCEL_NAME_RE = new RegExp(`(?:^|[^\\p{L}\\p{N}])${PARCEL_BODY}(?=$|[^\\p{L}\\p{N}])`, "gu");
const PARCEL_FILE_RE = new RegExp(`^${PARCEL_BODY}(?:\\.[\\p{L}\\p{N}]+)*$`, "u");

export function documentKey(fileName: string): string {
  let name = path.basename(String(fileName ?? "")).normalize("NFC");
  name = name.replace(/\.(?:docx?|pdf)$/i, "");
  name = name.replace(/(?:\.(?:ld|l)?signed)+$/i, "");
  return normalizeText(name);
}

export function parcelFromFileName(fileName: string): ParcelKey | null {
  const m = normalizeText(path.basename(fileName)).match(PARCEL_FILE_RE);
  if (!m) return null;
  const trimZeros = (v: string) =>
    v
      .split(".")
      .map((p) => p.replace(/^0+(?=\d)/, ""))
      .join(".");
  return { commune: m[1], sheet: trimZeros(m[2]), parcel: trimZeros(m[3]), suffix: m[4] };
}

function parcelKeyStr(p: ParcelKey): string {
  return `${p.commune}|${p.sheet}|${p.parcel}|${p.suffix}`;
}

export function parseHpnetDateMs(value: unknown): number {
  const raw = String(value ?? "").trim();
  if (!raw) return 0;
  const dotNet = raw.match(/\/Date\((-?\d+)/);
  if (dotNet) return Number(dotNet[1]) || 0;
  const dmy = raw.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?/);
  if (dmy) {
    return Date.UTC(
      Number(dmy[3]),
      Number(dmy[2]) - 1,
      Number(dmy[1]),
      Number(dmy[4] || 0),
      Number(dmy[5] || 0),
      Number(dmy[6] || 0),
    );
  }
  const ts = Date.parse(raw);
  return Number.isFinite(ts) ? ts : 0;
}

function addRecordParcels(
  index: Map<string, number>,
  records: Array<Record<string, unknown>>,
): Map<string, number> {
  for (const rec of records) {
    const text = normalizeText(JSON.stringify(rec ?? {}));
    const recTs = parseHpnetDateMs(rec.CreateDate ?? rec.NgayTao ?? rec.ModifiedDate);
    for (const m of text.matchAll(PARCEL_NAME_RE)) {
      const trimZeros = (v: string) =>
        v
          .split(".")
          .map((part) => part.replace(/^0+(?=\d)/, ""))
          .join(".");
      const k = `${m[1]}|${trimZeros(m[2])}|${trimZeros(m[3])}|${m[4]}`;
      const prev = index.get(k) ?? 0;
      if (recTs >= prev) index.set(k, recTs);
    }
  }
  return index;
}

async function listWordFiles(folder: string) {
  const entries = await fsp.readdir(folder, { withFileTypes: true });
  const collator = new Intl.Collator("vi", { numeric: true, sensitivity: "base" });
  const files = [];
  for (const entry of entries) {
    if (!entry.isFile() || entry.name.startsWith("~$") || !/\.docx?$/i.test(entry.name)) continue;
    const fullPath = path.join(folder, entry.name);
    const stat = await fsp.stat(fullPath);
    files.push({
      name: entry.name,
      fullPath,
      size: stat.size,
      mtimeMs: stat.mtimeMs,
      key: documentKey(entry.name),
      parcel: parcelFromFileName(entry.name),
    });
  }
  files.sort((a, b) => collator.compare(a.name, b.name));
  return files;
}

async function submitOneDraft(
  page: Page,
  context: BrowserContext,
  file: { name: string; fullPath: string; key: string },
  abstract: string,
  reviewerLevel1: string,
  log: LoggerFn,
): Promise<{ success: boolean; matchedReviewer: string; message: string }> {
  let lastDialog = "";
  let modalClosed = false;
  const dialogHandler = async (dialog: Dialog) => {
    lastDialog = dialog.message();
    try {
      await dialog.accept();
    } catch {}
  };
  page.on("dialog", dialogHandler);

  try {
    await page.goto(HPNET_DRAFT_MAIN_URL, { waitUntil: "domcontentloaded", timeout: 60000 });
    const createBtn = page.locator("a.btn.btn-danger", { hasText: "Dự thảo VB" }).first();
    await createBtn.waitFor({ state: "visible", timeout: 30000 });
    await createBtn.click();

    const frame = page.frameLocator("iframe#frm");
    const modal = page.locator("#myModal");
    await modal.waitFor({ state: "visible", timeout: 30000 });
    await frame.locator("#txtTrichYeu").waitFor({ state: "visible", timeout: 30000 });
    await frame.locator("#txtTrichYeu").fill(abstract);
    const matchedReviewer = await selectPersonExact(frame.locator("#drpLanhDao"), reviewerLevel1, log);

    await frame.locator("#txtFileTrinh").setInputFiles(file.fullPath);
    await frame.locator("#btnUpdate").click({ timeout: 180000 });
    await modal.waitFor({ state: "hidden", timeout: 45000 }).then(
      () => {
        modalClosed = true;
      },
      () => {},
    );

    const errDialog = /lỗi|vui lòng|không thể|thất bại|quá dài|không được/i.test(normalizeText(lastDialog));
    if (modalClosed && !errDialog) {
      return { success: true, matchedReviewer, message: lastDialog || "HPNet đã lưu dự thảo." };
    }

    const latest = await queryDraftRecords(context, { key: file.key, allPages: false, pageSize: 50 });
    if (latest.length > 0 && !errDialog) {
      return { success: true, matchedReviewer, message: lastDialog || "HPNet đã ghi nhận văn bản." };
    }
    return {
      success: false,
      matchedReviewer,
      message: lastDialog || "Không thấy văn bản trong danh sách sau khi bấm Cập nhật.",
    };
  } finally {
    page.off("dialog", dialogHandler);
  }
}

export async function runUploadDraft(
  params: UploadDraftParams,
  log: LoggerFn,
  progress: (current: number, total: number, stage: string) => void,
  isCancelled: () => boolean,
) {
  if (!params.batches?.length) throw new Error("Chưa cấu hình thư mục upload.");
  if (!normalizePersonName(params.reviewerLevel1)) throw new Error("Vui lòng nhập Người duyệt cấp 1 / lãnh đạo.");

  const files = (
    await Promise.all(
      params.batches.map(async (b) => {
        const folder = path.resolve(b.folder);
        const abs = b.abstract.trim();
        if (!abs) throw new Error(`Trích yếu đang trống ở thư mục: ${folder}`);
        return (await listWordFiles(folder)).map((f) => ({ ...f, abstract: abs }));
      }),
    )
  ).flat();

  if (!files.length) throw new Error("Thư mục không có file .doc hoặc .docx.");

  const ledgerDir = process.env.HPNET_LEDGER_DIR || os.tmpdir();
  const ledgerPath = path.join(ledgerDir, "hpnet_upload_ledger.json");
  let ledger: Record<string, unknown> = {};
  try {
    ledger = JSON.parse(await fsp.readFile(ledgerPath, "utf8")) as Record<string, unknown>;
  } catch {
    ledger = {};
  }

  const fileHashes = new Map<string, string>();
  for (const f of files) {
    fileHashes.set(f.fullPath, await sha256File(f.fullPath));
  }

  const { context, closeBrowser } = await launchManagedBrowser(params.browser, false, log);
  let uploaded = 0;
  let skipped = 0;

  try {
    const page0 = context.pages()[0] || (await context.newPage());
    const page = await ensureHpnetLoggedIn(
      page0,
      context,
      HPNET_DRAFT_MAIN_URL,
      "#SoVanbanDiTableContainer",
      /[?&]action=901(?:&|$)/i,
      params.browser.name,
      log,
      isCancelled,
    );

    log("info", "Đăng nhập thành công. Đang quét danh sách VB dự thảo để chống upload trùng...");
    const records = await queryDraftRecords(context, {
      key: "",
      allPages: true,
      pageSize: 100,
      onPage: (done, total) => log("info", `Đã kiểm tra ${done}/${total} văn bản trên HPNet...`),
    });
    const hpnetParcels = addRecordParcels(new Map<string, number>(), records);
    const force = Boolean(params.forceUpload);
    const skipExisting = Boolean(params.skipExistingParcels) && !force;
    const reuploadModified = Boolean(params.reuploadModified) && !force;

    for (let i = 0; i < files.length; i += 1) {
      if (isCancelled()) throw new Error("Đã hủy tác vụ Upload Dự Thảo.");
      const f = files[i];
      progress(i + 1, files.length, `Đang xử lý ${f.name}`);
      const hash = fileHashes.get(f.fullPath) ?? "";
      const lKey = `${f.key}|${hash}|${normalizeText(f.abstract)}|${normalizePersonName(params.reviewerLevel1)}`;

      const existingTs = f.parcel ? hpnetParcels.get(parcelKeyStr(f.parcel)) : undefined;
      const isModifiedNewer = existingTs !== undefined && f.mtimeMs > existingTs + 60_000;

      if (!force && ledger[lKey]) {
        log("info", `[BỎ QUA - ĐÃ UP TRƯỚC ĐÓ] ${f.name}`);
        skipped += 1;
        continue;
      }
      if (skipExisting && existingTs !== undefined && !(reuploadModified && isModifiedNewer)) {
        log("info", `[BỎ QUA - ĐÃ CÓ THỬA TRÊN HPNET] ${f.name}`);
        skipped += 1;
        continue;
      }
      if (params.dryRun) {
        log("info", `[KIỂM TRA - SẼ UP] ${f.name}`);
        continue;
      }

      const res = await submitOneDraft(page, context, f, f.abstract, params.reviewerLevel1, log);
      if (!res.success) {
        throw new Error(`Dừng tại ${f.name}: ${res.message}`);
      }
      ledger[lKey] = { fileName: f.name, sha256: hash, uploadedAt: new Date().toISOString() };
      await atomicWriteJson(ledgerPath, ledger);
      if (f.parcel) hpnetParcels.set(parcelKeyStr(f.parcel), Math.max(f.mtimeMs, Date.now()));
      uploaded += 1;
      log("info", `[ĐÃ UP] ${f.name} -> ${res.matchedReviewer}`);
    }

    return { total: files.length, uploaded, skipped, dryRun: Boolean(params.dryRun) };
  } finally {
    await closeBrowser();
  }
}
