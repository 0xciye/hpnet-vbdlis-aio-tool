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
}

export interface ApprovalCandidate {
  id: string;
  titleFilter: string;
  title: string;
  status: string;
  createDate: string;
}

function selectCandidates(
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
      if (
        normalizeText(rec.TrichYeu).includes(nf) &&
        normalizeText(rec.TinhTrangXuly) === normalizeText(expectedStatus)
      ) {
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

async function approveOne(
  page: Page,
  context: BrowserContext,
  cand: ApprovalCandidate,
  expectedStatus: string,
  nextReviewer: string,
  log: LoggerFn,
): Promise<{ result: string; newStatus: string }> {
  const id = cand.id;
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
  const matched = await selectPersonExact(frame.locator("#dataLanhdaoId"), nextReviewer, log);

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

  for (let attempt = 1; attempt <= 10; attempt += 1) {
    const recs = await queryDraftRecords(context, { key: cand.titleFilter, allPages: true, pageSize: 100, targetId: id });
    const found = recs.find((r) => getDraftRecordId(r) === id);
    if (!found) return { result: "ĐÃ DUYỆT", newStatus: "Không còn trong danh sách đang xử lý" };
    const newStatus = String(found.TinhTrangXuly ?? "").trim();
    if (normalizeText(newStatus) !== normalizeText(expectedStatus)) {
      return { result: "ĐÃ DUYỆT", newStatus };
    }
    await new Promise((r) => setTimeout(r, 1000));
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

    const approvedSet = new Set((params.approvedIds ?? []).map(String));
    const targets = approvedSet.size > 0 ? candidates.filter((c) => approvedSet.has(c.id)) : candidates;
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
