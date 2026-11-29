import * as fs from "node:fs";
import * as fsp from "node:fs/promises";
import * as path from "node:path";
import { BrowserLaunchConfig, ensureHpnetLoggedIn, launchManagedBrowser, LoggerFn } from "./browserManager";
import {
  csvCell,
  HPNET_OUTGOING_DETAIL_URL,
  HPNET_OUTGOING_LIST_URL,
  HPNET_OUTGOING_MAIN_URL,
  isHpnetUrl,
  normalizeText,
  unwrapPayload,
} from "./hpnetShared";

const MAX_PDF_DOWNLOAD_BYTES = 104_857_600; // 100 MB

export interface DownloadPdfParams {
  browser: BrowserLaunchConfig;
  outputDir: string;
  communeCode?: string;
  titleFilter?: string;
  allowedTitles?: string[];
  scope?: "filtered" | "all_visible";
  readFilter?: "all" | "unread" | "read";
  fileNameMode?: "legacy" | "suffix";
  allowMissingCommuneCode?: boolean;
  fileSuffixes?: string[];
  numbers?: number[];
  documentSymbols?: string[];
  dateMode?: "none" | "exact" | "range";
  exactDate?: string;
  startDate?: string;
  endDate?: string;
  folderMode?: "single" | "by_title" | "custom";
  customTitleFolders?: Record<string, string>;
  splitFolderEnabled?: boolean;
  splitFolderLimit?: number;
  overwrite?: boolean;
}
const WINDOWS_RESERVED_NAMES = new Set([
  "CON", "PRN", "AUX", "NUL",
  "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
  "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
]);

export function sanitizeDownloadedPdfName(rawName: string): string | null {
  let clean = path.basename(String(rawName ?? "")).replace(/[\\/:*?"<>|\x00-\x1f]/g, "_").replace(/^[.\s]+|[.\s]+$/g, "");
  if (!clean || clean === "." || clean === "..") return null;
  const stem = clean.split(".")[0].toUpperCase();
  if (WINDOWS_RESERVED_NAMES.has(stem)) clean = `_${clean}`;
  if (!clean.toLowerCase().endsWith(".pdf")) clean = `${clean}.pdf`;
  return clean.slice(0, 200);
}

export function parseDetailHtmlFileLinks(html: string): Array<{ url: string; fileName: string }> {
  const links: Array<{ url: string; fileName: string }> = [];
  const re = /href\s*=\s*(['"])([^'"]*\.pdf[^'"]*)\1[^>]*>([^<]*)</gi;
  let match: RegExpExecArray | null;
  while ((match = re.exec(html)) !== null) {
    const rawUrl = match[2].trim();
    const label = match[3].trim();
    const absUrl = rawUrl.startsWith("http://") || rawUrl.startsWith("https://")
      ? rawUrl
      : `https://qlvb.hpnet.vn${rawUrl.startsWith("/") ? "" : "/"}${rawUrl}`;
    if (!isHpnetUrl(absUrl)) {
      continue;
    }
    const fname = label.toLowerCase().endsWith(".pdf") ? label : path.basename(new URL(absUrl).pathname);
    links.push({ url: absUrl, fileName: fname });
  }
  return links;
}

export function parseFilterDateOrdinal(raw: unknown): number | null {
  if (!raw) return null;
  const s = String(raw).trim();
  const dotNet = s.match(/^\/Date\((-?\d+)/);
  if (dotNet) {
    const d = new Date(Number(dotNet[1]));
    if (!Number.isNaN(d.getTime())) {
      return d.getFullYear() * 10000 + (d.getMonth() + 1) * 100 + d.getDate();
    }
  }
  const dmy = s.match(/^(\d{1,2})[\/-](\d{1,2})[\/-](\d{4})/);
  if (dmy) return Number(dmy[3]) * 10000 + Number(dmy[2]) * 100 + Number(dmy[1]);
  const ymd = s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})/);
  if (ymd) return Number(ymd[1]) * 10000 + Number(ymd[2]) * 100 + Number(ymd[3]);
  return null;
}

