import type { BrowserContext, Dialog, Page } from "playwright-core";
import { BrowserLaunchConfig, ensureHpnetLoggedIn, launchManagedBrowser, LoggerFn } from "./browserManager";
import {
  getDraftRecordId,
  HPNET_DRAFT_MAIN_URL,
  normalizePersonName,
  normalizeText,
  queryDraftRecords,
  selectPersonExact,
} from "./hpnetShared";

export interface ApproveDraftParams {
  browser: BrowserLaunchConfig;
  mode: "scan" | "approve";
  titleFilters: string[];
  submitter: string;
  nextReviewer: string;
  approvedIds?: string[];
  approvedCandidates?: ApprovalCandidate[];
}

export interface ApprovalCandidate {
  id: string;
  titleFilter: string;
  title: string;
  status: string;
  createDate: string;
}

export function selectConfirmedCandidates(live: ApprovalCandidate[], ids: string[], snapshots: ApprovalCandidate[]): ApprovalCandidate[] {
  if (!ids.length || !snapshots.length) {
    throw new Error("Hãy quét danh sách và chọn văn bản cần duyệt trước khi xác nhận.");
  }
  const approved = new Set(ids.map(String));
  const originals = new Map(snapshots.map((candidate) => [String(candidate.id), candidate]));
  if ([...approved].some((id) => !originals.has(id))) {
    throw new Error("Danh sách xác nhận không khớp bản đã quét. Hãy quét lại.");
  }
  return live.filter((candidate) => {
    const original = originals.get(candidate.id);
    return approved.has(candidate.id) && original &&
      normalizeText(candidate.title) === normalizeText(original.title) &&
      normalizeText(candidate.status) === normalizeText(original.status) &&
      candidate.createDate === original.createDate;
  });
}

export function matchingCandidate(
  rec: Record<string, unknown>,
  titleFilter: string,
  expectedStatus: string,
): boolean {
  const nf = normalizeText(titleFilter);
  if (!nf) return false;
  return (
    normalizeText(rec.TrichYeu).includes(nf) &&
    normalizeText(rec.TinhTrangXuly) === normalizeText(expectedStatus)
  );
}

export function selectCandidates(
  records: Array<Record<string, unknown>>,
  titleFilters: string[],
  expectedStatus: string,
): ApprovalCandidate[] {
  const seen = new Set<string>();
  const out: ApprovalCandidate[] = [];
  for (const tf of titleFilters) {
    const nf = normalizeText(tf);
    if (!nf) continue;
    for (const rec of records) {
      const id = getDraftRecordId(rec);
      if (!id || seen.has(id)) continue;
      if (matchingCandidate(rec, tf, expectedStatus)) {
        seen.add(id);
        out.push({
          id,
          titleFilter: tf,
          title: String(rec.TrichYeu ?? "").replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim(),
          status: String(rec.TinhTrangXuly ?? "").replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim(),
          createDate: String(rec.CreateDate ?? ""),
        });
      }
    }
  }
  return out;
}

export async function findRecordById(
  context: BrowserContext,
  id: string,
  titleFilter: string,
): Promise<Record<string, unknown> | null> {
  const filtered = await queryDraftRecords(context, { key: titleFilter, allPages: true, pageSize: 100, targetId: id });
  const direct = filtered.find((r) => getDraftRecordId(r) === id);
  if (direct) return direct;
  if (titleFilter.trim()) {
    const fallback = await queryDraftRecords(context, { key: "", allPages: true, pageSize: 100, targetId: id });
    return fallback.find((r) => getDraftRecordId(r) === id) ?? null;
  }
  return null;
}

const CONFIRM_DELAYS_MS = [250, 500, 750, 1000, 1250, 1500, 1500, 2000, 2000, 2000, 2000, 2000, 2000, 2500, 2500];

export async function waitForStatusChange(
  context: BrowserContext,
  id: string,
  titleFilter: string,
  expectedStatus: string,
  sleep: (ms: number) => Promise<void> = (ms) => new Promise((r) => setTimeout(r, ms)),
): Promise<{ changed: boolean; newStatus: string }> {
  for (let i = 0; i < CONFIRM_DELAYS_MS.length; i += 1) {
    const found = await findRecordById(context, id, titleFilter);
    if (!found) {
      return { changed: true, newStatus: "Không còn trong danh sách đang xử lý" };
    }
    const newStatus = String(found.TinhTrangXuly ?? "").trim();
    if (normalizeText(newStatus) !== normalizeText(expectedStatus)) {
      return { changed: true, newStatus };
    }
    if (i < CONFIRM_DELAYS_MS.length - 1) {
      await sleep(CONFIRM_DELAYS_MS[i]);
    }
  }
  return { changed: false, newStatus: expectedStatus };
}

