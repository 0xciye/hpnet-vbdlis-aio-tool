import { describe, expect, it } from "vitest";
import * as fs from "node:fs/promises";
import * as os from "node:os";
import * as path from "node:path";
import { selectConfirmedCandidates, type ApprovalCandidate } from "./approveDraft";
import { withRunJournal } from "./runJournal";

describe("legacy approval and journal parity", () => {
  const candidate: ApprovalCandidate = { id: "1", title: "Thông báo xác nhận", titleFilter: "Thông báo", status: "Đang trình A duyệt", createDate: "2026-11-30" };
  it("requires a scan snapshot and never broadens an empty selection", () => {
    expect(() => selectConfirmedCandidates([candidate], [], [candidate])).toThrow();
    expect(() => selectConfirmedCandidates([candidate], ["1"], [])).toThrow();
    expect(() => selectConfirmedCandidates([candidate], ["2"], [candidate])).toThrow();
    expect(selectConfirmedCandidates([candidate], ["1"], [candidate])).toEqual([candidate]);
    expect(selectConfirmedCandidates([{ ...candidate, title: "Trích yếu đã sửa" }], ["1"], [candidate])).toEqual([]);
    expect(selectConfirmedCandidates([{ ...candidate, createDate: "2026-12-01" }], ["1"], [candidate])).toEqual([]);
  });
  it("keeps Unicode TXT and CSV logs for successful and interrupted runs", async () => {
    const root = await fs.mkdtemp(path.join(os.tmpdir(), "hpnet-journal-"));
    try {
      const result = await withRunJournal("upload", () => {}, async (log) => {
        log("info", "ĐÃ UP: Mậu Tài, thửa 24");
        return { uploaded: 1 };
      }, root);
      expect(result.uploaded).toBe(1);
      expect(await fs.readFile(result.txt_log, "utf8")).toContain("Mậu Tài");
      expect(await fs.readFile(result.csv_log, "utf8")).toContain('"ĐÃ UP: Mậu Tài, thửa 24"');
      await expect(withRunJournal("approve", () => {}, async () => { throw new Error("Đã hủy tác vụ"); }, root)).rejects.toThrow("Đã hủy");
      const logs = await fs.readdir(root);
      expect(logs).toHaveLength(4);
      const failure = logs.find((name) => name.startsWith("approve") && name.endsWith(".txt"))!;
      expect(await fs.readFile(path.join(root, failure), "utf8")).toContain("Đã hủy tác vụ");
    } finally {
      for (const name of await fs.readdir(root)) await fs.unlink(path.join(root, name));
      await fs.rmdir(root);
    }
  });
});
