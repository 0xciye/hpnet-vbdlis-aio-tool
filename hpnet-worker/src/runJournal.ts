import * as fsp from "node:fs/promises";
import * as path from "node:path";
import * as os from "node:os";
import { randomUUID } from "node:crypto";
import type { LoggerFn } from "./browserManager";
import { csvCell } from "./hpnetShared";

export async function withRunJournal<T>(
  tool: string,
  log: LoggerFn,
  action: (logger: LoggerFn) => Promise<T>,
  directory = path.join(process.env.HPNET_LEDGER_DIR || os.tmpdir(), "logs"),
): Promise<T & { txt_log: string; csv_log: string }> {
  await fsp.mkdir(directory, { recursive: true });
  const stem = `${tool}_${new Date().toISOString().replace(/[:.]/g, "-")}_${randomUUID().slice(0, 8)}`;
  const txt_log = path.join(directory, `${stem}.txt`);
  const csv_log = path.join(directory, `${stem}.csv`);
  const rows: string[][] = [];
  const logger: LoggerFn = (level, message) => {
    rows.push([new Date().toISOString(), level, message]);
    log(level, message);
  };
  try {
    logger("info", `Bắt đầu ${tool}.`);
    const result = await action(logger);
    logger("info", "Đã hoàn tất tác vụ.");
    return Object.assign({}, result, { txt_log, csv_log });
  } catch (error) {
    logger("error", error instanceof Error ? error.message : String(error));
    throw error;
  } finally {
    await Promise.all([
      fsp.writeFile(txt_log, `\uFEFF${rows.map((row) => row.join(" | ")).join("\r\n")}\r\n`, "utf8"),
      fsp.writeFile(csv_log, `\uFEFF${[["Thời gian", "Mức độ", "Kết quả / Chi tiết"], ...rows].map((row) => row.map(csvCell).join(",")).join("\r\n")}\r\n`, "utf8"),
    ]);
    log("info", `Nhật ký TXT: ${txt_log}`);
    log("info", `Nhật ký CSV: ${csv_log}`);
  }
}