export function matchPdfFileName(fileName: string, params: DownloadPdfParams): boolean {
  const mode = params.fileNameMode ?? "legacy";
  const lower = fileName.normalize("NFC").toLowerCase();
  if (!lower.endsWith(".pdf")) return false;
  if (mode === "suffix") {
    const suffixes = (params.fileSuffixes?.length ? params.fileSuffixes : [".signed"]).map((s) => {
      const clean = s.trim().toLowerCase().replace(/\.pdf$/i, "");
      return `${clean.startsWith(".") ? clean : `.${clean}`}.pdf`;
    });
    return suffixes.some((suf) => lower.endsWith(suf) && lower.length > suf.length);
  }
  const code = String(params.communeCode ?? "").trim();
  if (!code) return true;
  if (/^(?:CHUACOGIAY|CHUACAPGIAY)_/i.test(fileName)) {
    const parts = fileName.split("_");
    if (parts.length >= 4 && /^\d{5}$/.test(parts[1])) {
      return parts[1] === code;
    }
    return params.allowMissingCommuneCode !== false;
  }
  return true;
}

export function recordFilterReasons(rec: Record<string, unknown>, params: DownloadPdfParams): string[] {
  if (params.scope === "all_visible") return [];
  const reasons: string[] = [];

  const readFilter = params.readFilter ?? "all";
  const isNew = rec.IsNew === true || String(rec.IsNew ?? "").toLowerCase() === "true" || Number(rec.IsNew) === 1;
  if (readFilter === "unread" && !isNew) reasons.push("Đã xem (lọc chưa xem)");
  if (readFilter === "read" && isNew) reasons.push("Chưa xem (lọc đã xem)");

  const titles = [
    ...(params.allowedTitles ?? []),
    ...(params.titleFilter?.trim() ? [params.titleFilter.trim()] : []),
  ]
    .map((t) => normalizeText(t))
    .filter(Boolean);
  if (titles.length > 0) {
    const recTitle = normalizeText(rec.Name ?? rec.TrichYeu ?? "");
    if (!titles.some((t) => recTitle.includes(t))) reasons.push("Không khớp trích yếu");
  }

  if (params.numbers && params.numbers.length > 0) {
    const numSet = new Set(params.numbers);
    const rawNo = String(rec.SoVanBan ?? rec.SoVanban ?? rec.OrderIndex ?? "");
    const m = rawNo.match(/\d+/);
    const so = m ? Number(m[0]) : NaN;
    if (!numSet.has(so)) reasons.push("Không khớp số thông báo");
  }

  if (params.documentSymbols && params.documentSymbols.length > 0) {
    const symNorms = params.documentSymbols.map((s) => normalizeText(s)).filter(Boolean);
    const recSym = normalizeText(rec.SoKyHieu ?? rec.KyHieu ?? rec.Name ?? "");
    if (symNorms.length > 0 && !symNorms.some((s) => recSym.includes(s))) reasons.push("Không khớp ký hiệu VB");
  }

  const dateMode = params.dateMode ?? "none";
  if (dateMode === "exact" || dateMode === "range") {
    const recOrd =
      parseFilterDateOrdinal(rec.NgayVanBan ?? rec.NgayBanHanh ?? rec.NgayKy ?? rec.CreatedDate ?? rec.CreateDate);
    if (!recOrd) {
      reasons.push("Thiếu ngày văn bản");
    } else if (dateMode === "exact") {
      const targetOrd = parseFilterDateOrdinal(params.exactDate);
      if (targetOrd && recOrd !== targetOrd) reasons.push("Khác ngày văn bản");
    } else {
      const startOrd = parseFilterDateOrdinal(params.startDate);
      const endOrd = parseFilterDateOrdinal(params.endDate);
      if ((startOrd && recOrd < startOrd) || (endOrd && recOrd > endOrd)) reasons.push("Ngoài khoảng ngày văn bản");
    }
  }
  return reasons;
}

export function recordMatchesFilters(rec: Record<string, unknown>, params: DownloadPdfParams): boolean {
  return recordFilterReasons(rec, params).length === 0;
}