export async function approveOne(
  page: Page,
  context: BrowserContext,
  cand: ApprovalCandidate,
  expectedStatus: string,
  nextReviewer: string,
  log: LoggerFn,
  hooks?: {
    sleep?: (ms: number) => Promise<void>;
    selectReviewer?: typeof selectPersonExact;
  },
): Promise<{ result: string; newStatus: string }> {
  const id = cand.id;
  // Re-verify live HPNet record before opening approval UI (prevents approving already-changed/edited drafts)
  const live = await findRecordById(context, id, cand.titleFilter);
  if (!live) {
    return { result: "BỎ QUA", newStatus: "Văn bản không còn trong danh sách" };
  }
  if (!matchingCandidate(live, cand.titleFilter, expectedStatus)) {
    return {
      result: "BỎ QUA",
      newStatus: `Trạng thái hoặc trích yếu đã thay đổi (${String(live.TinhTrangXuly ?? "").trim()})`,
    };
  }
  const liveTitle = String(live.TrichYeu ?? "").replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
  if (cand.title && normalizeText(liveTitle) !== normalizeText(cand.title)) {
    return { result: "BỎ QUA", newStatus: "Trích yếu đã thay đổi kể từ lúc quét" };
  }

  if (!/[?&]action=901(?:&|$)/i.test(page.url())) {
    await page.goto(HPNET_DRAFT_MAIN_URL, { waitUntil: "domcontentloaded", timeout: 60000 });
  }
  await page.waitForFunction(() => typeof (window as unknown as Record<string, unknown>).TrinhDuyetVanbanDi === "function", null, {
    timeout: 30000,
  });
  await page.evaluate((rid) => (window as unknown as { TrinhDuyetVanbanDi: (id: string) => void }).TrinhDuyetVanbanDi(rid), id);

  const modal = page.locator("#myModal");
  await modal.waitFor({ state: "visible", timeout: 30000 });
  const frame = page.frameLocator("iframe#frm");
  const openBtn = frame.locator('button[data-id="btnDuyenTrinh"]');
  await openBtn.waitFor({ state: "visible", timeout: 30000 });
  await openBtn.click();

  await frame.locator("#formTrinhduyet").waitFor({ state: "visible", timeout: 15000 });
  const picker = hooks?.selectReviewer ?? selectPersonExact;
  const matched = await picker(frame.locator("#dataLanhdaoId"), nextReviewer, log);

  let dialogText = "";
  const dialogHandler = async (dialog: Dialog) => {
    dialogText = dialog.message();
    try {
      await dialog.accept();
    } catch {}
  };
  page.on("dialog", dialogHandler);
  try {
    log("info", `[GỬI DUYỆT] ${id} -> ${matched}`);
    await frame.locator('#formTrinhduyet input#btnDuyenTrinh[type="submit"]').click({ noWaitAfter: true, timeout: 30000 });
    await Promise.race([
      modal.waitFor({ state: "hidden", timeout: 45000 }).catch(() => null),
      page.waitForTimeout(45000),
    ]);
  } finally {
    page.off("dialog", dialogHandler);
  }

  if (/lỗi|không thể|vui lòng|thất bại/i.test(normalizeText(dialogText))) {
    throw new Error(`HPNet báo lỗi: ${dialogText}`);
  }

  const confirmed = await waitForStatusChange(context, id, cand.titleFilter, expectedStatus, hooks?.sleep);
  if (confirmed.changed) {
    return { result: "ĐÃ DUYỆT", newStatus: confirmed.newStatus };
  }
  throw new Error("Đã bấm duyệt nhưng tình trạng chưa đổi. Dừng để không bấm lặp.");
}

export async function runApproveDraft(
  params: ApproveDraftParams,
  log: LoggerFn,
  progress: (current: number, total: number, stage: string) => void,
  isCancelled: () => boolean,
) {
  const filters = params.titleFilters.map((s) => s.trim()).filter(Boolean);
  if (!filters.length) throw new Error("Trích yếu đang trống.");
  if (!normalizePersonName(params.submitter)) throw new Error("Vui lòng nhập Người trình duyệt hiện tại.");
  if (!normalizePersonName(params.nextReviewer)) throw new Error("Vui lòng nhập Người nhận chuyển tiếp.");
  const expectedStatus = `Đang trình [${params.submitter.trim()}] duyệt`;
  if (params.mode === "approve") {
    selectConfirmedCandidates([], params.approvedIds ?? [], params.approvedCandidates ?? []);
  }

  const { context, closeBrowser } = await launchManagedBrowser(params.browser, false, log);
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

    const records = await queryDraftRecords(context, {
      key: "",
      allPages: true,
      pageSize: 100,
      onPage: (done, total) => log("info", `Đã quét ${done}/${total} văn bản...`),
    });
    const candidates = selectCandidates(records, filters, expectedStatus);
    log("info", `Tìm thấy ${candidates.length} văn bản khớp điều kiện.`);

    if (params.mode === "scan") {
      return { mode: "scan", totalScanned: records.length, candidates };
    }

    const targets = selectConfirmedCandidates(candidates, params.approvedIds ?? [], params.approvedCandidates ?? []);
    const missing = (params.approvedIds ?? []).length - targets.length;
    if (missing > 0) log("warn", `Bỏ qua ${missing} văn bản đã đổi trích yếu, trạng thái hoặc không còn trong danh sách xác nhận.`);
    let completed = 0;

    for (let i = 0; i < targets.length; i += 1) {
      if (isCancelled()) throw new Error("Đã hủy tác vụ Duyệt Dự Thảo.");
      const cand = targets[i];
      progress(i + 1, targets.length, `Đang duyệt ${cand.id}`);
      const r = await approveOne(page, context, cand, expectedStatus, params.nextReviewer, log);
      if (r.result === "ĐÃ DUYỆT") completed += 1;
      log("info", `[${r.result}] ${cand.id} -> ${r.newStatus}`);
    }

    return { mode: "approve", totalTargets: targets.length, completed };
  } finally {
    await closeBrowser();
  }
}
