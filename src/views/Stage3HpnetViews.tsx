import { ArrowRight, Download, ExternalLink, FolderPlus, Plus, Search, Send, Trash2, Upload } from "lucide-react";
import { useEffect, useState } from "react";
import { api, pickFolder } from "../api";
import { FieldHelp } from "../components/FieldHelp";
import { ToolProfileBar } from "../components/ToolProfileBar";
import { FIELD_HELP } from "../lib/fieldHelpTexts";
import type { ToolId, WorkspaceState } from "../types";

interface Stage3Props {
  workspace: WorkspaceState;
  onLog: (tool: string, level: "info" | "warn" | "error", msg: string) => void;
  onHandoff: (nextTool: ToolId, patch?: Partial<WorkspaceState>) => void;
}

interface UploadBatchRow {
  folder: string;
  abstract: string;
}

export function HpnetUploadView({ workspace, onLog, onHandoff }: Stage3Props) {
  const [runLogs, setRunLogs] = useState<{ txt?: string; csv?: string }>({});
  const [batches, setBatches] = useState<UploadBatchRow[]>([
    {
      folder: workspace.generated_docs_dir || workspace.work_dir || "",
      abstract: "Thông báo xác nhận kết quả đăng ký đất đai",
    },
  ]);
  const [sharedAbstract, setSharedAbstract] = useState(false);
  const [reviewer, setReviewer] = useState("");
  const [skipExisting, setSkipExisting] = useState(true);
  const [reuploadModified, setReuploadModified] = useState(false);
  const [forceUpload, setForceUpload] = useState(false);
  const [dryRun, setDryRun] = useState(false);
  const [busy, setBusy] = useState(false);

  const addBatch = async () => {
    const dir = await pickFolder("Chọn thêm thư mục Word dự thảo");
    setBatches((prev) => [
      ...prev,
      {
        folder: dir || "",
        abstract: prev[0]?.abstract || "Đơn đăng ký đất đai",
      },
    ]);
  };

  const updateBatch = (index: number, patch: Partial<UploadBatchRow>) => {
    setBatches((prev) =>
      prev.map((row, idx) => {
        if (sharedAbstract && patch.abstract !== undefined) {
          return idx === index ? { ...row, ...patch } : { ...row, abstract: patch.abstract };
        }
        return idx === index ? { ...row, ...patch } : row;
      }),
    );
  };

  const validBatches = batches.filter((b) => b.folder.trim() !== "");

  const runUpload = async () => {
    setBusy(true);
    try {
      const normalized = validBatches.map((b) => ({
        folder: b.folder.trim(),
        abstract: sharedAbstract ? batches[0].abstract : b.abstract,
      }));
      const res = await api.invokeCommand<Record<string, unknown>>("run_hpnet_upload", {
        browserId: workspace.selected_browser_id,
        customBrowserPath: workspace.custom_browser_path || null,
        params: {
          batches: normalized,
          reviewerLevel1: reviewer,
          skipExistingParcels: skipExisting,
          reuploadModified,
          forceUpload,
          dryRun,
        },
      });
      setRunLogs({ txt: typeof res.txt_log === "string" ? res.txt_log : undefined, csv: typeof res.csv_log === "string" ? res.csv_log : undefined });
      onLog("hpnet_upload", "info", `Hoàn tất tải lên: ${JSON.stringify(res)}`);
    } catch (e) {
      onLog("hpnet_upload", "error", String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5 max-w-5xl">
      <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b" style={{ borderColor: "var(--border)" }}>
        <div>
          <h2 className="text-lg font-bold tracking-tight" style={{ color: "var(--text-primary)" }}>
            HPNet — Upload Dự Thảo (Chọn nhiều thư mục)
          </h2>
          <p className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
            Chọn một hoặc nhiều thư mục chứa tệp Word (.doc/.docx) để tải lên HPNet; mỗi lần chạy mở cửa sổ trình duyệt trắng mới và xóa sạch phiên khi đóng.
          </p>
        </div>
        <button onClick={() => onHandoff("hpnet_approve")} className="btn-secondary">
          Sang Duyệt Dự Thảo <ArrowRight className="w-3.5 h-3.5" />
        </button>
      </div>

      <ToolProfileBar
        toolKey="hpnet_upload"
        getCurrentState={() => ({
          batches,
          sharedAbstract,
          reviewer,
          skipExisting,
          reuploadModified,
          forceUpload,
          dryRun,
        })}
        onApplyProfile={(p) => {
          if (Array.isArray(p.batches) && p.batches.length > 0) setBatches(p.batches as UploadBatchRow[]);
          if (typeof p.sharedAbstract === "boolean") setSharedAbstract(p.sharedAbstract);
          if (typeof p.reviewer === "string") setReviewer(p.reviewer);
          if (typeof p.skipExisting === "boolean") setSkipExisting(p.skipExisting);
          if (typeof p.reuploadModified === "boolean") setReuploadModified(p.reuploadModified);
          if (typeof p.forceUpload === "boolean") setForceUpload(p.forceUpload);
          if (typeof p.dryRun === "boolean") setDryRun(p.dryRun);
        }}
        onLog={onLog}
      />

      <section
        className="rounded-lg border p-4 space-y-4"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-xs font-semibold" style={{ color: "var(--text-primary)" }}>
            Danh sách thư mục dự thảo & Trích yếu từng thư mục ({batches.length})
          </div>
          <div className="flex items-center gap-3">
            <label className="flex items-center gap-1.5 text-xs cursor-pointer" style={{ color: "var(--text-secondary)" }}>
              <input type="checkbox" checked={sharedAbstract} onChange={(e) => setSharedAbstract(e.target.checked)} />
              Dùng chung 1 trích yếu
            </label>
            <button onClick={() => void addBatch()} className="btn-secondary !py-1 text-xs">
              <FolderPlus className="w-3.5 h-3.5" /> Thêm thư mục
            </button>
          </div>
        </div>

        <div className="space-y-3">
          {batches.map((b, idx) => (
            <div
              key={idx}
              className="rounded-md border p-3 space-y-2.5"
              style={{ backgroundColor: "var(--bg-canvas)", borderColor: "var(--border)" }}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-[11px] font-semibold" style={{ color: "var(--text-secondary)" }}>
                  Thư mục #{idx + 1}
                </span>
                {batches.length > 1 && (
                  <button
                    onClick={() => setBatches((prev) => prev.filter((_, i) => i !== idx))}
                    className="text-xs hover:opacity-80 flex items-center gap-1"
                    style={{ color: "var(--err)" }}
                  >
                    <Trash2 className="w-3 h-3" /> Xóa
                  </button>
                )}
              </div>
              <div className="flex gap-2">
                <input
                  value={b.folder}
                  onChange={(e) => updateBatch(idx, { folder: e.target.value })}
                  placeholder="Chọn thư mục chứa tệp .doc / .docx..."
                  className="field-input flex-1 text-xs"
                />
                <button
                  onClick={async () => {
                    const d = await pickFolder(`Thư mục dự thảo #${idx + 1}`);
                    if (d) updateBatch(idx, { folder: d });
                  }}
                  className="btn-secondary shrink-0"
                >
                  Chọn thư mục
                </button>
              </div>
              {(!sharedAbstract || idx === 0) && (
                <div>
                  <label className="field-label">
                    {sharedAbstract ? "Trích yếu chung cho mọi thư mục" : `Trích yếu văn bản cho Thư mục #${idx + 1}`}
                  </label>
                  <input
                    value={b.abstract}
                    onChange={(e) => updateBatch(idx, { abstract: e.target.value })}
                    className="field-input text-xs"
                  />
                </div>
              )}
            </div>
          ))}
        </div>

        <div>
          <label className="field-label">Người duyệt cấp 1 / Lãnh đạo</label>
          <input
            value={reviewer}
            onChange={(e) => setReviewer(e.target.value)}
            placeholder="Nhập đúng họ tên hiển thị trên HPNet"
            className="field-input text-xs"
          />
        </div>

        <div className="flex flex-wrap gap-x-5 gap-y-2 pt-1 text-xs" style={{ color: "var(--text-primary)" }}>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={skipExisting}
              disabled={forceUpload}
              onChange={(e) => setSkipExisting(e.target.checked)}
            />
            Bỏ qua thửa đã có trên HPNet
            <FieldHelp label="Bỏ qua thửa đã có trên HPNet" tip={FIELD_HELP.uploadSkipExisting} />
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input
              type="checkbox"
              checked={reuploadModified}
              disabled={forceUpload || !skipExisting}
              onChange={(e) => setReuploadModified(e.target.checked)}
            />
            Tải lại nếu tệp vừa được chỉnh sửa mới hơn
            <FieldHelp label="Tải lại nếu tệp mới hơn" tip={FIELD_HELP.uploadReuploadModified} />
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={forceUpload} onChange={(e) => setForceUpload(e.target.checked)} />
            Ép tải lại tất cả (bỏ qua chống trùng)
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} />
            Chỉ kiểm tra danh sách, chưa tải lên
            <FieldHelp label="Chế độ kiểm tra" tip={FIELD_HELP.uploadDryRun} />
          </label>
        </div>
      </section>

      <button onClick={runUpload} disabled={busy || validBatches.length === 0 || !reviewer.trim()} className="btn-primary">
        <Upload className="w-3.5 h-3.5" /> Bắt đầu Upload Dự Thảo ({validBatches.length} thư mục)
      </button>
      <div className="flex gap-2">
        {Object.entries(runLogs).filter(([, file]) => file).map(([kind, file]) => (
          <button key={kind} className="btn-secondary" onClick={() => void api.invokeCommand("open_local_file", { path: file })}>Mở nhật ký {kind.toUpperCase()}</button>
        ))}
      </div>
    </div>
  );
}

interface CandidateRow {
  id: string;
  titleFilter?: string;
  title: string;
  status: string;
  createDate?: string;
}

export function HpnetApproveView({ workspace, onLog, onHandoff }: Stage3Props) {
  const [runLogs, setRunLogs] = useState<{ txt?: string; csv?: string }>({});
  const [titleFilters, setTitleFilters] = useState("Thông báo xác nhận kết quả đăng ký đất đai");
  const [submitter, setSubmitter] = useState("");
  const [nextReviewer, setNextReviewer] = useState("");
  const [candidates, setCandidates] = useState<CandidateRow[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => { setCandidates([]); setSelectedIds([]); },
    [titleFilters, submitter, nextReviewer, workspace.selected_browser_id, workspace.custom_browser_path]);

  const runMode = async (mode: "scan" | "approve") => {
    setBusy(true);
    try {
      const res = await api.invokeCommand<{ candidates?: CandidateRow[]; completed?: number; txt_log?: string; csv_log?: string }>("run_hpnet_approve", {
        browserId: workspace.selected_browser_id,
        customBrowserPath: workspace.custom_browser_path || null,
        params: {
          mode,
          titleFilters: titleFilters.split(/\r?\n/).map((s) => s.trim()).filter(Boolean),
          submitter,
          nextReviewer,
          approvedIds: selectedIds,
          approvedCandidates: candidates.filter((candidate) => selectedIds.includes(candidate.id)),
        },
      });
      setRunLogs({ txt: res.txt_log, csv: res.csv_log });
      if (mode === "scan" && res.candidates) {
        setCandidates(res.candidates);
        setSelectedIds(res.candidates.map((c) => c.id));
        onLog("hpnet_approve", "info", `Tìm thấy ${res.candidates.length} văn bản đúng trích yếu và trạng thái.`);
      } else {
        onLog("hpnet_approve", "info", `Đã chuyển duyệt ${res.completed ?? 0} văn bản.`);
      }
    } catch (e) {
      onLog("hpnet_approve", "error", String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5 max-w-5xl">
      <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b" style={{ borderColor: "var(--border)" }}>
        <div>
          <h2 className="text-lg font-bold tracking-tight" style={{ color: "var(--text-primary)" }}>
            HPNet — Duyệt Dự Thảo (Chuyển tiếp văn bản đã Upload)
          </h2>
          <p className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
            Bước 1 quét danh sách dự thảo đang trình trên HPNet; Bước 2 đánh dấu các văn bản cần chuyển và xác nhận gửi duyệt tiếp. (Nếu cần chọn thư mục để tải tệp lên, dùng tab Upload Dự Thảo).
          </p>
        </div>
        <div className="flex gap-2">
          <button onClick={() => onHandoff("hpnet_upload")} className="btn-secondary">
            Về Upload Dự Thảo
          </button>
          <button onClick={() => onHandoff("hpnet_download")} className="btn-secondary">
            Sang PDF Downloader <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      <ToolProfileBar
        toolKey="hpnet_approve"
        getCurrentState={() => ({ titleFilters, submitter, nextReviewer })}
        onApplyProfile={(p) => {
          if (typeof p.titleFilters === "string") setTitleFilters(p.titleFilters);
          if (typeof p.submitter === "string") setSubmitter(p.submitter);
          if (typeof p.nextReviewer === "string") setNextReviewer(p.nextReviewer);
        }}
        onLog={onLog}
      />

      <section
        className="rounded-lg border p-4 grid grid-cols-1 md:grid-cols-2 gap-3"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        <div className="md:col-span-2">
          <label className="field-label">Cụm từ trích yếu cần lọc (mỗi dòng một cụm)</label>
          <textarea
            rows={3}
            value={titleFilters}
            onChange={(e) => setTitleFilters(e.target.value)}
            className="field-input text-xs"
          />
        </div>
        <div>
          <label className="field-label">Người trình duyệt hiện tại (chủ hồ sơ)</label>
          <input
            value={submitter}
            onChange={(e) => setSubmitter(e.target.value)}
            placeholder="Ví dụ: Nguyễn Văn A"
            className="field-input text-xs"
          />
        </div>
        <div>
          <label className="field-label">Người nhận chuyển tiếp</label>
          <input
            value={nextReviewer}
            onChange={(e) => setNextReviewer(e.target.value)}
            placeholder="Ví dụ: Lê Văn Định"
            className="field-input text-xs"
          />
        </div>
      </section>

      <div className="flex flex-wrap gap-2">
        <button onClick={() => runMode("scan")} disabled={busy || !submitter.trim() || !nextReviewer.trim()} className="btn-secondary">
          <Search className="w-3.5 h-3.5" /> Bước 1: Quét danh sách dự thảo
        </button>
        <button onClick={() => runMode("approve")} disabled={busy || selectedIds.length === 0} className="btn-primary">
          <Send className="w-3.5 h-3.5" /> Bước 2: Xác nhận chuyển duyệt ({selectedIds.length} mục)
        </button>
      </div>

      <div className="flex gap-2">
        {Object.entries(runLogs).filter(([, file]) => file).map(([kind, file]) => (
          <button key={kind} className="btn-secondary" onClick={() => void api.invokeCommand("open_local_file", { path: file })}>Mở nhật ký {kind.toUpperCase()}</button>
        ))}
      </div>
      {candidates.length > 0 && (
        <section
          className="rounded-lg border overflow-hidden"
          style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
        >
          <div
            className="px-4 py-2 border-b text-xs flex items-center justify-between"
            style={{ backgroundColor: "var(--bg-subtle)", borderColor: "var(--border)" }}
          >
            <span>
              Tìm thấy <b>{candidates.length}</b> văn bản phù hợp — Đang chọn <b>{selectedIds.length}</b>
            </span>
            <button
              onClick={() =>
                setSelectedIds((cur) => (cur.length === candidates.length ? [] : candidates.map((c) => c.id)))
              }
              className="underline hover:opacity-80"
            >
              {selectedIds.length === candidates.length ? "Bỏ chọn tất cả" : "Chọn tất cả"}
            </button>
          </div>
          <div className="max-h-72 overflow-y-auto">
            <table className="w-full text-xs text-left tabular-nums">
              <thead
                className="sticky top-0 border-b"
                style={{ backgroundColor: "var(--bg-canvas)", borderColor: "var(--border)", color: "var(--text-secondary)" }}
              >
                <tr>
                  <th className="p-2.5">Chọn</th>
                  <th className="p-2.5">Mã VB</th>
                  <th className="p-2.5">Trích yếu</th>
                  <th className="p-2.5">Trạng thái</th>
                  <th className="p-2.5">Ngày tạo</th>
                </tr>
              </thead>
              <tbody className="divide-y" style={{ borderColor: "var(--border)" }}>
                {candidates.map((c) => (
                  <tr key={c.id}>
                    <td className="p-2.5">
                      <input
                        type="checkbox"
                        checked={selectedIds.includes(c.id)}
                        onChange={(e) =>
                          setSelectedIds((prev) =>
                            e.target.checked ? [...prev, c.id] : prev.filter((id) => id !== c.id),
                          )
                        }
                      />
                    </td>
                    <td className="p-2.5 font-mono">{c.id}</td>
                    <td className="p-2.5">{c.title}</td>
                    <td className="p-2.5">{c.status}</td>
                    <td className="p-2.5" style={{ color: "var(--text-secondary)" }}>
                      {c.createDate || ""}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}

function parseNumberSpec(raw: string): number[] {
  const out = new Set<number>();
  for (const part of raw.split(/[,;\s]+/)) {
    const t = part.trim();
    if (!t) continue;
    const range = t.match(/^(\d+)-(\d+)$/);
    if (range) {
      const a = Number(range[1]);
      const b = Number(range[2]);
      for (let n = a; n <= b && n - a <= 5000; n += 1) out.add(n);
    } else if (/^\d+$/.test(t)) {
      out.add(Number(t));
    }
  }
  return [...out];
}

export function HpnetDownloadView({ workspace, onLog, onHandoff }: Stage3Props) {
  const [outDir, setOutDir] = useState(workspace.signed_pdf_dir || workspace.work_dir || "");
  const [communeCode, setCommuneCode] = useState(workspace.commune_code || "");

  useEffect(() => {
    if (!communeCode.trim() && workspace.commune_code) setCommuneCode(workspace.commune_code);
    if (!outDir.trim() && (workspace.signed_pdf_dir || workspace.work_dir)) {
      setOutDir(workspace.signed_pdf_dir || workspace.work_dir);
    }
  }, [workspace.commune_code, workspace.signed_pdf_dir, workspace.work_dir, communeCode, outDir]);
  const [scope, setScope] = useState<"filtered" | "all_visible">("filtered");
  const [readFilter, setReadFilter] = useState<"all" | "unread" | "read">("all");
  const [fileNameMode, setFileNameMode] = useState<"legacy" | "suffix">("legacy");
  const [allowMissingCode, setAllowMissingCode] = useState(true);
  const [fileSuffixes, setFileSuffixes] = useState(".signed, .ldsigned");
  const [allowedTitles, setAllowedTitles] = useState("");
  const [numbersText, setNumbersText] = useState("");
  const [docSymbols, setDocSymbols] = useState("");
  const [dateMode, setDateMode] = useState<"none" | "exact" | "range">("none");
  const [exactDate, setExactDate] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [folderMode, setFolderMode] = useState<"single" | "by_title" | "custom">("single");
  const [customTitleRules, setCustomTitleRules] = useState<Array<{ keyword: string; dir: string }>>([]);
  const [splitEnabled, setSplitEnabled] = useState(false);
  const [splitLimit, setSplitLimit] = useState(100);
  const [overwrite, setOverwrite] = useState(false);
  const [lastDownload, setLastDownload] = useState<{ outputDir: string; csvLogPath?: string; auditCsvPath?: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const runDownload = async () => {
    setBusy(true);
    try {
      const titles = allowedTitles.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
      const syms = docSymbols.split(/[,;\r\n]+/).map((s) => s.trim()).filter(Boolean);
      const customTitleFolders: Record<string, string> = {};
      for (const r of customTitleRules) {
        if (r.keyword.trim() && r.dir.trim()) {
          customTitleFolders[r.keyword.trim()] = r.dir.trim();
        }
      }
      const res = await api.invokeCommand<{
        totalMatched: number;
        downloaded: number;
        existed: number;
        outputDir: string;
        csvLogPath?: string;
        auditCsvPath?: string;
      }>("run_hpnet_download", {
        browserId: workspace.selected_browser_id,
        customBrowserPath: workspace.custom_browser_path || null,
        params: {
          outputDir: outDir,
          communeCode,
          scope,
          readFilter,
          fileNameMode,
          allowMissingCommuneCode: allowMissingCode,
          fileSuffixes: fileSuffixes.split(/[,;\s]+/).filter(Boolean),
          titleFilter: titles[0] || "",
          allowedTitles: titles,
          numbers: parseNumberSpec(numbersText),
          documentSymbols: syms,
          dateMode,
          exactDate,
          startDate,
          endDate,
          folderMode,
          customTitleFolders,
          splitFolderEnabled: splitEnabled,
          splitFolderLimit: splitLimit,
          overwrite,
        },
      });
      setLastDownload({ outputDir: res.outputDir, csvLogPath: res.csvLogPath, auditCsvPath: res.auditCsvPath });
      onLog(
        "hpnet_download",
        "info",
        `Đã tải ${res.downloaded} tệp PDF (trùng sẵn: ${res.existed}, khớp ${res.totalMatched} văn bản) về ${res.outputDir}`,
      );
    } catch (e) {
      onLog("hpnet_download", "error", String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5 max-w-5xl">
      <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b" style={{ borderColor: "var(--border)" }}>
        <div>
          <h2 className="text-lg font-bold tracking-tight" style={{ color: "var(--text-primary)" }}>
            HPNet — PDF Downloader
          </h2>
          <p className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
            Lọc văn bản đi theo trích yếu, số thông báo (kể cả dải số), ký hiệu, ngày ban hành, trạng thái chưa xem và hậu tố chữ ký.
          </p>
        </div>
        <button onClick={() => onHandoff("pdf_cleaner", { signed_pdf_dir: outDir })} className="btn-secondary">
          Sang Làm sạch PDF <ArrowRight className="w-3.5 h-3.5" />
        </button>
      </div>

      <ToolProfileBar
        toolKey="hpnet_download"
        getCurrentState={() => ({
          outDir,
          communeCode,
          scope,
          readFilter,
          fileNameMode,
          allowMissingCode,
          fileSuffixes,
          allowedTitles,
          numbersText,
          docSymbols,
          dateMode,
          exactDate,
          startDate,
          endDate,
          folderMode,
          customTitleRules,
          splitEnabled,
          splitLimit,
          overwrite,
        })}
        onApplyProfile={(p) => {
          if (typeof p.outDir === "string") setOutDir(p.outDir);
          if (typeof p.communeCode === "string") setCommuneCode(p.communeCode);
          if (p.scope === "filtered" || p.scope === "all_visible") setScope(p.scope);
          if (p.readFilter === "all" || p.readFilter === "unread" || p.readFilter === "read") setReadFilter(p.readFilter);
          if (p.fileNameMode === "legacy" || p.fileNameMode === "suffix") setFileNameMode(p.fileNameMode);
          if (typeof p.allowMissingCode === "boolean") setAllowMissingCode(p.allowMissingCode);
          if (typeof p.fileSuffixes === "string") setFileSuffixes(p.fileSuffixes);
          if (typeof p.allowedTitles === "string") setAllowedTitles(p.allowedTitles);
          if (typeof p.numbersText === "string") setNumbersText(p.numbersText);
          if (typeof p.docSymbols === "string") setDocSymbols(p.docSymbols);
          if (p.dateMode === "none" || p.dateMode === "exact" || p.dateMode === "range") setDateMode(p.dateMode);
          if (typeof p.exactDate === "string") setExactDate(p.exactDate);
          if (typeof p.startDate === "string") setStartDate(p.startDate);
          if (typeof p.endDate === "string") setEndDate(p.endDate);
          if (p.folderMode === "single" || p.folderMode === "by_title" || p.folderMode === "custom") setFolderMode(p.folderMode);
          if (Array.isArray(p.customTitleRules)) setCustomTitleRules(p.customTitleRules as Array<{ keyword: string; dir: string }>);
          if (typeof p.splitEnabled === "boolean") setSplitEnabled(p.splitEnabled);
          if (typeof p.splitLimit === "number") setSplitLimit(p.splitLimit);
          if (typeof p.overwrite === "boolean") setOverwrite(p.overwrite);
        }}
        onLog={onLog}
      />

      <section
        className="rounded-lg border p-4 space-y-4"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div className="md:col-span-2">
            <label className="field-label">Thư mục lưu PDF tải về</label>
            <div className="flex gap-2">
              <input value={outDir} onChange={(e) => setOutDir(e.target.value)} className="field-input flex-1 text-xs" />
              <button
                onClick={async () => {
                  const d = await pickFolder("Thư mục lưu PDF");
                  if (d) setOutDir(d);
                }}
                className="btn-secondary shrink-0"
              >
                Chọn thư mục
              </button>
            </div>
          </div>
          <div>
            <label className="field-label">Mã xã / ĐVHC (5 chữ số)</label>
            <input
              value={communeCode}
              onChange={(e) => setCommuneCode(e.target.value)}
              placeholder="Ví dụ: 10930"
              className="field-input tabular-nums text-xs"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div>
            <label className="field-label">Phạm vi lọc văn bản</label>
            <select
              value={scope}
              onChange={(e) => setScope(e.target.value as "filtered" | "all_visible")}
              className="field-input text-xs"
            >
              <option value="filtered">Theo điều kiện lọc bên dưới</option>
              <option value="all_visible">Tất cả văn bản đi đang thấy</option>
            </select>
          </div>
          <div>
            <label className="field-label">Trạng thái đã xem</label>
            <select
              value={readFilter}
              onChange={(e) => setReadFilter(e.target.value as "all" | "unread" | "read")}
              disabled={scope === "all_visible"}
              className="field-input text-xs"
            >
              <option value="all">Tất cả</option>
              <option value="unread">Chỉ văn bản chưa xem (chữ đậm)</option>
              <option value="read">Chỉ văn bản đã xem</option>
            </select>
          </div>
          <div>
            <label className="field-label">Quy tắc tên tệp PDF tải</label>
            <select
              value={fileNameMode}
              onChange={(e) => setFileNameMode(e.target.value as "legacy" | "suffix")}
              className="field-input text-xs"
            >
              <option value="legacy">Mẫu CHUACOGIAY / CHUACAPGIAY</option>
              <option value="suffix">Lọc theo hậu tố (.signed / .ldsigned)</option>
            </select>
          </div>
        </div>

        {fileNameMode === "suffix" ? (
          <div>
            <label className="field-label">Hậu tố hợp lệ (ngăn cách bằng dấu phẩy)</label>
            <input
              value={fileSuffixes}
              onChange={(e) => setFileSuffixes(e.target.value)}
              placeholder=".signed, .ldsigned, .lsigned"
              className="field-input font-mono text-xs"
            />
          </div>
        ) : (
          <label className="flex items-center gap-2 text-xs cursor-pointer" style={{ color: "var(--text-primary)" }}>
            <input type="checkbox" checked={allowMissingCode} onChange={(e) => setAllowMissingCode(e.target.checked)} />
            Cho phép tải cả tệp chuẩn chưa gắn mã xã 5 chữ số
          </label>
        )}

        {scope === "filtered" && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 border-t" style={{ borderColor: "var(--border)" }}>
            <div className="md:col-span-2">
              <label className="field-label">Lọc theo trích yếu (tùy chọn — mỗi dòng một cụm)</label>
              <textarea
                rows={2}
                value={allowedTitles}
                onChange={(e) => setAllowedTitles(e.target.value)}
                placeholder="Để trống để không lọc theo trích yếu"
                className="field-input text-xs"
              />
            </div>
            <div>
              <label className="field-label">Số thông báo (hỗ trợ dải: 100, 105-120)</label>
              <input
                value={numbersText}
                onChange={(e) => setNumbersText(e.target.value)}
                placeholder="100, 105-120"
                className="field-input tabular-nums text-xs"
              />
            </div>
            <div>
              <label className="field-label">Ký hiệu văn bản (cách nhau dấu phẩy)</label>
              <input
                value={docSymbols}
                onChange={(e) => setDocSymbols(e.target.value)}
                placeholder="TB-UBND, CV-UBND"
                className="field-input text-xs"
              />
            </div>
            <div>
              <label className="field-label">Lọc ngày văn bản</label>
              <select
                value={dateMode}
                onChange={(e) => setDateMode(e.target.value as "none" | "exact" | "range")}
                className="field-input text-xs"
              >
                <option value="none">Không lọc ngày</option>
                <option value="exact">Đúng một ngày (dd/MM/yyyy)</option>
                <option value="range">Khoảng Từ ngày — Đến ngày</option>
              </select>
            </div>
            {dateMode === "exact" && (
              <div>
                <label className="field-label">Ngày văn bản (dd/MM/yyyy)</label>
                <input value={exactDate} onChange={(e) => setExactDate(e.target.value)} placeholder="15/08/2026" className="field-input tabular-nums text-xs" />
              </div>
            )}
            {dateMode === "range" && (
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="field-label">Từ ngày</label>
                  <input value={startDate} onChange={(e) => setStartDate(e.target.value)} placeholder="01/08/2026" className="field-input tabular-nums text-xs" />
                </div>
                <div>
                  <label className="field-label">Đến ngày</label>
                  <input value={endDate} onChange={(e) => setEndDate(e.target.value)} placeholder="31/08/2026" className="field-input tabular-nums text-xs" />
                </div>
              </div>
            )}
          </div>
        )}

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 pt-2 border-t items-end" style={{ borderColor: "var(--border)" }}>
          <div>
            <label className="field-label inline-flex items-center">
              Cách sắp xếp thư mục
              <FieldHelp label="Cách sắp xếp thư mục" tip={FIELD_HELP.dlFolderMode} />
            </label>
            <select
              value={folderMode}
              onChange={(e) => setFolderMode(e.target.value as "single" | "by_title" | "custom")}
              className="field-input text-xs"
            >
              <option value="single">Lưu chung trong 1 thư mục</option>
              <option value="by_title">Tạo thư mục con theo Trích yếu</option>
              <option value="custom">Gán thư mục riêng theo từng trích yếu</option>
            </select>
          </div>
          <label className="flex items-center gap-2 text-xs pb-2 cursor-pointer" style={{ color: "var(--text-primary)" }}>
            <input type="checkbox" checked={splitEnabled} onChange={(e) => setSplitEnabled(e.target.checked)} />
            Chia nhỏ thư mục con mỗi
            <input
              type="number"
              min={10}
              value={splitLimit}
              disabled={!splitEnabled}
              onChange={(e) => setSplitLimit(Math.max(10, Number(e.target.value) || 100))}
              className="field-input !w-16 !py-1 tabular-nums text-xs"
            />
            tệp
            <FieldHelp label="Chia nhỏ thư mục con" tip={FIELD_HELP.dlSplitLimit} />
          </label>
          <label className="flex items-center gap-2 text-xs pb-2 cursor-pointer" style={{ color: "var(--text-primary)" }}>
            <input type="checkbox" checked={overwrite} onChange={(e) => setOverwrite(e.target.checked)} />
            Ghi đè nếu tệp đã tồn tại
          </label>
        </div>

        {folderMode === "custom" && (
          <div className="rounded-md border p-3 space-y-2" style={{ backgroundColor: "var(--bg-canvas)", borderColor: "var(--border)" }}>
            <div className="flex items-center justify-between text-xs">
              <span style={{ color: "var(--text-secondary)" }}>Gán thư mục riêng cho từng cụm từ trong Trích yếu:</span>
              <button
                onClick={() => setCustomTitleRules((r) => [...r, { keyword: "", dir: "" }])}
                className="btn-secondary !py-1 text-xs"
              >
                <Plus className="w-3 h-3" /> Thêm quy tắc
              </button>
            </div>
            {customTitleRules.map((rule, idx) => (
              <div key={idx} className="grid grid-cols-12 gap-2 items-center">
                <input
                  value={rule.keyword}
                  onChange={(e) =>
                    setCustomTitleRules((prev) => prev.map((it, i) => (i === idx ? { ...it, keyword: e.target.value } : it)))
                  }
                  placeholder="Cụm từ trích yếu (VD: Mao Điền)"
                  className="field-input col-span-5 text-xs"
                />
                <input
                  value={rule.dir}
                  onChange={(e) =>
                    setCustomTitleRules((prev) => prev.map((it, i) => (i === idx ? { ...it, dir: e.target.value } : it)))
                  }
                  placeholder="Thư mục lưu riêng..."
                  className="field-input col-span-5 text-xs"
                />
                <button
                  onClick={async () => {
                    const d = await pickFolder("Chọn thư mục riêng cho trích yếu");
                    if (d) setCustomTitleRules((prev) => prev.map((it, i) => (i === idx ? { ...it, dir: d } : it)));
                  }}
                  className="btn-secondary col-span-1 !px-2 text-xs"
                >
                  Chọn
                </button>
                <button
                  onClick={() => setCustomTitleRules((prev) => prev.filter((_, i) => i !== idx))}
                  className="col-span-1 flex justify-center hover:opacity-80"
                  style={{ color: "var(--err)" }}
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
          </div>
        )}
      </section>

      <div className="flex flex-wrap gap-2">
        <button
          onClick={runDownload}
          disabled={busy || !outDir || (fileNameMode === "legacy" && !/^\d{5}$/.test(communeCode.trim()))}
          className="btn-primary"
        >
          <Download className="w-3.5 h-3.5" /> Tải PDF từ HPNet
        </button>
      </div>

      {lastDownload && (
        <div
          className="rounded-lg border px-3.5 py-2.5 text-xs flex flex-wrap items-center gap-2.5"
          style={{ backgroundColor: "var(--ok-soft)", borderColor: "var(--ok)", color: "var(--text-primary)" }}
        >
          <span>Đã tải xong về {lastDownload.outputDir}</span>
          <button
            onClick={() => void api.invokeCommand("open_local_file", { path: lastDownload.outputDir })}
            className="btn-secondary !py-1 text-xs"
          >
            <ExternalLink className="w-3.5 h-3.5" /> Mở thư mục
          </button>
          {lastDownload.csvLogPath && (
            <button
              onClick={() => void api.invokeCommand("open_local_file", { path: lastDownload.csvLogPath })}
              className="btn-secondary !py-1 text-xs"
            >
              Mở Nhật ký tải CSV
            </button>
          )}
          {lastDownload.auditCsvPath && (
            <button
              onClick={() => void api.invokeCommand("open_local_file", { path: lastDownload.auditCsvPath })}
              className="btn-secondary !py-1 text-xs"
            >
              Mở Đối soát toàn bộ CSV
            </button>
          )}
          <button
            onClick={() => onHandoff("pdf_cleaner", { signed_pdf_dir: lastDownload.outputDir })}
            className="btn-secondary !py-1 text-xs"
          >
            Chuyển sang Làm sạch PDF <ArrowRight className="w-3 h-3" />
          </button>
        </div>
      )}
    </div>
  );
}
