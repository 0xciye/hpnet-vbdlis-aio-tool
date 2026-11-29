import { ArrowRight, CheckCircle2, Download, ExternalLink, FolderOpen, Search, Shield, Sparkles } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api, pickFile, pickFolder, pickSaveFile } from "../api";
import { ColumnSelect, ExcelSourceBar } from "../components/ExcelSourceBar";
import { FieldHelp } from "../components/FieldHelp";
import { SelectMenu } from "../components/SelectMenu";
import { FIELD_HELP } from "../lib/fieldHelpTexts";
import type { BrowserInfo, HeaderColumn, HelpDoc, PdfCleanScanResult, ToolId, ValidationSummary, WorkspaceState } from "../types";

interface Stage4Props {
  workspace: WorkspaceState;
  onUpdateWorkspace?: (patch: Partial<WorkspaceState>) => Promise<void>;
  onLog: (tool: string, level: "info" | "warn" | "error", msg: string) => void;
  onHandoff: (nextTool: ToolId, patch?: Partial<WorkspaceState>) => void;
}

export function PdfCleanerView({ workspace, onLog, onHandoff }: Stage4Props) {
  const [folder, setFolder] = useState(workspace.signed_pdf_dir || workspace.work_dir);
  const [targetMode, setTargetMode] = useState<"all" | "pairs" | "orphan_signed">("all");
  const [deleteSuffix, setDeleteSuffix] = useState(".pdf");
  const [signedSuffix, setSignedSuffix] = useState(".signed.pdf, .ldsigned.pdf, .lsigned.pdf");
  const [recursive, setRecursive] = useState(false);
  const [validateSig, setValidateSig] = useState(true);
  const [recycleBin, setRecycleBin] = useState(true);
  const [scan, setScan] = useState<PdfCleanScanResult | null>(null);
  const [busy, setBusy] = useState(false);

  const runScan = async () => {
    setBusy(true);
    try {
      const res = await api.invokeCommand<PdfCleanScanResult>("scan_pdf_cleaner_cmd", {
        config: {
          folder_path: folder,
          recursive,
          validate_signatures: validateSig,
          delete_suffix: deleteSuffix,
          signed_suffix: signedSuffix,
          target_mode: targetMode,
          use_recycle_bin: recycleBin,
        },
      });
      setScan(res);
      onLog(
        "pdf_cleaner",
        "info",
        `Đã quét PDF: ${res.ready_count} tệp sẵn sàng, ${res.warning_count} cảnh báo, ${res.skipped_count} bỏ qua.`,
      );
    } catch (e) {
      onLog("pdf_cleaner", "error", String(e));
    } finally {
      setBusy(false);
    }
  };

  const togglePlan = (id: number) => {
    setScan((prev) =>
      prev
        ? {
            ...prev,
            plans: prev.plans.map((p) => (p.id === id ? { ...p, selected: !p.selected } : p)),
          }
        : null,
    );
  };

  const selectedCount = scan ? scan.plans.filter((p) => p.selected).length : 0;

  const execClean = async () => {
    if (!scan) return;
    setBusy(true);
    try {
      const res = await api.invokeCommand<{ completed: number; skipped: number; errors: string[] }>(
        "execute_pdf_cleaner_cmd",
        {
          plans: scan.plans,
          useRecycleBin: recycleBin,
        },
      );
      onLog("pdf_cleaner", "info", `Hoàn tất: ${res.completed} tệp đã xử lý, ${res.skipped} bỏ qua.`);
      onHandoff("vbdlis_validation", { signed_pdf_dir: folder });
    } catch (e) {
      onLog("pdf_cleaner", "error", String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5 max-w-6xl">
      <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b" style={{ borderColor: "var(--border)" }}>
        <div>
          <h2 className="text-lg font-bold tracking-tight" style={{ color: "var(--text-primary)" }}>
            Làm sạch tệp PDF đã ký
          </h2>
          <p className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
            Xác minh chữ ký số nhúng trong tệp PDF, loại bỏ bản chưa ký (đưa vào Thùng rác hoặc xóa) và chuẩn hóa hậu tố tên tệp.
          </p>
        </div>
        <button onClick={() => onHandoff("vbdlis_validation", { signed_pdf_dir: folder })} className="btn-secondary">
          Sang Đối soát VBDLIS <ArrowRight className="w-3.5 h-3.5" />
        </button>
      </div>

      <section
        className="rounded-lg border p-4 space-y-3"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        <div>
          <label className="field-label">Thư mục chứa tệp PDF</label>
          <div className="flex gap-2">
            <input
              value={folder}
              onChange={(e) => setFolder(e.target.value)}
              placeholder="Chọn thư mục chứa tệp PDF..."
              className="field-input flex-1 text-xs"
            />
            <button
              onClick={async () => {
                const d = await pickFolder("Thư mục PDF");
                if (d) setFolder(d);
              }}
              className="btn-secondary shrink-0"
            >
              Chọn thư mục
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div>
            <label className="field-label inline-flex items-center">
              Chế độ xử lý
              <FieldHelp label="Chế độ xử lý" tip={FIELD_HELP.cleanerTargetMode} />
            </label>
            <select
              value={targetMode}
              onChange={(e) => setTargetMode(e.target.value as "all" | "pairs" | "orphan_signed")}
              className="field-input text-xs"
            >
              <option value="all">Tất cả (cặp đã ký/chưa ký + file ký lẻ)</option>
              <option value="pairs">Chỉ xử lý khi có đủ cặp file ký & chưa ký</option>
              <option value="orphan_signed">Chỉ đổi tên các file ký lẻ</option>
            </select>
          </div>
          <div>
            <label className="field-label inline-flex items-center">
              Hậu tố tệp cũ cần xóa
              <FieldHelp label="Hậu tố tệp cũ cần xóa" tip={FIELD_HELP.cleanerSuffixes} />
            </label>
            <input value={deleteSuffix} onChange={(e) => setDeleteSuffix(e.target.value)} className="field-input font-mono text-xs" />
          </div>
          <div>
            <label className="field-label inline-flex items-center">
              Hậu tố tệp đã ký
              <FieldHelp label="Hậu tố tệp đã ký" tip={FIELD_HELP.cleanerSuffixes} />
            </label>
            <input value={signedSuffix} onChange={(e) => setSignedSuffix(e.target.value)} className="field-input font-mono text-xs" />
          </div>
        </div>

        <div className="flex flex-wrap gap-5 items-center text-xs pt-1" style={{ color: "var(--text-primary)" }}>
          <label className="flex items-center gap-1.5 cursor-pointer">
            <input type="checkbox" checked={recursive} onChange={(e) => setRecursive(e.target.checked)} />
            Quét cả thư mục con
          </label>
          <label className="flex items-center gap-1.5 cursor-pointer">
            <input type="checkbox" checked={validateSig} onChange={(e) => setValidateSig(e.target.checked)} />
            Xác minh chữ ký số nhúng
          </label>
          <label className="flex items-center gap-1.5 cursor-pointer">
            <input type="checkbox" checked={recycleBin} onChange={(e) => setRecycleBin(e.target.checked)} />
            Đưa bản cũ vào Thùng rác Windows (an toàn)
          </label>
        </div>
      </section>

      <div className="flex flex-wrap gap-2">
        <button onClick={runScan} disabled={busy || !folder} className="btn-secondary">
          <Search className="w-3.5 h-3.5" /> Quét thư mục PDF
        </button>
        {scan && (
          <>
            <button
              onClick={async () => {
                const out = await pickSaveFile("Xuất nhật ký kế hoạch PDF (CSV)", "BaoCao_LamSachPDF.csv", ["csv"]);
                if (!out) return;
                try {
                  const p = await api.invokeCommand<string>("export_pdf_cleaner_csv_cmd", { plans: scan.plans, outputPath: out });
                  onLog("pdf_cleaner", "info", `Đã xuất báo cáo CSV tại ${p}`);
                } catch (e) {
                  onLog("pdf_cleaner", "error", String(e));
                }
              }}
              disabled={busy}
              className="btn-secondary"
            >
              <Download className="w-3.5 h-3.5" /> Xuất báo cáo CSV
            </button>
            <button onClick={execClean} disabled={busy || selectedCount === 0} className="btn-primary">
              <Sparkles className="w-3.5 h-3.5" /> Thực hiện làm sạch ({selectedCount} mục đã chọn)
            </button>
          </>
        )}
      </div>

      {scan && (
        <section
          className="rounded-lg border overflow-hidden"
          style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
        >
          <div className="max-h-72 overflow-y-auto">
            <table className="w-full text-xs text-left tabular-nums">
              <thead
                className="sticky top-0 border-b"
                style={{ backgroundColor: "var(--bg-canvas)", borderColor: "var(--border)", color: "var(--text-secondary)" }}
              >
                <tr>
                  <th className="p-2.5">Chọn</th>
                  <th className="p-2.5">Tệp đích</th>
                  <th className="p-2.5">Thao tác</th>
                  <th className="p-2.5">Trạng thái</th>
                  <th className="p-2.5">Chi tiết</th>
                </tr>
              </thead>
              <tbody className="divide-y" style={{ borderColor: "var(--border)" }}>
                {scan.plans.map((p) => (
                  <tr key={p.id}>
                    <td className="p-2.5">
                      <input type="checkbox" checked={p.selected} onChange={() => togglePlan(p.id)} />
                    </td>
                    <td className="p-2.5 font-medium font-mono">{p.target_path.split(/[\\/]/).pop()}</td>
                    <td className="p-2.5">{p.action}</td>
                    <td
                      className="p-2.5 font-semibold"
                      style={{ color: p.status === "READY" ? "var(--ok)" : p.status === "WARNING" ? "var(--warn)" : "var(--text-secondary)" }}
                    >
                      {p.status}
                    </td>
                    <td className="p-2.5" style={{ color: "var(--text-secondary)" }}>
                      {p.message}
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

export function VbdlisValidationView({ workspace, onUpdateWorkspace, onLog }: Stage4Props) {
  const [uploadExcel, setUploadExcel] = useState(workspace.vbdlis_upload_excel || "");
  const [uploadSheets, setUploadSheets] = useState<string[]>([]);
  const [uploadSheet, setUploadSheet] = useState("Sheet1");
  const [uploadHeader1, setUploadHeader1] = useState(4);
  const [uploadHeader2, setUploadHeader2] = useState<number>(0);
  const [uploadHeaders, setUploadHeaders] = useState<HeaderColumn[]>([]);

  const [uPerson, setUPerson] = useState("H");
  const [uRole, setURole] = useState("N");
  const [uSheet, setUSheet] = useState("T");
  const [uParcel, setUParcel] = useState("U");
  const [uCombined, setUCombined] = useState("AX");

  const [vbdlisOnly, setVbdlisOnly] = useState(false);
  const [srcHeaders, setSrcHeaders] = useState<HeaderColumn[]>([]);
  const [sOwner, setSOwner] = useState(workspace.source_mapping.person_name || "B");
  const [sSheet, setSSheet] = useState(workspace.source_mapping.sheet_number || "D");
  const [sParcel, setSParcel] = useState(workspace.source_mapping.parcel_number || "E");

  const [sharedFolder, setSharedFolder] = useState(true);
  const [docsDir, setDocsDir] = useState(workspace.signed_pdf_dir || workspace.work_dir);
  const [tbxnDir, setTbxnDir] = useState("");
  const [ddkDir, setDdkDir] = useState("");
  const [recursive, setRecursive] = useState(true);
  const [separateUnsigned, setSeparateUnsigned] = useState(true);
  const [exportStart, setExportStart] = useState("A");
  const [exportEnd, setExportEnd] = useState("AZ");
  const [exportPackage, setExportPackage] = useState(true);

  const [readinessFilter, setReadinessFilter] = useState<"ALL" | "READY_TO_UPLOAD" | "NEED_SIGNATURE" | "MISSING_OR_INVALID">("ALL");
  const [summary, setSummary] = useState<ValidationSummary | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!uploadExcel.trim()) {
      setUploadSheets([]);
      setUploadHeaders([]);
      return;
    }
    api
      .listSheets(uploadExcel)
      .then((list) => {
        setUploadSheets(list);
        setUploadSheet((cur) => (list.includes(cur) ? cur : (list[0] ?? "Sheet1")));
      })
      .catch(() => {});
  }, [uploadExcel]);

  useEffect(() => {
    if (!uploadExcel.trim() || !uploadSheet.trim()) {
      setUploadHeaders([]);
      return;
    }
    api
      .getExcelHeaders(uploadExcel, uploadSheet, uploadHeader1, uploadHeader2 > 0 ? uploadHeader2 : null)
      .then(setUploadHeaders)
      .catch(() => {});
  }, [uploadExcel, uploadSheet, uploadHeader1, uploadHeader2]);

  const runValidation = async () => {
    const reportPath = await pickSaveFile("Lưu báo cáo đối soát VBDLIS", "BaoCao_DoiSoat_VBDLIS.xlsx", ["xlsx"]);
    if (!reportPath) return;
    setBusy(true);
    try {
      const res = await api.invokeCommand<ValidationSummary>("run_validation_cmd", {
        config: {
          upload_excel: uploadExcel,
          upload_sheet: uploadSheet,
          upload_header_row: uploadHeader1,
          upload_header_row_2: uploadHeader2 > 0 ? uploadHeader2 : null,
          upload_columns: { person: uPerson, role: uRole, sheet: uSheet, parcel: uParcel, combined: uCombined },
          source_excel: !vbdlisOnly && workspace.source_excel ? workspace.source_excel : null,
          source_sheet: !vbdlisOnly && workspace.sheet_name ? workspace.sheet_name : null,
          source_header_row: workspace.header_row || 1,
          source_columns: { owner: sOwner, sheet: sSheet, parcel: sParcel },
          docs_dir: docsDir,
          tbxn_dir: sharedFolder ? null : tbxnDir || null,
          ddk_dir: sharedFolder ? null : ddkDir || null,
          recursive,
          separate_unsigned: separateUnsigned,
          export_start: exportStart,
          export_end: exportEnd,
          export_package: exportPackage,
          validation_mode: !vbdlisOnly && workspace.source_excel ? "full" : "upload_only",
          output_report_path: reportPath,
        },
      });
      setSummary(res);
      onLog(
        "vbdlis_validation",
        "info",
        `Đối soát ${res.total_parcels} thửa: ${res.ready_to_upload} sẵn sàng upload, ${res.need_signature} chưa ký số, ${res.missing_or_invalid} thiếu/lỗi.`,
      );
    } catch (e) {
      onLog("vbdlis_validation", "error", String(e));
    } finally {
      setBusy(false);
    }
  };

  const filteredItems = useMemo(() => {
    if (!summary) return [];
    if (readinessFilter === "ALL") return summary.items;
    return summary.items.filter((i) => i.readiness === readinessFilter);
  }, [summary, readinessFilter]);

  const hasDocsInput = sharedFolder ? Boolean(docsDir.trim()) : Boolean(tbxnDir.trim() || ddkDir.trim());

  return (
    <div className="space-y-5 max-w-6xl">
      <div className="pb-4 border-b" style={{ borderColor: "var(--border)" }}>
        <h2 className="text-lg font-bold tracking-tight" style={{ color: "var(--text-primary)" }}>
          Đối soát dữ liệu upload VBDLIS & Chữ ký số PDF
        </h2>
        <p className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
          Đối chiếu chéo Excel nguồn, bảng chuẩn bị upload VBDLIS (hỗ trợ tiêu đề 2 tầng), thư mục TBXN/DDK chung hoặc tách riêng và xác minh toàn vẹn chữ ký số PKCS#7.
        </p>
      </div>

      <section
        className="rounded-lg border p-4 space-y-3"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        <div className="text-xs font-semibold" style={{ color: "var(--text-primary)" }}>
          1. Bảng Excel VBDLIS chuẩn bị upload
        </div>
        <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
          <div className="md:col-span-5">
            <label className="field-label">Tệp Excel VBDLIS</label>
            <div className="flex gap-2">
              <input value={uploadExcel} onChange={(e) => setUploadExcel(e.target.value)} className="field-input flex-1 text-xs" />
              <button
                onClick={async () => {
                  const f = await pickFile("Chọn Excel VBDLIS", ["xlsx", "xlsm"]);
                  if (f) setUploadExcel(f);
                }}
                className="btn-secondary shrink-0"
                aria-label="Chọn Excel VBDLIS"
              >
                <FolderOpen className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
          <div className="md:col-span-3">
            <label className="field-label">Sheet VBDLIS</label>
            <SelectMenu
              value={uploadSheets.includes(uploadSheet) ? uploadSheet : ""}
              onChange={setUploadSheet}
              options={uploadSheets.map((s) => ({ value: s, label: s }))}
              disabled={uploadSheets.length === 0}
              placeholder={uploadExcel.trim() ? "Đang đọc sheet..." : "Chưa nạp Excel..."}
              emptyText="Chưa có dữ liệu sheet"
              ariaLabel="Chọn sheet VBDLIS"
            />
          </div>
          <div className="md:col-span-2">
            <label className="field-label">Dòng tiêu đề 1</label>
            <input
              type="number"
              min={1}
              value={uploadHeader1}
              onChange={(e) => setUploadHeader1(Math.max(1, Number(e.target.value) || 4))}
              className="field-input tabular-nums text-xs"
            />
          </div>
          <div className="md:col-span-2">
            <label className="field-label">Tiêu đề tầng 2</label>
            <input
              type="number"
              min={0}
              value={uploadHeader2}
              onChange={(e) => setUploadHeader2(Math.max(0, Number(e.target.value) || 0))}
              className="field-input tabular-nums text-xs"
            />
          </div>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          <ColumnSelect label="Cột Họ tên (H)" value={uPerson} onChange={setUPerson} headers={uploadHeaders} />
          <ColumnSelect label="Cột Vai trò (N)" value={uRole} onChange={setURole} headers={uploadHeaders} />
          <ColumnSelect label="Cột Số tờ (T)" value={uSheet} onChange={setUSheet} headers={uploadHeaders} allowEmpty={false} />
          <ColumnSelect label="Cột Số thửa (U)" value={uParcel} onChange={setUParcel} headers={uploadHeaders} allowEmpty={false} />
          <ColumnSelect label="Cột Hồ sơ quét (AX)" value={uCombined} onChange={setUCombined} headers={uploadHeaders} />
        </div>
      </section>

      <section
        className="rounded-lg border p-4 space-y-3"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-semibold" style={{ color: "var(--text-primary)" }}>
            2. Đối chiếu Excel nguồn & Thư mục tệp PDF
          </span>
          <label className="flex items-center gap-2 text-xs cursor-pointer" style={{ color: "var(--text-primary)" }}>
            <input type="checkbox" checked={vbdlisOnly} onChange={(e) => setVbdlisOnly(e.target.checked)} />
            Chỉ kiểm tra Excel VBDLIS + PDF (bỏ qua Excel nguồn)
            <FieldHelp label="Chế độ đối soát" tip={FIELD_HELP.valMode} />
          </label>
        </div>

        {!vbdlisOnly && onUpdateWorkspace && (
          <div className="space-y-3">
            <ExcelSourceBar
              workspace={workspace}
              onUpdateWorkspace={onUpdateWorkspace}
              onHeadersLoaded={setSrcHeaders}
              onLog={onLog}
              toolId="vbdlis_validation"
            />
            <div className="grid grid-cols-3 gap-3">
              <ColumnSelect label="Cột Chủ hộ nguồn" value={sOwner} onChange={setSOwner} headers={srcHeaders} />
              <ColumnSelect label="Cột Số tờ nguồn" value={sSheet} onChange={setSSheet} headers={srcHeaders} allowEmpty={false} />
              <ColumnSelect label="Cột Số thửa nguồn" value={sParcel} onChange={setSParcel} headers={srcHeaders} allowEmpty={false} />
            </div>
          </div>
        )}

        <div className="flex flex-wrap items-center gap-5 text-xs pt-1" style={{ color: "var(--text-primary)" }}>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={sharedFolder} onChange={(e) => setSharedFolder(e.target.checked)} />
            TBXN & DDK nằm chung 1 thư mục
            <FieldHelp label="Thư mục dùng chung" tip={FIELD_HELP.valSharedFolder} />
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={recursive} onChange={(e) => setRecursive(e.target.checked)} />
            Quét cả thư mục con
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={separateUnsigned} onChange={(e) => setSeparateUnsigned(e.target.checked)} />
            Tách riêng sheet "Cần ký số"
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={exportPackage} onChange={(e) => setExportPackage(e.target.checked)} />
            Tự tách bộ file Excel VBDLIS & copy PDF vào DOCUMENT_ACTIONS
          </label>
        </div>

        {exportPackage && (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-1">
            <ColumnSelect
              label="Xuất giữ nguyên từ cột"
              value={exportStart}
              onChange={setExportStart}
              headers={uploadHeaders}
              allowEmpty={false}
              help={FIELD_HELP.valExportRange}
            />
            <ColumnSelect
              label="Đến cột"
              value={exportEnd}
              onChange={setExportEnd}
              headers={uploadHeaders}
              allowEmpty={false}
            />
          </div>
        )}

        {sharedFolder ? (
          <div>
            <label className="field-label">Thư mục chứa tệp PDF TBXN & DDK đã ký</label>
            <div className="flex gap-2">
              <input value={docsDir} onChange={(e) => setDocsDir(e.target.value)} className="field-input flex-1 text-xs" />
              <button
                onClick={async () => {
                  const d = await pickFolder("Thư mục PDF");
                  if (d) setDocsDir(d);
                }}
                className="btn-secondary shrink-0"
              >
                Chọn thư mục
              </button>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="field-label">Thư mục PDF TBXN</label>
              <div className="flex gap-2">
                <input value={tbxnDir} onChange={(e) => setTbxnDir(e.target.value)} className="field-input flex-1 text-xs" />
                <button
                  onClick={async () => {
                    const d = await pickFolder("Thư mục PDF TBXN");
                    if (d) setTbxnDir(d);
                  }}
                  className="btn-secondary shrink-0"
                >
                  Chọn
                </button>
              </div>
            </div>
            <div>
              <label className="field-label">Thư mục PDF DDK</label>
              <div className="flex gap-2">
                <input value={ddkDir} onChange={(e) => setDdkDir(e.target.value)} className="field-input flex-1 text-xs" />
                <button
                  onClick={async () => {
                    const d = await pickFolder("Thư mục PDF DDK");
                    if (d) setDdkDir(d);
                  }}
                  className="btn-secondary shrink-0"
                >
                  Chọn
                </button>
              </div>
            </div>
          </div>
        )}
      </section>

      <div className="flex flex-wrap gap-2">
        <button onClick={runValidation} disabled={busy || !uploadExcel || !hasDocsInput} className="btn-primary">
          <CheckCircle2 className="w-3.5 h-3.5" /> Chạy đối soát và xuất bộ kết quả
        </button>
        {summary?.report_path && (
          <button
            onClick={() => void api.invokeCommand("open_local_file", { path: summary.report_path })}
            className="btn-secondary"
          >
            <ExternalLink className="w-3.5 h-3.5" /> Báo cáo tổng hợp
          </button>
        )}
        {summary?.package_dir && (
          <button
            onClick={() => void api.invokeCommand("open_local_file", { path: summary.package_dir })}
            className="btn-secondary"
          >
            <FolderOpen className="w-3.5 h-3.5" /> Mở thư mục bộ kết quả
          </button>
        )}
        {summary?.ready_excel && (
          <button
            onClick={() => void api.invokeCommand("open_local_file", { path: summary.ready_excel })}
            className="btn-secondary"
          >
            Mở VBDLIS_READY_TO_UPLOAD
          </button>
        )}
        {summary?.need_signature_excel && (
          <button
            onClick={() => void api.invokeCommand("open_local_file", { path: summary.need_signature_excel })}
            className="btn-secondary"
          >
            Mở VBDLIS_NEED_SIGNATURE
          </button>
        )}
        {summary?.document_actions_dir && (
          <button
            onClick={() => void api.invokeCommand("open_local_file", { path: summary.document_actions_dir })}
            className="btn-secondary"
          >
            Mở DOCUMENT_ACTIONS
          </button>
        )}
      </div>

      {summary && (
        <section
          className="rounded-lg border overflow-hidden"
          style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
        >
          <div
            className="px-4 py-2.5 border-b text-xs flex flex-wrap items-center justify-between gap-3 tabular-nums"
            style={{ backgroundColor: "var(--bg-subtle)", borderColor: "var(--border)" }}
          >
            <div className="flex flex-wrap gap-4">
              <button onClick={() => setReadinessFilter("ALL")} className={readinessFilter === "ALL" ? "font-bold underline" : ""}>
                Tất cả ({summary.total_parcels})
              </button>
              <button
                onClick={() => setReadinessFilter("READY_TO_UPLOAD")}
                className={readinessFilter === "READY_TO_UPLOAD" ? "font-bold underline" : ""}
                style={{ color: "var(--ok)" }}
              >
                Sẵn sàng upload ({summary.ready_to_upload ?? summary.valid_parcels})
              </button>
              <button
                onClick={() => setReadinessFilter("NEED_SIGNATURE")}
                className={readinessFilter === "NEED_SIGNATURE" ? "font-bold underline" : ""}
                style={{ color: "var(--warn)" }}
              >
                Chưa ký số ({summary.need_signature ?? 0})
              </button>
              <button
                onClick={() => setReadinessFilter("MISSING_OR_INVALID")}
                className={readinessFilter === "MISSING_OR_INVALID" ? "font-bold underline" : ""}
                style={{ color: "var(--err)" }}
              >
                Thiếu / Lỗi ({summary.missing_or_invalid ?? summary.issue_parcels})
              </button>
            </div>
          </div>
          <div className="max-h-72 overflow-y-auto">
            <table className="w-full text-xs text-left tabular-nums">
              <thead
                className="sticky top-0 border-b"
                style={{ backgroundColor: "var(--bg-canvas)", borderColor: "var(--border)", color: "var(--text-secondary)" }}
              >
                <tr>
                  <th className="p-2.5">Tờ / Thửa</th>
                  <th className="p-2.5">Chủ sử dụng</th>
                  <th className="p-2.5">Phân loại</th>
                  <th className="p-2.5">Mô tả & Hướng xử lý</th>
                </tr>
              </thead>
              <tbody className="divide-y" style={{ borderColor: "var(--border)" }}>
                {filteredItems.map((it, idx) => (
                  <tr key={idx}>
                    <td className="p-2.5">
                      {it.sheet}/{it.parcel}
                    </td>
                    <td className="p-2.5 font-medium">{it.owner}</td>
                    <td
                      className="p-2.5 font-semibold"
                      style={{
                        color:
                          it.readiness === "READY_TO_UPLOAD"
                            ? "var(--ok)"
                            : it.readiness === "NEED_SIGNATURE"
                              ? "var(--warn)"
                              : "var(--err)",
                      }}
                    >
                      {it.readiness === "READY_TO_UPLOAD"
                        ? "Sẵn sàng upload"
                        : it.readiness === "NEED_SIGNATURE"
                          ? "Cần ký số"
                          : "Thiếu / Lỗi"}
                    </td>
                    <td className="p-2.5">
                      <div>{it.description}</div>
                      <div className="text-[11px] mt-0.5" style={{ color: "var(--text-secondary)" }}>
                        {it.recommendation}
                      </div>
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

export function BrowsersSecurityView({
  workspace,
  browsers,
  onSaveWorkspace,
  onRefreshBrowsers,
}: {
  workspace: WorkspaceState;
  browsers: BrowserInfo[];
  onSaveWorkspace: (next: WorkspaceState) => Promise<void>;
  onRefreshBrowsers: () => void;
}) {
  const [customPath, setCustomPath] = useState(workspace.custom_browser_path);

  return (
    <div className="space-y-5 max-w-4xl">
      <div className="pb-4 border-b" style={{ borderColor: "var(--border)" }}>
        <h2 className="text-lg font-bold tracking-tight" style={{ color: "var(--text-primary)" }}>
          Trình duyệt HPNet & An toàn dữ liệu
        </h2>
        <p className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
          Tự động phát hiện các trình duyệt cài sẵn trên máy hoặc chọn đường dẫn riêng; mỗi tác vụ luôn mở cửa sổ trình duyệt trắng mới và không lưu phiên VNeID.
        </p>
      </div>

      <section
        className="rounded-lg border p-4 space-y-2.5"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        <label className="field-label">Đường dẫn trình duyệt tùy chọn (.exe)</label>
        <div className="flex gap-2">
          <input
            value={customPath}
            onChange={(e) => setCustomPath(e.target.value)}
            placeholder="C:\...\browser.exe"
            className="field-input flex-1 font-mono"
          />
          <button
            onClick={async () => {
              const f = await pickFile("Chọn tệp chạy trình duyệt (.exe)", ["exe"]);
              if (f) {
                setCustomPath(f);
                await onSaveWorkspace({ ...workspace, custom_browser_path: f, selected_browser_id: "custom" });
                onRefreshBrowsers();
              }
            }}
            className="btn-secondary shrink-0"
          >
            Chọn .exe
          </button>
        </div>
      </section>

      <section
        className="rounded-lg border divide-y overflow-hidden"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        {browsers.map((b) => {
          const active = workspace.selected_browser_id === b.id;
          return (
            <div
              key={b.id}
              className="px-4 py-2.5 flex items-center justify-between gap-4"
              style={{
                backgroundColor: active ? "var(--accent-soft)" : "transparent",
                borderColor: "var(--border)",
              }}
            >
              <div className="min-w-0">
                <div className="text-xs font-semibold" style={{ color: "var(--text-primary)" }}>
                  {b.name} {active ? "(Đang chọn)" : ""}
                </div>
                <div className="text-[11px] font-mono truncate" style={{ color: "var(--text-muted)" }} title={b.executable_path}>
                  {b.executable_path || "Chưa cài đặt trên máy"}
                </div>
              </div>
              <span
                className="text-[11px] font-medium shrink-0"
                style={{ color: b.detected ? "var(--ok)" : "var(--text-muted)" }}
              >
                {b.detected ? `Sẵn sàng (${b.engine})` : "Không tìm thấy"}
              </span>
            </div>
          );
        })}
      </section>

      <section
        className="rounded-lg border p-4 text-xs space-y-2"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)", color: "var(--text-secondary)" }}
      >
        <div className="font-semibold flex items-center gap-1.5" style={{ color: "var(--ok)" }}>
          <Shield className="w-4 h-4" /> Nguyên tắc bảo vệ dữ liệu của ứng dụng
        </div>
        <ul className="list-disc pl-5 space-y-1">
          <li>Mỗi phiên làm việc với HPNet khởi chạy trình duyệt trắng hoàn toàn, không ghi nhận mật khẩu, cookie hay phiên VNeID xuống ổ đĩa.</li>
          <li>Số CCCD được tự động che bớt khi ghi vào nhật ký hoạt động trên màn hình.</li>
          <li>Ngăn chèn công thức độc hại khi xuất tệp Excel và kiểm tra tính toàn vẹn chữ ký số thực sự trong tệp PDF.</li>
          <li>Tệp cũ cần thay thế được chuyển vào Thùng rác Windows để có thể khôi phục khi cần.</li>
        </ul>
      </section>
    </div>
  );
}

export function HelpView() {
  const [docs, setDocs] = useState<HelpDoc[]>([]);
  const [activeId, setActiveId] = useState("readme");
  const [query, setQuery] = useState("");

  useEffect(() => {
    api.getHelpDocs().then(setDocs).catch(() => {});
  }, []);

  const current = docs.find((d) => d.id === activeId) ?? docs[0];
  const filteredLines = current
    ? current.content.split(/\r?\n/).filter((l) => !query.trim() || l.toLowerCase().includes(query.toLowerCase()))
    : [];

  return (
    <div className="space-y-4 max-w-5xl">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b" style={{ borderColor: "var(--border)" }}>
        <h2 className="text-lg font-bold tracking-tight" style={{ color: "var(--text-primary)" }}>
          Hướng dẫn sử dụng
        </h2>
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Tìm từ khóa trong tài liệu..."
          className="field-input !w-64"
        />
      </div>

      <div className="flex flex-wrap gap-2">
        {docs.map((d) => {
          const active = activeId === d.id;
          return (
            <button
              key={d.id}
              onClick={() => setActiveId(d.id)}
              className={active ? "btn-primary !py-1.5 !px-3" : "btn-secondary !py-1.5 !px-3"}
            >
              {d.title}
            </button>
          );
        })}
      </div>

      <pre
        className="rounded-lg border p-5 text-xs whitespace-pre-wrap max-h-[520px] overflow-y-auto leading-relaxed max-w-[75ch]"
        style={{
          backgroundColor: "var(--bg-surface)",
          borderColor: "var(--border)",
          color: "var(--text-primary)",
          fontFamily: "inherit",
        }}
      >
        {filteredLines.join("\n")}
      </pre>
    </div>
  );
}
