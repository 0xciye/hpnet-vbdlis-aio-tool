import * as crypto from "node:crypto";
import * as fsp from "node:fs/promises";
import * as path from "node:path";
import type { BrowserContext, Locator } from "playwright-core";
import type { LoggerFn } from "./browserManager";

export const HPNET_DRAFT_MAIN_URL = "https://qlvb.hpnet.vn/?action=901";
export const HPNET_DRAFT_LIST_URL = "https://qlvb.hpnet.vn/vpdt/dungchung/DuthaoVanbanQuanhuyenV2/VanbanDiListDuthao.aspx";
export const HPNET_OUTGOING_MAIN_URL = "https://qlvb.hpnet.vn/?action=101";
export const HPNET_OUTGOING_LIST_URL = "https://qlvb.hpnet.vn/vpdt/xaphuong/VanbanDiListChuyenvien.aspx";
export const HPNET_OUTGOING_DETAIL_URL = "https://qlvb.hpnet.vn/vpdt/xaphuong/Ajax/LoadVanBanDiInfo.aspx";

export function isHpnetUrl(value: string): boolean {
  try {
    const parsed = new URL(String(value));
    if (parsed.protocol !== "https:") return false;
    const host = parsed.hostname.toLowerCase();
    return host === "qlvb.hpnet.vn" || host === "qlvb2.hpnet.vn" || host === "hpnet.haiphong.gov.vn";
  } catch {
    return false;
  }
}

