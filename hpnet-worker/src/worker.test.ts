import * as path from "node:path";
import { describe, expect, it } from "vitest";
import { isAllowedAutomationUrl } from "./browserManager";
import {
  matchPdfFileName,
  parseDetailHtmlFileLinks,
  recordFilterReasons,
  recordMatchesFilters,
  resolveDestinationRoot,
  sanitizeDownloadedPdfName,
  scanDocumentPages,
  titleFolderName,
} from "./downloader";
import { csvCell, findUniqueNormalizedPerson, isHpnetLoginUrl, isHpnetUrl, normalizePersonName } from "./hpnetShared";
import { documentKey, parcelFromFileName, parseHpnetDateMs } from "./uploadDraft";

describe("HPNet Worker Core & Security", () => {
  it("normalizes document keys consistently across doc/docx/signed pdf", () => {
    const key = documentKey("CHUACOGIAY_10930_112_54-TBXN.docx");
    expect(documentKey("CHUACOGIAY_10930_112_54-TBXN.doc")).toBe(key);
    expect(documentKey("CHUACOGIAY_10930_112_54-TBXN.signed.pdf")).toBe(key);
    expect(documentKey("CHUACOGIAY_10930_112_54-TBXN.ldsigned.pdf")).toBe(key);
    expect(documentKey("CHUACOGIAY_10930_112_54-TBXN.lsigned.pdf")).toBe(key);
  });

  it("parses decimal sheet/parcel identifiers and strips leading zeros", () => {
    const p1 = parcelFromFileName("CHUACOGIAY_10930_112_054-TBXN.docx");
    expect(p1).toEqual({ commune: "10930", sheet: "112", parcel: "54", suffix: "TBXN" });
    const p2 = parcelFromFileName("CHUACAPGIAY_10930_12.1_45.2-HSDK.ldsigned.pdf");
    expect(p2).toEqual({ commune: "10930", sheet: "12.1", parcel: "45.2", suffix: "HSDK" });
    expect(parcelFromFileName("Thong bao chung.docx")).toBeNull();
  });

  it("matches reviewers uniquely and rejects duplicates", () => {
    expect(normalizePersonName("  Nguyễn   Văn A ")).toBe(normalizePersonName("nguyễn văn a"));
    expect(findUniqueNormalizedPerson(["Trần Thị B", "Nguyễn Văn A"], " nguyễn văn a ").index).toBe(1);
    expect(() => findUniqueNormalizedPerson(["Nguyễn Văn A", "NGUYỄN VĂN A"], "Nguyễn Văn A")).toThrow(/trùng tên/);
  });

  it("enforces HTTPS-only HPNet & VNeID domain allowlist and CSV formula neutralization", () => {
    expect(isHpnetUrl("https://qlvb.hpnet.vn/?action=901")).toBe(true);
    expect(isHpnetUrl("http://qlvb.hpnet.vn/?action=901")).toBe(false);
    expect(isHpnetUrl("https://id.vneid.gov.vn/oauth2/authorize")).toBe(false);
    expect(isHpnetLoginUrl("https://qlvb.hpnet.vn/Login.aspx?ReturnUrl=%2f")).toBe(true);
    expect(isAllowedAutomationUrl("https://qlvb.hpnet.vn/?action=101")).toBe(true);
    expect(isAllowedAutomationUrl("http://qlvb.hpnet.vn/?action=101")).toBe(false);
    expect(isAllowedAutomationUrl("https://id.vneid.gov.vn/login")).toBe(true);
    expect(isAllowedAutomationUrl("chrome://settings")).toBe(false);
    expect(isAllowedAutomationUrl("https://evil.example.com/phish")).toBe(false);
    expect(csvCell("=HYPERLINK(1)").startsWith("'=")).toBe(true);
  });

  it("blocks SSRF / non-HPNet PDF download links and traversal filenames", () => {
    const html = `
      <a href="/files/valid.pdf">valid.pdf</a>
      <a href="https://attacker.example/steal.pdf">steal.pdf</a>
      <a href="http://127.0.0.1:8080/internal.pdf">internal.pdf</a>
      <a href="http://qlvb.hpnet.vn/insecure.pdf">insecure.pdf</a>
    `;
    const links = parseDetailHtmlFileLinks(html);
    expect(links).toHaveLength(1);
    expect(links[0].url).toBe("https://qlvb.hpnet.vn/files/valid.pdf");
    expect(sanitizeDownloadedPdfName("../../../evil.pdf")).toBe("evil.pdf");
    expect(sanitizeDownloadedPdfName("CON.pdf")).toBe("_CON.pdf");
    expect(sanitizeDownloadedPdfName("..")).toBeNull();
  });

  it("filters HPNet records by read status, symbols, dates, and suffix mode", () => {
    const rec = {
      Name: "Thông báo xác nhận kết quả",
      SoVanBan: "Số: 105/TB-UBND",
      SoKyHieu: "105/TB-UBND",
      IsNew: true,
      NgayVanBan: "15/08/2026",
    };
    const dummyBrowser = { id: "msedge", name: "Edge", engine: "chromium" as const, executablePath: "" };
    expect(
      recordMatchesFilters(rec, {
        browser: dummyBrowser,
        outputDir: ".",
        readFilter: "unread",
        allowedTitles: ["xác nhận kết quả"],
        numbers: [105],
        documentSymbols: ["TB-UBND"],
        dateMode: "exact",
        exactDate: "15/08/2026",
      }),
    ).toBe(true);
    expect(
      recordMatchesFilters(rec, { browser: dummyBrowser, outputDir: ".", readFilter: "read" }),
    ).toBe(false);
    expect(
      matchPdfFileName("1_NguyenVanA.ldsigned.pdf", {
        browser: dummyBrowser,
        outputDir: ".",
        fileNameMode: "suffix",
        fileSuffixes: [".signed", ".ldsigned"],
      }),
    ).toBe(true);
    expect(parseHpnetDateMs("/Date(1755216000000)/")).toBe(1755216000000);
    expect(
      resolveDestinationRoot(
        rec,
        {
          browser: dummyBrowser,
          outputDir: "C:\\Out",
          folderMode: "custom",
          customTitleFolders: { "xác nhận kết quả": "C:\\CustomDir" },
        },
        "C:\\Out",
      ),
    ).toContain("CustomDir");
    expect(recordFilterReasons(rec, { browser: dummyBrowser, outputDir: ".", readFilter: "read" })).toContain(
      "Chưa xem (lọc đã xem)",
    );
  });

  it("handles HPNet capped 50-row pages, 14-row short tail, and growing lists with catch-up (commit e1d977b)", async () => {
    const makeRecords = (n: number) =>
      Array.from({ length: n }, (_, i) => ({ VanbanDiId: i + 1, OrderIndex: i + 1, Name: "TB-ĐKĐĐ" }));

    // 1. Capped 50-row pages on 920 records
    const cappedList = makeRecords(920);
    const cappedRequests: string[] = [];
    const capped = await scanDocumentPages(
      async (start, requestedSize) => {
        cappedRequests.push(`${start}/${requestedSize}`);
        const size = Math.min(requestedSize, 50);
        const pageIndex = Math.floor(start / requestedSize);
        return { Result: "OK", TotalRecordCount: 920, Records: cappedList.slice(pageIndex * size, pageIndex * size + size) };
      },
      { pageSize: 100 },
    );
    expect(capped.unique).toBe(920);
    expect(capped.duplicates).toBe(0);
    expect(capped.terminationReason).toBe("reported_total");
    expect(cappedRequests.slice(0, 3)).toEqual(["0/100", "50/50", "100/50"]);

    // 2. Growing list during scan (5762 -> 5766) with short tail and catch-up
    const growingList = makeRecords(5762).reverse();
    let growingCalls = 0;
    let nextNewId = 100000;
    const growingRequests: string[] = [];
    const growingLogs: string[] = [];
    const growing = await scanDocumentPages(
      async (start, requestedSize) => {
        growingCalls += 1;
        if (growingCalls === 40 || growingCalls === 90) {
          growingList.unshift(
            { VanbanDiId: nextNewId, OrderIndex: nextNewId, Name: "TB-ĐKĐĐ" },
            { VanbanDiId: nextNewId + 1, OrderIndex: nextNewId + 1, Name: "TB-ĐKĐĐ" },
          );
          nextNewId += 2;
        }
        growingRequests.push(`${start}/${requestedSize}`);
        const size = Math.min(requestedSize, 50);
        const pageIndex = Math.floor(start / requestedSize);
        return {
          Result: "OK",
          TotalRecordCount: growingList.length,
          Records: growingList.slice(pageIndex * size, pageIndex * size + size),
        };
      },
      { pageSize: 100, log: (_lvl, msg) => growingLogs.push(msg) },
    );
    expect(growing.total).toBe(5766);
    expect(growing.unique).toBe(5766);
    expect(growing.records).toHaveLength(5766);
    expect(growing.terminationReason).toBe("reported_total_after_catch_up");
    expect(growingLogs.some((m) => m.includes("[ĐỒNG BỘ]"))).toBe(true);
    expect(growingRequests.slice(1).every((req) => req.endsWith("/50"))).toBe(true);

    // 3. Short 14-row last page (5764 records) ends cleanly without shrinking request size
    const shortTail = makeRecords(5764);
    const shortTailRequests: string[] = [];
    const shortRes = await scanDocumentPages(
      async (start, requestedSize) => {
        shortTailRequests.push(`${start}/${requestedSize}`);
        const size = Math.min(requestedSize, 50);
        const pageIndex = Math.floor(start / requestedSize);
        return {
          Result: "OK",
          TotalRecordCount: 5764,
          Records: shortTail.slice(pageIndex * size, pageIndex * size + size),
        };
      },
      { pageSize: 100 },
    );
    expect(shortRes.unique).toBe(5764);
    expect(shortRes.duplicates).toBe(0);
    expect(shortRes.terminationReason).toBe("reported_total");
    expect(shortTailRequests).toHaveLength(116);

    // 4. Vanished records still fail with "Quét chưa đủ" even after catch-up
    const vanished = makeRecords(120);
    await expect(
      scanDocumentPages(
        async (start, requestedSize) => ({
          Result: "OK",
          TotalRecordCount: 125,
          Records: vanished.slice(start, start + requestedSize),
        }),
        { pageSize: 50 },
      ),
    ).rejects.toThrow(/Quét chưa đủ/);
  });

  it("maps each trích yếu to its own sanitized folder and supports custom overrides (commit 37b4936)", () => {
    expect(titleFolderName("TB: Mao Điền / Thôn 3")).toBe("TB_ Mao Điền _ Thôn 3");
    expect(titleFolderName("CON")).toBe("_CON");
    expect(titleFolderName("Kế hoạch.")).toBe("Kế hoạch");

    const dummyBrowser = { id: "msedge", name: "Edge", engine: "chromium" as const, executablePath: "" };
    const titles = ["Thông báo xác nhận - Lê Vũ", "TB: Mao Điền / Thôn 3"];
    const parent = path.resolve("C:\\Out\\TBXN");
    const rec = { TrichYeu: "TB: Mao Điền / Thôn 3 thửa 1" };

    const byTitleDest = resolveDestinationRoot(
      rec,
      { browser: dummyBrowser, outputDir: parent, folderMode: "by_title", allowedTitles: titles },
      parent,
    );
    expect(path.basename(byTitleDest)).toBe("TB_ Mao Điền _ Thôn 3");
    expect(path.dirname(byTitleDest)).toBe(parent);

    const customDest = resolveDestinationRoot(
      { TrichYeu: "Thông báo xác nhận - Lê Vũ thửa 2" },
      {
        browser: dummyBrowser,
        outputDir: parent,
        folderMode: "custom",
        allowedTitles: titles,
        customTitleFolders: { "thông báo xác nhận - lê vũ": "C:\\RiengLeVu" },
      },
      parent,
    );
    expect(customDest).toBe(path.resolve("C:\\RiengLeVu"));
  });

  it("rejects non-conforming parcel filenames per full format (commit 9613b7c)", () => {
    for (const invalid of [
      "Thong bao chung.docx",
      "DAGIAY_10930_112_54-TBXN.docx",
      "CHUACOGIAY_112_54-TBXN.docx",
      "CHUACOGIAY_10930_112_54.docx",
    ]) {
      expect(parcelFromFileName(invalid)).toBeNull();
    }
  });
});