export function titleFolderName(label: string): string {
  let name = Array.from(
    String(label ?? "")
      .normalize("NFC")
      .replace(/[\x00-\x1f<>:"/\\|?*]/gu, "_")
      .replace(/\s+/gu, " ")
      .trim(),
  )
    .slice(0, 120)
    .join("")
    .replace(/[. ]+$/u, "")
    .trim();
  if (!name) name = "Trich_yeu";
  if (WINDOWS_RESERVED_NAMES.has(name.split(".")[0].toUpperCase())) name = `_${name}`;
  return name;
}

export function resolveDestinationRoot(
  rec: Record<string, unknown>,
  params: DownloadPdfParams,
  outDir: string,
): string {
  const mode = params.folderMode ?? "single";
  if (mode === "single") return outDir;
  const rawTitle = String(rec.TrichYeu ?? rec.Name ?? "Khac");
  const normTitle = normalizeText(rawTitle);
  const allowedList = [
    ...(params.allowedTitles ?? []),
    ...(params.titleFilter?.trim() ? [params.titleFilter.trim()] : []),
  ]
    .map((t) => String(t ?? "").trim())
    .filter(Boolean);

  // Match against allowedTitles in user order (first match wins, matching commit 37b4936)
  const matchedLabel = allowedList.find((label) => normTitle.includes(normalizeText(label)));

  if (mode === "custom" && params.customTitleFolders) {
    const customMap = new Map<string, string>();
    for (const [key, target] of Object.entries(params.customTitleFolders)) {
      const normKey = normalizeText(key);
      if (normKey && String(target ?? "").trim()) {
        customMap.set(normKey, path.resolve(String(target).trim()));
      }
    }
    if (matchedLabel) {
      const direct = customMap.get(normalizeText(matchedLabel));
      if (direct) return direct;
    }
    for (const [normKey, target] of customMap.entries()) {
      if (normTitle.includes(normKey)) return target;
    }
  }

  return path.resolve(outDir, titleFolderName(matchedLabel ?? rawTitle));
}

export interface ScanPagesResult {
  records: Array<Record<string, unknown>>;
  rows: number;
  unique: number;
  duplicates: number;
  total: number | null;
  pages: number;
  terminationReason: "empty_page" | "reported_total" | "reported_total_after_catch_up";
}

function recordKey(record: Record<string, unknown>): string {
  const id = String(record.VanbanDiId ?? record.vanbandiid ?? record.Id ?? "").trim();
  return id ? `ID:${id}` : `DATA:${JSON.stringify(record)}`;
}

/**
 * Paginated HPNet outgoing list scanner (ported from commit e1d977b):
 * - Keeps requestSize steady on the final short page (never misinterprets a short tail as server cap).
 * - When new documents are inserted at the top of the list during scanning and total grows,
 *   re-reads from the head (`catchUp`) until `seen.size >= total`.
 */
export async function scanDocumentPages(
  fetchPage: (startIndex: number, pageSize: number) => Promise<Record<string, unknown>>,
  options: {
    pageSize?: number;
    maxPages?: number;
    maxCatchUpPages?: number;
    log?: (level: "info" | "warn" | "error", msg: string) => void;
    isCancelled?: () => boolean;
  } = {},
): Promise<ScanPagesResult> {
  const pageSize = options.pageSize ?? 100;
  const maxPages = options.maxPages ?? 10000;
  const maxCatchUpPages = options.maxCatchUpPages ?? 20;
  const log = options.log ?? (() => {});
  const isCancelled = options.isCancelled ?? (() => false);

  if (!Number.isSafeInteger(pageSize) || pageSize <= 0) {
    throw new Error("Kích thước trang phải là số nguyên dương.");
  }
  if (!Number.isSafeInteger(maxPages) || maxPages <= 0) {
    throw new Error("Giới hạn số trang phải là số nguyên dương.");
  }

  let startIndex = 0;
  let pageNumber = 0;
  let total: number | null = null;
  let duplicates = 0;
  let requestSize = pageSize;
  const seen = new Set<string>();
  const allRecords: Array<Record<string, unknown>> = [];

  const fetchBatch = async (start: number, size: number): Promise<Array<Record<string, unknown>>> => {
    if (isCancelled()) throw new Error("Đã hủy tải PDF.");
    if (pageNumber >= maxPages) {
      throw new Error(`Đã đạt giới hạn an toàn ${maxPages} trang nhưng chưa xác nhận quét hết.`);
    }
    pageNumber += 1;
    const payload = unwrapPayload(await fetchPage(start, size));
    if (!payload || !Array.isArray(payload.Records)) {
      throw new Error(`Trang ${pageNumber}: phản hồi thiếu danh sách Records; chưa thể xác nhận quét hết.`);
    }
    if (payload.Result && String(payload.Result).toUpperCase() !== "OK") {
      throw new Error(String(payload.Message ?? "HPNet trả về lỗi danh sách."));
    }
    const rawTotal = payload.TotalRecordCount;
    const reported = Number(rawTotal);
    if (
      rawTotal !== null &&
      rawTotal !== undefined &&
      String(rawTotal).trim() !== "" &&
      Number.isSafeInteger(reported) &&
      reported >= 0
    ) {
      if (total !== null && reported !== total) {
        log(
          "warn",
          `[CẢNH BÁO] Tổng trên HPNet thay đổi từ ${total} thành ${reported}; có văn bản được thêm/bớt trong lúc quét.`,
        );
      }
      total = total === null ? reported : Math.max(total, reported);
    }
    return payload.Records as Array<Record<string, unknown>>;
  };

  const addBatch = (batch: Array<Record<string, unknown>>): number => {
    let added = 0;
    for (const rec of batch) {
      const k = recordKey(rec);
      if (seen.has(k)) {
        duplicates += 1;
      } else {
        seen.add(k);
        added += 1;
        allRecords.push(rec);
      }
    }
    return added;
  };

  const makeResult = (
    terminationReason: ScanPagesResult["terminationReason"],
    pagesOverride?: number,
  ): ScanPagesResult => ({
    records: allRecords,
    rows: startIndex,
    unique: seen.size,
    duplicates,
    total,
    pages: pagesOverride ?? pageNumber,
    terminationReason,
  });

  const catchUp = async (reason: string): Promise<ScanPagesResult> => {
    log(
      "info",
      `[ĐỒNG BỘ] Đã đi hết danh sách nhưng mới có ${seen.size}/${total} văn bản riêng biệt (${reason}). Đọc lại đầu danh sách để lấy văn bản vừa được thêm.`,
    );
    let headStart = 0;
    for (let idx = 0; idx < maxCatchUpPages; idx += 1) {
      const batch = await fetchBatch(headStart, requestSize);
      if (!batch.length) break;
      const added = addBatch(batch);
      headStart += batch.length;
      startIndex += batch.length;
      log("info", `[ĐỒNG BỘ] Trang đầu ${idx + 1}: thêm ${added} văn bản mới; ${seen.size}/${total} văn bản riêng biệt.`);
      if (total !== null && seen.size >= total) {
        log("info", `Đã quét đủ ${seen.size}/${total} văn bản riêng biệt sau khi đọc lại đầu danh sách.`);
        return makeResult("reported_total_after_catch_up");
      }
      if (!added) break;
    }
    throw new Error(
      `Quét chưa đủ: HPNet báo ${total} văn bản nhưng chỉ đọc được ${seen.size} mã riêng biệt (${duplicates} dòng lặp), kể cả sau khi đọc lại đầu danh sách. Hãy quét lại khi không ai thêm/xóa văn bản trên HPNet và kiểm tra phạm vi tài khoản.`,
    );
  };

  while (true) {
    const pastReportedEnd = total !== null && startIndex >= total;
    const batch = await fetchBatch(startIndex, requestSize);
    if (!batch.length) {
      if (total !== null && seen.size < total) {
        return catchUp(`trang ${pageNumber} trả rỗng`);
      }
      log("info", `Đã gặp trang cuối rỗng. Đọc ${startIndex} dòng, ${seen.size} văn bản riêng biệt.`);
      return makeResult("empty_page", pageNumber - 1);
    }
    const added = addBatch(batch);
    const isLastPage = total !== null && startIndex + batch.length >= total;
    startIndex += batch.length;
    if (batch.length < requestSize && !isLastPage) {
      log("info", `HPNet trả ${batch.length}/${requestSize} dòng mỗi trang; các trang sau xin ${batch.length} dòng.`);
      requestSize = batch.length;
    }
    log(
      "info",
      `Đã đọc ${startIndex} dòng / tổng HPNet ${total ?? "chưa rõ"}; ${seen.size} văn bản riêng biệt, ${duplicates} dòng lặp (trang ${pageNumber}).`,
    );
    if (total !== null && seen.size >= total) {
      log("info", `Đã quét đủ ${seen.size}/${total} văn bản riêng biệt theo tổng HPNet sau ${pageNumber} trang.`);
      return makeResult("reported_total");
    }
    if (!added) {
      if (pastReportedEnd) {
        return catchUp(`trang ${pageNumber} sau vị trí cuối chỉ lặp lại`);
      }
      throw new Error(
        `Trang ${pageNumber} chỉ lặp lại văn bản đã đọc. Dừng để tránh đếm trùng; chưa xác nhận quét hết. Hãy quét lại khi danh sách ổn định.`,
      );
    }
  }
}

export async function runDownloadPdf(
  params: DownloadPdfParams,
  log: LoggerFn,
  progress: (current: number, total: number, stage: string) => void,
  isCancelled: () => boolean,
) {
  if ((params.fileNameMode ?? "legacy") === "legacy" && !/^\d{5}$/.test(String(params.communeCode ?? "").trim())) {
    throw new Error("Mã xã phải gồm đúng 5 chữ số, ví dụ: 10930 (hoặc chọn chế độ lọc Theo hậu tố).");
  }
  const outDir = path.resolve(params.outputDir);
  await fsp.mkdir(outDir, { recursive: true });

  const { context, closeBrowser } = await launchManagedBrowser(params.browser, true, log);
  try {
    const page = context.pages()[0] || (await context.newPage());
    await ensureHpnetLoggedIn(
      page,
      context,
      HPNET_OUTGOING_MAIN_URL,
      "#SoVanbanDiTableContainer",
      /[?&]action=101(?:&|$)/i,
      params.browser.name,
      log,
      isCancelled,
    );

    log("info", "Đang tải danh sách Văn bản đi trên HPNet...");
    const scanResult = await scanDocumentPages(
      async (start, size) => {
        const resp = await context.request.post(
          `${HPNET_OUTGOING_LIST_URL}?jtStartIndex=${start}&jtPageSize=${size}`,
          {
            form: { key: params.scope === "all_visible" ? "" : (params.titleFilter ?? ""), all: "false" },
            timeout: 60000,
          },
        );
        if (!resp.ok()) throw new Error(`HTTP ${resp.status()} khi đọc danh sách VB đi.`);
        return (await resp.json()) as Record<string, unknown>;
      },
      { pageSize: 100, log, isCancelled },
    );
    const records = scanResult.records;

    const stamp = new Date().toISOString().replace(/[-:T]/g, "").slice(0, 15);
    const csvLogPath = path.join(outDir, `NHAT_KY_TAI_PDF_${stamp}.csv`);
    const auditCsvPath = path.join(outDir, `DOI_SOAT_TOAN_BO_VAN_BAN_${stamp}.csv`);
    const logRows: string[][] = [["Thời gian", "Mã VB", "Số VB", "Trích yếu", "Tên file", "Đường dẫn lưu", "Trạng thái", "Ghi chú"]];
    const auditRows: string[][] = [["Mã VB", "Số VB", "Ký hiệu", "Ngày VB", "Trích yếu", "Khớp lọc", "Lý do lọc"]];

    const matched: Array<Record<string, unknown>> = [];
    for (const r of records) {
      const reasons = recordFilterReasons(r, params);
      const ok = reasons.length === 0;
      if (ok) matched.push(r);
      auditRows.push([
        String(r.VanbanDiId ?? r.vanbandiid ?? r.Id ?? ""),
        String(r.SoVanBan ?? r.SoVanban ?? ""),
        String(r.SoKyHieu ?? r.KyHieu ?? ""),
        String(r.NgayVanBan ?? r.NgayBanHanh ?? r.NgayKy ?? ""),
        String(r.Name ?? r.TrichYeu ?? "").replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim(),
        ok ? "KHỚP" : "BỊ LỌC",
        reasons.join("; "),
      ]);
    }

    log("info", `Tìm thấy ${matched.length}/${records.length} văn bản đi phù hợp. Đang tải PDF...`);
    let downloaded = 0;
    let existed = 0;
    let errors = 0;
    const splitLimit = Math.max(1, params.splitFolderLimit ?? 100);
    const folderCounts = new Map<string, number>();

    for (let i = 0; i < matched.length; i += 1) {
      if (isCancelled()) throw new Error("Đã hủy tải PDF.");
      const rec = matched[i];
      const docId = String(rec.VanbanDiId ?? rec.vanbandiid ?? rec.Id ?? "").trim();
      const docNo = String(rec.SoVanBan ?? rec.SoVanban ?? "").trim();
      const docTitle = String(rec.Name ?? rec.TrichYeu ?? "").replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
      progress(i + 1, matched.length, `Đang kiểm tra văn bản ${i + 1}/${matched.length}`);
      if (!docId) {
        errors += 1;
        continue;
      }
      try {
        const dUrl = new URL(HPNET_OUTGOING_DETAIL_URL);
        dUrl.searchParams.set("VanbanDiId", docId);
        const detailResp = await context.request.get(dUrl.href, { timeout: 60000 });
        if (!detailResp.ok()) throw new Error(`HTTP ${detailResp.status()}`);
        const html = await detailResp.text();
        const links = parseDetailHtmlFileLinks(html);
        for (const link of links) {
          if (!isHpnetUrl(link.url)) {
            log("warn", `[BỎ QUA - URL KHÔNG HỢP LỆ] ${link.url}`);
            continue;
          }
          const safeName = sanitizeDownloadedPdfName(link.fileName);
          if (!safeName) {
            log("warn", `[BỎ QUA - TÊN TỆP KHÔNG HỢP LỆ] ${link.fileName}`);
            continue;
          }
          if (!matchPdfFileName(safeName, params)) {
            logRows.push([new Date().toISOString(), docId, docNo, docTitle, safeName, "", "BỎ QUA", "Không khớp quy tắc tên file"]);
            continue;
          }
          const destRoot = resolveDestinationRoot(rec, params, outDir);
          let destBase = destRoot;
          if (params.splitFolderEnabled) {
            const countInFolder = folderCounts.get(destRoot) ?? 0;
            const batchIdx = Math.floor(countInFolder / splitLimit) + 1;
            const rootName = path.basename(destRoot) || "Phan";
            destBase = path.resolve(destRoot, `${rootName}_${String(batchIdx).padStart(3, "0")}`);
          }
          if (destBase !== destRoot && !destBase.startsWith(destRoot + path.sep)) {
            continue;
          }
          await fsp.mkdir(destBase, { recursive: true });
          const target = path.resolve(destBase, safeName);
          if (!target.startsWith(destBase + path.sep)) {
            log("warn", `[BỎ QUA - ĐƯỜNG DẪN VƯỢT THƯ MỤC ĐÍCH] ${safeName}`);
            continue;
          }
          if (fs.existsSync(target) && !params.overwrite) {
            existed += 1;
            logRows.push([new Date().toISOString(), docId, docNo, docTitle, safeName, target, "ĐÃ TỒN TẠI", "Giữ bản cũ"]);
            continue;
          }
          const pdfResp = await context.request.get(link.url, { timeout: 120000 });
          if (!pdfResp.ok()) throw new Error(`HTTP ${pdfResp.status()} khi tải ${safeName}`);
          const buf = await pdfResp.body();
          if (buf.length > MAX_PDF_DOWNLOAD_BYTES) {
            log("warn", `[BỎ QUA - VƯỢT QUÁ 100 MB] ${safeName}`);
            continue;
          }
          if (buf.subarray(0, 4).toString("ascii") !== "%PDF") {
            log("warn", `[BỎ QUA - KHÔNG PHẢI PDF] ${safeName}`);
            continue;
          }
          const tmp = `${target}.${process.pid}.tmp`;
          await fsp.writeFile(tmp, buf);
          await fsp.rename(tmp, target);
          downloaded += 1;
          folderCounts.set(destRoot, (folderCounts.get(destRoot) ?? 0) + 1);
          logRows.push([new Date().toISOString(), docId, docNo, docTitle, safeName, target, "ĐÃ TẢI", "OK"]);
          log("info", `[ĐÃ TẢI] ${safeName}`);
        }
      } catch (err) {
        errors += 1;
        const msg = err instanceof Error ? err.message : String(err);
        logRows.push([new Date().toISOString(), docId, docNo, docTitle, "", "", "LỖI", msg]);
        log("error", `Lỗi văn bản ${docId}: ${msg}`);
      }
    }

    const toCsv = (rows: string[][]) => `\uFEFF${rows.map((r) => r.map(csvCell).join(",")).join("\r\n")}\r\n`;
    await fsp.writeFile(csvLogPath, toCsv(logRows), "utf8");
    await fsp.writeFile(auditCsvPath, toCsv(auditRows), "utf8");
    log("info", `Đã lưu nhật ký tải CSV: ${csvLogPath}`);
    log("info", `Đã lưu bảng đối soát toàn bộ văn bản CSV: ${auditCsvPath}`);

    return {
      totalScanned: records.length,
      totalMatched: matched.length,
      downloaded,
      existed,
      errors,
      outputDir: outDir,
      csvLogPath,
      auditCsvPath,
    };
  } finally {
    await closeBrowser();
  }
}