export function isHpnetLoginUrl(value: string): boolean {
  return isHpnetUrl(value) && /\/Login\.aspx(?:[?#]|$)/i.test(String(value));
}

export function htmlDecodeSimple(value: unknown): string {
  return String(value ?? "")
    .replace(/&nbsp;|&#160;/gi, " ")
    .replace(/&amp;/gi, "&")
    .replace(/&quot;/gi, '"')
    .replace(/&#39;|&apos;/gi, "'")
    .replace(/&lt;/gi, "<")
    .replace(/&gt;/gi, ">");
}

export function normalizeText(value: unknown): string {
  return htmlDecodeSimple(value)
    .normalize("NFC")
    .replace(/<[^>]*>/g, " ")
    .replace(/[–—−]/g, "-")
    .replace(/\s+/g, " ")
    .trim()
    .toLocaleUpperCase("vi-VN");
}

export function normalizePersonName(value: unknown): string {
  return normalizeText(value);
}

export function unwrapPayload(data: unknown): Record<string, unknown> {
  let value = data as Record<string, unknown> | string;
  if (value && typeof value === "object" && "d" in value) {
    value = value.d as Record<string, unknown> | string;
  }
  if (typeof value === "string") {
    value = JSON.parse(value) as Record<string, unknown>;
  }
  return (value ?? {}) as Record<string, unknown>;
}

export function csvCell(value: unknown): string {
  let text = String(value ?? "");
  if (/^[\s\uFEFF]*[=+@-]/u.test(text)) text = `'${text}`;
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export async function sha256File(filePath: string): Promise<string> {
  const data = await fsp.readFile(filePath);
  return crypto.createHash("sha256").update(data).digest("hex");
}

export async function atomicWriteJson(targetPath: string, payload: unknown): Promise<void> {
  await fsp.mkdir(path.dirname(targetPath), { recursive: true });
  const temp = `${targetPath}.${process.pid}.tmp`;
  await fsp.writeFile(temp, JSON.stringify(payload, null, 2), "utf8");
  await fsp.rename(temp, targetPath).catch(async () => {
    await fsp.rm(targetPath, { force: true });
    await fsp.rename(temp, targetPath);
  });
}

export function findUniqueNormalizedPerson(
  items: Array<string | { text?: string; disabled?: boolean }>,
  targetName: string,
): { index: number; text: string } {
  const target = normalizePersonName(targetName);
  if (!target) throw new Error("Tên người duyệt đang trống.");
  const matches = items
    .map((item, index) => ({
      index,
      text: String(typeof item === "string" ? item : item?.text ?? "").replace(/\s+/g, " ").trim(),
      disabled: typeof item === "string" ? false : Boolean(item?.disabled),
    }))
    .filter((item) => !item.disabled && normalizePersonName(item.text) === target);

  if (!matches.length) {
    const available = items
      .map((item) => String(typeof item === "string" ? item : item?.text ?? "").replace(/\s+/g, " ").trim())
      .filter(Boolean)
      .slice(0, 20);
    throw new Error(
      `Không tìm thấy người duyệt: ${targetName.trim()} trong danh sách hiện tại trên HPNet.${
        available.length ? ` Danh sách đang thấy: ${available.join(" | ")}` : ""
      }`,
    );
  }
  if (matches.length > 1) {
    throw new Error(`Có ${matches.length} người trùng tên ${targetName.trim()} trong danh sách. Dừng để tránh chọn nhầm.`);
  }
  return matches[0];
}

export async function selectPersonExact(selectLocator: Locator, targetName: string, log: LoggerFn): Promise<string> {
  const options = await selectLocator.locator("option").evaluateAll((nodes) =>
    nodes.map((node) => {
      const opt = node as unknown as HTMLOptionElement;
      return {
        text: opt.textContent || "",
        disabled: Boolean(opt.disabled),
      };
    }),
  );
  const match = findUniqueNormalizedPerson(options, targetName);
  await selectLocator.selectOption({ index: match.index });
  const selectedText = String((await selectLocator.locator("option:checked").textContent()) ?? "")
    .replace(/\s+/g, " ")
    .trim();
  if (normalizePersonName(selectedText) !== normalizePersonName(targetName)) {
    throw new Error(`HPNet không giữ đúng lựa chọn người duyệt ${targetName.trim()}.`);
  }
  log("info", `[MATCH NGƯỜI] Yêu cầu: ${targetName.trim()} | Trên HPNet: ${selectedText}`);
  return selectedText;
}

export async function queryDraftRecords(
  context: BrowserContext,
  opts: {
    key?: string;
    allPages?: boolean;
    pageSize?: number;
    targetId?: string | null;
    onPage?: (done: number, total: number) => void;
  } = {},
): Promise<Array<Record<string, unknown>>> {
  let startIndex = 0;
  let pageSize = opts.pageSize ?? 100;
  let total = 0;
  const records: Array<Record<string, unknown>> = [];

  do {
    const response = await context.request.post(
      `${HPNET_DRAFT_LIST_URL}?jtStartIndex=${startIndex}&jtPageSize=${pageSize}`,
      {
        form: { key: opts.key ?? "", all: "false", status: "0" },
        timeout: 60000,
      },
    );
    if (!response.ok()) {
      throw new Error(`Không đọc được danh sách VB dự thảo: HTTP ${response.status()}.`);
    }
    const contentType = response.headers()["content-type"] || "";
    if (/text\/html/i.test(contentType)) {
      throw new Error("Phiên đăng nhập HPNet đã hết hạn.");
    }
    const payload = unwrapPayload(await response.json());
    if (payload.Result && String(payload.Result).toUpperCase() !== "OK") {
      throw new Error(String(payload.Message || "HPNet trả về lỗi danh sách VB dự thảo."));
    }
    const batch = Array.isArray(payload.Records) ? (payload.Records as Array<Record<string, unknown>>) : [];
    total = Number(payload.TotalRecordCount ?? batch.length);
    records.push(...batch);
    startIndex += batch.length;
    if (batch.length && batch.length < pageSize) pageSize = batch.length;
    if (opts.onPage) opts.onPage(Math.min(startIndex, total), total);
    if (
      opts.targetId &&
      batch.some((item) => String(item.VanbanDiId ?? item.VanBanDiId ?? item.ID ?? item.Id ?? "").trim() === opts.targetId)
    ) {
      break;
    }
    if (!opts.allPages || !batch.length) break;
  } while (startIndex < total);

  return records;
}

export function getDraftRecordId(record: Record<string, unknown>): string {
  return String(record?.VanbanDiId ?? record?.VanBanDiId ?? record?.ID ?? record?.Id ?? "").trim();
}
