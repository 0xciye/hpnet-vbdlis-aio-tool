import { ArrowRight, CheckCircle2, Download, ExternalLink, Eye, FileText, Play, Plus, Sparkles, Trash2, Wand2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api, pickFile, pickFolder, pickSaveFile } from "../api";
import { ColumnSelect, ExcelSourceBar } from "../components/ExcelSourceBar";
import { FieldHelp } from "../components/FieldHelp";
import { ToolProfileBar } from "../components/ToolProfileBar";
import { FIELD_HELP } from "../lib/fieldHelpTexts";
import type { HeaderColumn, NoticeInspection, ToolId, WorkspaceState } from "../types";

interface Stage2Props {
  workspace: WorkspaceState;
  onUpdateWorkspace: (patch: Partial<WorkspaceState>) => Promise<void>;
  onLog: (tool: string, level: "info" | "warn" | "error", msg: string) => void;
  onHandoff: (nextTool: ToolId, patch?: Partial<WorkspaceState>) => void;
}

function parentDirOf(filePath: string): string {
  const idx = Math.max(filePath.lastIndexOf("\\"), filePath.lastIndexOf("/"));
  return idx > 0 ? filePath.slice(0, idx) : "";
}

interface NumberDateRule {
  numbers: string;
  date: string;
}

export function NoticeBuilderView({ workspace, onUpdateWorkspace, onLog, onHandoff }: Stage2Props) {
  const [headers, setHeaders] = useState<HeaderColumn[]>([]);
  const [headerRow2, setHeaderRow2] = useState<number | null>(null);
  const [startRow, setStartRow] = useState<number>(Math.max(2, workspace.header_row + 1));
  const [endRow, setEndRow] = useState<string>("");

  const [ownerCol, setOwnerCol] = useState(workspace.source_mapping.person_name || "B");
  const [sheetCol, setSheetCol] = useState(workspace.source_mapping.sheet_number || "D");
  const [parcelCol, setParcelCol] = useState(workspace.source_mapping.parcel_number || "E");
  const [parcelFb1, setParcelFb1] = useState("");
  const [parcelFb2, setParcelFb2] = useState("");
  const [areaCol, setAreaCol] = useState(workspace.source_mapping.area || "F");
  const [locCol, setLocCol] = useState(workspace.source_mapping.land_location || "");
  const [idCol, setIdCol] = useState(workspace.source_mapping.cccd || "C");
  const [hhCol, setHhCol] = useState(workspace.source_mapping.household_stt || "A");
  const [birthCol, setBirthCol] = useState(workspace.source_mapping.birth_date || "");
  const [requireIdentity, setRequireIdentity] = useState(true);

  const [templateId, setTemplateId] = useState<"MAO_DIEN" | "CAM_GIANG">("MAO_DIEN");
  const [customTplPath, setCustomTplPath] = useState("");
  const [includeNoticeNumber, setIncludeNoticeNumber] = useState(true);
  const [numberMode, setNumberMode] = useState<"start" | "list">("start");
  const [startNumber, setStartNumber] = useState(1);
  const [numberList, setNumberList] = useState("");
  const [continueAfterList, setContinueAfterList] = useState(false);
  const [continueNumber, setContinueNumber] = useState("");
  const [dateRules, setDateRules] = useState<NumberDateRule[]>([]);

  const now = new Date();
  const [day, setDay] = useState(now.getDate());
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [year, setYear] = useState(now.getFullYear());
  const [prefix, setPrefix] = useState(workspace.prefix || "CHUACOGIAY");
  const [suffix, setSuffix] = useState("TBXN");
  const [optionalEmpty, setOptionalEmpty] = useState<"blank" | "dots">("blank");
  const [emptyLocation, setEmptyLocation] = useState<"village" | "blank">("village");
  const [landAdministrativeAddress, setLandAdministrativeAddress] = useState<string | null>(null);
  const [locationFallback, setLocationFallback] = useState<string | null>(null);

  const [nguoiKy, setNguoiKy] = useState("Lê Văn Định");
  const [nguonGoc, setNguonGoc] = useState("Nhà nước giao đất không thu tiền sử dụng đất.");
  const [taiSan, setTaiSan] = useState("Không");
  const [giayToNop, setGiayToNop] = useState("Đơn đăng ký đất đai");
  const [tenXa, setTenXa] = useState(workspace.commune_name || "MAO ĐIỀN");
  const [diaDiem, setDiaDiem] = useState("Mao Điền");
  const [chiNhanh, setChiNhanh] = useState("Cẩm Giàng");
  const [coQuanThue, setCoQuanThue] = useState("Thuế Cơ sở 11 TP Hải Phòng");
  const [donViLuu, setDonViLuu] = useState("XDNN&MT");
  const [optionalFields, setOptionalFields] = useState<Record<string, string>>({});

  const [outDir, setOutDir] = useState(
    workspace.generated_docs_dir || workspace.work_dir || parentDirOf(workspace.source_excel),
  );
  const [inspection, setInspection] = useState<NoticeInspection | null>(null);
  const [previewIdx, setPreviewIdx] = useState(0);
  const [approvalSig, setApprovalSig] = useState("");
  const [previewPath, setPreviewPath] = useState("");
  const [previewDigest, setPreviewDigest] = useState("");
  const [lastResult, setLastResult] = useState<{ txt_log: string; xlsx_log: string; output_dir: string } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setInspection(null);
    setApprovalSig("");
    setPreviewPath("");
    setLastResult(null);
  }, [workspace.source_excel, workspace.sheet_name, workspace.header_row, headerRow2,
    startRow, endRow, ownerCol, sheetCol, parcelCol, parcelFb1, parcelFb2, areaCol, locCol,
    idCol, hhCol, birthCol, requireIdentity]);

  useEffect(() => {
    if (!outDir.trim()) {
      const fb = workspace.generated_docs_dir || workspace.work_dir || parentDirOf(workspace.source_excel);
      if (fb) setOutDir(fb);
    }
  }, [workspace.generated_docs_dir, workspace.work_dir, workspace.source_excel, outDir]);

  useEffect(() => {
    setApprovalSig("");
  }, [
    templateId,
    customTplPath,
    includeNoticeNumber,
    numberMode,
    startNumber,
    numberList,
    continueAfterList,
    continueNumber,
    dateRules,
    day,
    month,
    year,
    prefix,
    suffix,
    optionalEmpty,
    emptyLocation,
    landAdministrativeAddress,
    locationFallback,
    optionalFields,
    nguoiKy,
    nguonGoc,
    taiSan,
    giayToNop,
    tenXa,
    diaDiem,
    chiNhanh,
    coQuanThue,
    donViLuu,
    outDir,
    workspace.commune_code,
    workspace.address,
    workspace.village_name,
  ]);

  useEffect(() => {
    setStartRow(Math.max(2, (headerRow2 ?? workspace.header_row) + 1));
  }, [workspace.header_row, headerRow2]);

  useEffect(() => {
    if (templateId === "CAM_GIANG") {
      setTenXa((v) => (v === "MAO ĐIỀN" ? "CẨM GIANG" : v));
      setDiaDiem((v) => (v === "Mao Điền" ? "Cẩm Giang" : v));
    } else {
      setTenXa((v) => (v === "CẨM GIANG" ? "MAO ĐIỀN" : v));
      setDiaDiem((v) => (v === "Cẩm Giang" ? "Mao Điền" : v));
    }
  }, [templateId]);

  const buildCfg = () => ({
    commune_code: workspace.commune_code,
    owner_address: workspace.address,
    village: workspace.village_name,
    administrative_address: landAdministrativeAddress ?? workspace.address,
    location_fallback: locationFallback ?? "",
    day,
    month,
    year,
    include_notice_number: includeNoticeNumber,
    start_number: startNumber,
    number_mode: numberMode,
    number_list: numberList,
    continue_after_list: continueAfterList,
    continue_number: continueNumber.trim() ? Number(continueNumber) : null,
    number_date_rules: dateRules,
    prefix: prefix.trim() || "CHUACOGIAY",
    suffix: suffix.trim() || "TBXN",
    template_id: templateId,
    template_path: customTplPath,
    optional_empty: optionalEmpty,
    empty_location: emptyLocation,
    template_fields: {
      ...optionalFields,
      NGUOI_KY: nguoiKy,
      NGUON_GOC_SU_DUNG_DAT: nguonGoc,
      TAI_SAN_DANG_KY: taiSan,
      GIAY_TO_DA_NOP: giayToNop,
      TEN_XA: tenXa,
      DIA_DIEM: diaDiem,
      CHI_NHANH_VP_DKDD: chiNhanh,
      CO_QUAN_THUE: coQuanThue,
      DON_VI_LUU: donViLuu,
    },
  });

  const applyNoticeProfile = (profile: Record<string, unknown>) => {
    const config = profile.config as ReturnType<typeof buildCfg> | undefined;
    if (!config) return;
    setTemplateId(config.template_id); setCustomTplPath(config.template_path);
    setIncludeNoticeNumber(config.include_notice_number); setNumberMode(config.number_mode);
    setStartNumber(config.start_number); setNumberList(config.number_list);
    setContinueAfterList(config.continue_after_list); setContinueNumber(config.continue_number == null ? "" : String(config.continue_number));
    setDateRules(config.number_date_rules); setDay(config.day); setMonth(config.month); setYear(config.year);
    setPrefix(config.prefix); setSuffix(config.suffix); setOptionalEmpty(config.optional_empty); setEmptyLocation(config.empty_location);
    setLandAdministrativeAddress(config.administrative_address); setLocationFallback(config.location_fallback);
    const fields = config.template_fields;
    setNguoiKy(fields.NGUOI_KY); setNguonGoc(fields.NGUON_GOC_SU_DUNG_DAT);
    setTaiSan(fields.TAI_SAN_DANG_KY); setGiayToNop(fields.GIAY_TO_DA_NOP);
    setTenXa(fields.TEN_XA); setDiaDiem(fields.DIA_DIEM); setChiNhanh(fields.CHI_NHANH_VP_DKDD);
    setCoQuanThue(fields.CO_QUAN_THUE); setDonViLuu(fields.DON_VI_LUU); setOptionalFields(fields);
    const mapping = profile.mapping as Record<string, string> | undefined;
    if (mapping) {
      setOwnerCol(mapping.owner); setSheetCol(mapping.sheet); setParcelCol(mapping.parcel);
      setParcelFb1(mapping.parcel_fallback_1 || ""); setParcelFb2(mapping.parcel_fallback_2 || "");
      setAreaCol(mapping.area); setLocCol(mapping.location || ""); setIdCol(mapping.identity || "");
      setHhCol(mapping.household_index || ""); setBirthCol(mapping.birth_date || "");
    }
    if (typeof profile.requireIdentity === "boolean") setRequireIdentity(profile.requireIdentity);
    if (typeof profile.outDir === "string") setOutDir(profile.outDir);
    void onUpdateWorkspace({ commune_code: config.commune_code, address: config.owner_address, village_name: config.village });
  };

  const handleInspect = async () => {
    setBusy(true);
    try {
      const insp = await api.invokeCommand<NoticeInspection>("inspect_notice_excel_ex", {
        params: {
          excel_path: workspace.source_excel,
          sheet_name: workspace.sheet_name,
          header_row: workspace.header_row,
          header_row_2: headerRow2,
          start_row: startRow,
          end_row: endRow.trim() ? Number(endRow) : null,
          mapping: {
            owner: ownerCol,
            sheet: sheetCol,
            parcel: parcelCol,
            area: areaCol,
            location: locCol,
            identity: idCol,
            household_index: hhCol,
            birth_date: birthCol,
            parcel_fallback_1: parcelFb1,
            parcel_fallback_2: parcelFb2,
          },
          require_identity: requireIdentity,
        },
      });
      setInspection(insp);
      setPreviewIdx(0);
      setApprovalSig("");
      setPreviewPath("");
      onLog("notice_builder", "info", `Đã đọc ${insp.valid_count} thửa hợp lệ (${insp.invalid_count} thửa thiếu thông tin).`);
    } catch (e) {
      onLog("notice_builder", "error", String(e));
    } finally {
      setBusy(false);
    }
  };

  const handlePreview = async () => {
    if (!inspection) return;
    const effOutDir = (outDir || workspace.generated_docs_dir || workspace.work_dir || parentDirOf(workspace.source_excel)).trim();
    if (!effOutDir) {
      onLog("notice_builder", "error", "Vui lòng chọn Thư mục lưu tệp Word thông báo trước khi tạo bản xem trước.");
      return;
    }
    setBusy(true);
    try {
      const res = await api.invokeCommand<{ preview_path: string; preview_digest: string; signature: string; assigned_number?: number }>(
        "preview_notice_doc",
        {
          inspection,
          config: buildCfg(),
          outputDir: effOutDir,
          recordIndex: previewIdx,
        },
      );
      setPreviewPath(res.preview_path);
      setPreviewDigest(res.preview_digest);
      setApprovalSig(res.signature);
      onLog("notice_builder", "info", `Đã xuất bản xem trước (#${res.assigned_number ?? "?"}): ${res.preview_path}`);
    } catch (e) {
      onLog("notice_builder", "error", String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleGenerate = async () => {
    if (!inspection || !approvalSig) return;
    const effOutDir = (outDir || workspace.generated_docs_dir || workspace.work_dir || parentDirOf(workspace.source_excel)).trim();
    if (!effOutDir) {
      onLog("notice_builder", "error", "Vui lòng chọn Thư mục lưu tệp Word thông báo.");
      return;
    }
    setBusy(true);
    try {
      const res = await api.invokeCommand<{
        success: number;
        failed: number;
        output_dir: string;
        txt_log: string;
        xlsx_log: string;
      }>("generate_notice_docs", {
        inspection,
        config: buildCfg(),
        outputDir: effOutDir,
        approvalSignature: approvalSig,
        previewPath,
        previewDigest,
      });
      setApprovalSig("");
      setLastResult({ txt_log: res.txt_log, xlsx_log: res.xlsx_log, output_dir: res.output_dir });
      onLog("notice_builder", "info", `Đã tạo ${res.success} tệp TBXN (lỗi: ${res.failed}) tại ${res.output_dir}`);
      await onUpdateWorkspace({ generated_docs_dir: res.output_dir });
    } catch (e) {
      onLog("notice_builder", "error", String(e));
    } finally {
      setBusy(false);
    }
  };

  const validRecords = inspection?.records.filter((r) => r.valid) ?? [];

  return (
    <div className="space-y-5 max-w-6xl">
      <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b" style={{ borderColor: "var(--border)" }}>
        <div>
          <h2 className="text-lg font-bold tracking-tight" style={{ color: "var(--text-primary)" }}>
            Tạo Thông báo xác nhận (Mẫu 22)
          </h2>
          <p className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
            Đầy đủ mẫu Mao Điền / Cẩm Giang / tùy chọn .docx, tiêu đề 2 tầng, cấp số theo danh sách & nhóm ngày, xem trước Word trước khi xuất.
          </p>
        </div>
        <button onClick={() => onHandoff("hpnet_upload", { generated_docs_dir: outDir })} className="btn-secondary">
          Sang Upload Dự Thảo <ArrowRight className="w-3.5 h-3.5" />
        </button>
      </div>

      <ExcelSourceBar
        workspace={workspace}
        onUpdateWorkspace={onUpdateWorkspace}
        onHeadersLoaded={setHeaders}
        onLog={onLog}
        toolId="notice_builder"
        showHeaderRow2
        headerRow2={headerRow2}
        onChangeHeaderRow2={setHeaderRow2}
      />

      <ToolProfileBar toolKey="notice_builder" onLog={onLog} onApplyProfile={applyNoticeProfile}
        getCurrentState={() => ({ config: buildCfg(), outDir, requireIdentity,
          mapping: { owner: ownerCol, sheet: sheetCol, parcel: parcelCol, area: areaCol,
            location: locCol, identity: idCol, household_index: hhCol, birth_date: birthCol,
            parcel_fallback_1: parcelFb1, parcel_fallback_2: parcelFb2 } })} />

      <section
        className="rounded-lg border p-4 space-y-4"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        <div className="text-xs font-semibold" style={{ color: "var(--text-primary)" }}>
          1. Cột dữ liệu & Phạm vi dòng Excel
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 gap-3">
          <ColumnSelect label="STT Hộ" value={hhCol} onChange={setHhCol} headers={headers} help={FIELD_HELP.noticeStt} />
          <ColumnSelect label="Họ tên chủ" value={ownerCol} onChange={setOwnerCol} headers={headers} allowEmpty={false} />
          <ColumnSelect label="Ngày sinh" value={birthCol} onChange={setBirthCol} headers={headers} />
          <ColumnSelect label="Giấy tờ NT" value={idCol} onChange={setIdCol} headers={headers} />
          <ColumnSelect label="Số tờ" value={sheetCol} onChange={setSheetCol} headers={headers} allowEmpty={false} />
          <ColumnSelect label="Số thửa" value={parcelCol} onChange={setParcelCol} headers={headers} allowEmpty={false} />
          <ColumnSelect label="Thửa dự phòng 1" value={parcelFb1} onChange={setParcelFb1} headers={headers} help={FIELD_HELP.noticeFallback} />
          <ColumnSelect label="Thửa dự phòng 2" value={parcelFb2} onChange={setParcelFb2} headers={headers} help={FIELD_HELP.noticeFallback} />
          <ColumnSelect label="Diện tích" value={areaCol} onChange={setAreaCol} headers={headers} allowEmpty={false} />
          <ColumnSelect label="Xứ đồng" value={locCol} onChange={setLocCol} headers={headers} />
          <div>
            <label className="field-label">Từ dòng</label>
            <input
              type="number"
              min={1}
              value={startRow}
              onChange={(e) => setStartRow(Math.max(1, Number(e.target.value) || 2))}
              className="field-input tabular-nums text-xs"
            />
          </div>
          <div>
            <label className="field-label">Đến dòng (trống = hết)</label>
            <input
              type="number"
              min={0}
              value={endRow}
              onChange={(e) => setEndRow(e.target.value)}
              placeholder="Hết sheet"
              className="field-input tabular-nums text-xs"
            />
          </div>
        </div>
        <label className="flex items-center gap-2 text-xs cursor-pointer" style={{ color: "var(--text-primary)" }}>
          <input type="checkbox" checked={requireIdentity} onChange={(e) => setRequireIdentity(e.target.checked)} />
          Bắt buộc có số CCCD / Giấy tờ nhân thân
        </label>
      </section>

      <section
        className="rounded-lg border p-4 space-y-4"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        <div className="text-xs font-semibold" style={{ color: "var(--text-primary)" }}>
          2. Mẫu Word, Cấp số & Ngày thông báo
        </div>
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
          <div>
            <label className="field-label">Mẫu thông báo</label>
            <select
              value={templateId}
              onChange={(e) => setTemplateId(e.target.value as "MAO_DIEN" | "CAM_GIANG")}
              className="field-input text-xs"
            >
              <option value="MAO_DIEN">Mẫu 22 — Mao Điền</option>
              <option value="CAM_GIANG">Mẫu Cẩm Giang (Có bảng thành viên)</option>
            </select>
          </div>
          <div className="md:col-span-3">
            <label className="field-label">Tệp mẫu Word (.docx) tùy chỉnh (để trống = dùng mẫu chuẩn theo lựa chọn)</label>
            <div className="flex gap-2">
              <input
                value={customTplPath}
                onChange={(e) => setCustomTplPath(e.target.value)}
                placeholder="Mặc định dùng mẫu có sẵn..."
                className="field-input flex-1 text-xs"
              />
              <button
                onClick={async () => {
                  const f = await pickFile("Chọn mẫu Word TBXN", ["docx"]);
                  if (f) setCustomTplPath(f);
                }}
                className="btn-secondary shrink-0"
              >
                Chọn .docx
              </button>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-6 gap-3 items-end">
          <div>
            <label className="field-label">Ngày</label>
            <input type="number" min={1} max={31} value={day} onChange={(e) => setDay(Number(e.target.value) || 1)} className="field-input tabular-nums text-xs" />
          </div>
          <div>
            <label className="field-label">Tháng</label>
            <input type="number" min={1} max={12} value={month} onChange={(e) => setMonth(Number(e.target.value) || 1)} className="field-input tabular-nums text-xs" />
          </div>
          <div>
            <label className="field-label">Năm</label>
            <input type="number" min={2000} value={year} onChange={(e) => setYear(Number(e.target.value) || 2026)} className="field-input tabular-nums text-xs" />
          </div>
          <div>
            <label className="field-label">Mã xã (5 số)</label>
            <input
              value={workspace.commune_code}
              onChange={(e) => void onUpdateWorkspace({ commune_code: e.target.value })}
              inputMode="numeric"
              maxLength={5}
              placeholder="10930"
              className="field-input tabular-nums text-xs"
            />
          </div>
          <div>
            <label className="field-label">Tiền tố tệp</label>
            <input value={prefix} onChange={(e) => setPrefix(e.target.value)} className="field-input text-xs" />
          </div>
          <div>
            <label className="field-label">Hậu tố tệp</label>
            <input value={suffix} onChange={(e) => setSuffix(e.target.value)} className="field-input text-xs" />
          </div>
        </div>

        <div className="pt-2 border-t space-y-3" style={{ borderColor: "var(--border)" }}>
          <div className="flex flex-wrap items-center gap-4 text-xs">
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={includeNoticeNumber} onChange={(e) => setIncludeNoticeNumber(e.target.checked)} />
              Điền số thông báo vào văn bản
            </label>
            {includeNoticeNumber && (
              <div className="flex items-center gap-2">
                <span>Kiểu cấp số:</span>
                <select
                  value={numberMode}
                  onChange={(e) => setNumberMode(e.target.value as "start" | "list")}
                  className="field-input !w-auto !py-1 text-xs"
                >
                  <option value="start">Đánh liên tiếp từ số bắt đầu</option>
                  <option value="list">Theo danh sách / dải số & nhóm ngày</option>
                </select>
              </div>
            )}
          </div>

          {includeNoticeNumber && numberMode === "start" && (
            <div className="max-w-xs">
              <label className="field-label">Số thông báo bắt đầu</label>
              <input
                type="number"
                min={1}
                value={startNumber}
                onChange={(e) => setStartNumber(Math.max(1, Number(e.target.value) || 1))}
                className="field-input tabular-nums text-xs"
              />
            </div>
          )}

          {includeNoticeNumber && numberMode === "list" && (
            <div className="space-y-3 rounded-md border p-3" style={{ backgroundColor: "var(--bg-canvas)", borderColor: "var(--border)" }}>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
                <div className="md:col-span-2">
                  <label className="field-label">Danh sách số thông báo (VD: 1,3,5-13)</label>
                  <input
                    value={numberList}
                    onChange={(e) => setNumberList(e.target.value)}
                    placeholder="1,3,5-13"
                    className="field-input tabular-nums text-xs"
                  />
                </div>
                <div>
                  <label className="flex items-center gap-1.5 text-xs mb-1 cursor-pointer">
                    <input type="checkbox" checked={continueAfterList} onChange={(e) => setContinueAfterList(e.target.checked)} />
                    Tiếp nối từ số
                  </label>
                  <input
                    type="number"
                    min={1}
                    disabled={!continueAfterList}
                    value={continueNumber}
                    onChange={(e) => setContinueNumber(e.target.value)}
                    placeholder="Tự nối tiếp"
                    className="field-input tabular-nums text-xs"
                  />
                </div>
              </div>
              <div className="space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <span style={{ color: "var(--text-secondary)" }}>Quy tắc đổi ngày theo nhóm số (tùy chọn):</span>
                  <button
                    onClick={() => setDateRules((r) => [...r, { numbers: "", date: "" }])}
                    className="btn-secondary !py-1 text-xs"
                  >
                    <Plus className="w-3 h-3" /> Thêm nhóm ngày
                  </button>
                </div>
                {dateRules.map((rule, idx) => (
                  <div key={idx} className="grid grid-cols-12 gap-2 items-center">
                    <input
                      value={rule.numbers}
                      onChange={(e) =>
                        setDateRules((prev) => prev.map((it, i) => (i === idx ? { ...it, numbers: e.target.value } : it)))
                      }
                      placeholder="Khoảng số (VD: 1-5)"
                      className="field-input col-span-6 text-xs tabular-nums"
                    />
                    <input
                      value={rule.date}
                      onChange={(e) =>
                        setDateRules((prev) => prev.map((it, i) => (i === idx ? { ...it, date: e.target.value } : it)))
                      }
                      placeholder="dd/MM/yyyy hoặc YYYY-MM-DD"
                      className="field-input col-span-5 text-xs tabular-nums"
                    />
                    <button
                      onClick={() => setDateRules((prev) => prev.filter((_, i) => i !== idx))}
                      className="col-span-1 flex justify-center hover:opacity-80"
                      style={{ color: "var(--err)" }}
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </section>

      <section
        className="rounded-lg border p-4 space-y-3"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        <div className="text-xs font-semibold" style={{ color: "var(--text-primary)" }}>
          3. Nội dung pháp lý trong văn bản & Thư mục xuất
        </div>
        <fieldset className="space-y-3">
          <legend className="field-label">Địa chỉ trong thông báo</legend>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label htmlFor="notice-owner-address" className="field-label">Địa chỉ người sử dụng đất</label>
              <input id="notice-owner-address" value={workspace.address} onChange={(e) => void onUpdateWorkspace({ address: e.target.value })} className="field-input text-xs" />
            </div>
            <div>
              <label htmlFor="notice-village" className="field-label">Tên thôn của thửa đất</label>
              <input id="notice-village" value={workspace.village_name} onChange={(e) => void onUpdateWorkspace({ village_name: e.target.value })} className="field-input text-xs" />
            </div>
            <div>
              <label htmlFor="notice-land-address" className="field-label">Địa chỉ hành chính của thửa đất (xã, tỉnh/thành phố)</label>
              <input id="notice-land-address" value={landAdministrativeAddress ?? workspace.address} onChange={(e) => setLandAdministrativeAddress(e.target.value)} className="field-input text-xs" />
            </div>
            <div>
              <label htmlFor="notice-location-fallback" className="field-label">Xứ đồng dự phòng (khi Excel trống)</label>
              <input id="notice-location-fallback" value={locationFallback ?? ""} onChange={(e) => setLocationFallback(e.target.value)} aria-describedby="notice-land-address-help" className="field-input text-xs" />
            </div>
          </div>
          <p id="notice-land-address-help" className="text-xs" style={{ color: "var(--text-secondary)" }}>
            Dòng c) Địa chỉ gồm: xứ đồng, thôn và địa chỉ hành chính. Xứ đồng lấy từ cột Excel đã chọn ở mục 1; nếu trống thì dùng giá trị dự phòng, sau đó áp dụng lựa chọn “Nếu trống Xứ đồng”.
          </p>
        </fieldset>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div>
            <label className="field-label">Người ký</label>
            <input value={nguoiKy} onChange={(e) => setNguoiKy(e.target.value)} className="field-input text-xs" />
          </div>
          <div>
            <label className="field-label">Tên xã (IN HOA)</label>
            <input value={tenXa} onChange={(e) => setTenXa(e.target.value)} className="field-input text-xs" />
          </div>
          <div>
            <label className="field-label">Địa danh ký</label>
            <input value={diaDiem} onChange={(e) => setDiaDiem(e.target.value)} className="field-input text-xs" />
          </div>
          <div>
            <label className="field-label">Nguồn gốc sử dụng đất</label>
            <input value={nguonGoc} onChange={(e) => setNguonGoc(e.target.value)} className="field-input text-xs" />
          </div>
          <div>
            <label className="field-label">Tài sản gắn liền với đất</label>
            <input value={taiSan} onChange={(e) => setTaiSan(e.target.value)} className="field-input text-xs" />
          </div>
          <div>
            <label className="field-label">Giấy tờ đã nộp</label>
            <input value={giayToNop} onChange={(e) => setGiayToNop(e.target.value)} className="field-input text-xs" />
          </div>
          <div>
            <label className="field-label">Chi nhánh VPĐKĐĐ</label>
            <input value={chiNhanh} onChange={(e) => setChiNhanh(e.target.value)} className="field-input text-xs" />
          </div>
          <div>
            <label className="field-label">Cơ quan thuế</label>
            <input value={coQuanThue} onChange={(e) => setCoQuanThue(e.target.value)} className="field-input text-xs" />
          </div>
          <div>
            <label className="field-label">Nơi nhận / Lưu</label>
            <input value={donViLuu} onChange={(e) => setDonViLuu(e.target.value)} className="field-input text-xs" />
          </div>
        </div>

        <details>
          <summary className="field-label cursor-pointer">Diện tích sử dụng riêng và quyền đối với thửa liền kề</summary>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-3">
            {Object.entries({ SU_DUNG_RIENG: "Diện tích sử dụng riêng", THUA_LIEN_KE: "Số thửa liền kề",
              TO_LIEN_KE: "Tờ bản đồ liền kề", CHU_SU_HUU_LIEN_KE: "Chủ sử dụng thửa liền kề",
              NOI_DUNG_QUYEN_LIEN_KE: "Nội dung quyền đối với thửa liền kề" }).map(([key, label]) => (
              <div key={key}>
                <label htmlFor={`notice-${key}`} className="field-label">{label}</label>
                <input id={`notice-${key}`} className="field-input text-xs" value={optionalFields[key] || ""}
                  onChange={(e) => setOptionalFields((previous) => ({ ...previous, [key]: e.target.value }))} />
              </div>
            ))}
          </div>
        </details>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
          <div>
            <label className="field-label">Thư mục lưu tệp Word thông báo</label>
            <div className="flex gap-2">
              <input value={outDir} onChange={(e) => setOutDir(e.target.value)} placeholder="Chọn thư mục xuất TBXN..." className="field-input flex-1 text-xs" />
              <button
                onClick={async () => {
                  const d = await pickFolder("Chọn thư mục xuất TBXN");
                  if (d) setOutDir(d);
                }}
                className="btn-secondary shrink-0"
              >
                Chọn thư mục
              </button>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="field-label">Mục phụ bỏ trống</label>
              <select
                value={optionalEmpty}
                onChange={(e) => setOptionalEmpty(e.target.value as "blank" | "dots")}
                className="field-input text-xs"
              >
                <option value="blank">Để trống</option>
                <option value="dots">Điền dấu chấm (........)</option>
              </select>
            </div>
            <div>
              <label className="field-label">Nếu trống Xứ đồng</label>
              <select
                value={emptyLocation}
                onChange={(e) => setEmptyLocation(e.target.value as "village" | "blank")}
                className="field-input text-xs"
              >
                <option value="village">Lấy Tên thôn / Fallback</option>
                <option value="blank">Để trống</option>
              </select>
            </div>
          </div>
        </div>
      </section>

      <div className="flex flex-wrap gap-2">
        <button onClick={handleInspect} disabled={busy || !workspace.source_excel || !workspace.sheet_name} className="btn-secondary">
          <Play className="w-3.5 h-3.5" /> Bước 1: Đọc & kiểm tra danh sách thửa
        </button>
        {inspection && (
          <button
            onClick={async () => {
              const out = await pickSaveFile("Xuất báo cáo kiểm tra thửa TBXN", "BaoCao_KiemTra_TBXN.xlsx", ["xlsx"]);
              if (!out) return;
              try {
                const p = await api.invokeCommand<string>("export_notice_inspection_cmd", { inspection, outputPath: out });
                onLog("notice_builder", "info", `Đã xuất báo cáo kiểm tra tại ${p}`);
              } catch (e) {
                onLog("notice_builder", "error", String(e));
              }
            }}
            disabled={busy}
            className="btn-secondary"
          >
            <Download className="w-3.5 h-3.5" /> Xuất báo cáo kiểm tra (.xlsx)
          </button>
        )}
        <button onClick={handlePreview} disabled={busy || validRecords.length === 0} className="btn-secondary">
          <Eye className="w-3.5 h-3.5" /> Bước 2: Tạo bản xem trước (Thửa #{previewIdx + 1})
        </button>
        <button onClick={handleGenerate} disabled={busy || !approvalSig} className="btn-primary">
          <CheckCircle2 className="w-3.5 h-3.5" /> Bước 3: Xác nhận và xuất hàng loạt ({validRecords.length} thửa)
        </button>
      </div>

      {previewPath && (
        <div
          className="rounded-lg border px-3.5 py-2.5 text-xs flex flex-wrap items-center justify-between gap-2"
          style={{ backgroundColor: "var(--warn-soft)", borderColor: "var(--warn)", color: "var(--text-primary)" }}
        >
          <span>
            Đã tạo bản xem trước: <span className="font-mono">{previewPath}</span>
          </span>
          <button
            onClick={() => void api.invokeCommand("open_local_file", { path: previewPath })}
            className="btn-secondary !py-1 text-xs"
          >
            <ExternalLink className="w-3.5 h-3.5" /> Mở bằng Word
          </button>
        </div>
      )}

      {lastResult && (
        <div
          className="rounded-lg border px-3.5 py-2.5 text-xs flex flex-wrap items-center gap-3"
          style={{ backgroundColor: "var(--ok-soft)", borderColor: "var(--ok)", color: "var(--text-primary)" }}
        >
          <span>Xuất xong vào {lastResult.output_dir}</span>
          <button
            onClick={() => void api.invokeCommand("open_local_file", { path: lastResult.xlsx_log })}
            className="btn-secondary !py-1 text-xs"
          >
            <FileText className="w-3.5 h-3.5" /> Mở Nhật ký Excel
          </button>
          <button
            onClick={() => void api.invokeCommand("open_local_file", { path: lastResult.txt_log })}
            className="btn-secondary !py-1 text-xs"
          >
            Mở Nhật ký TXT
          </button>
        </div>
      )}

      {inspection && (
        <section
          className="rounded-lg border overflow-hidden"
          style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
        >
          <div
            className="px-4 py-2 border-b text-xs flex flex-wrap justify-between gap-3 tabular-nums"
            style={{ backgroundColor: "var(--bg-subtle)", borderColor: "var(--border)" }}
          >
            <span>
              Hợp lệ: <b style={{ color: "var(--ok)" }}>{inspection.valid_count}</b> — Thiếu thông tin:{" "}
              <b style={{ color: "var(--err)" }}>{inspection.invalid_count}</b>
            </span>
            <span style={{ color: "var(--text-secondary)" }}>Bấm vào 1 dòng hợp lệ để chọn làm bản xem trước</span>
          </div>
          <div className="max-h-72 overflow-y-auto">
            <table className="w-full text-xs text-left tabular-nums">
              <thead
                className="sticky top-0 border-b"
                style={{ backgroundColor: "var(--bg-canvas)", borderColor: "var(--border)", color: "var(--text-secondary)" }}
              >
                <tr>
                  <th className="p-2.5">Mẫu thử</th>
                  <th className="p-2.5">Dòng</th>
                  <th className="p-2.5">Hộ</th>
                  <th className="p-2.5">Chủ sử dụng</th>
                  <th className="p-2.5">Tờ / Thửa</th>
                  <th className="p-2.5">DT</th>
                  <th className="p-2.5">Trạng thái</th>
                </tr>
              </thead>
              <tbody className="divide-y" style={{ borderColor: "var(--border)" }}>
                {inspection.records.map((r) => {
                  const vIdx = validRecords.findIndex((vr) => vr.index === r.index);
                  return (
                    <tr key={r.index}>
                      <td className="p-2.5">
                        {r.valid && (
                          <input
                            type="radio"
                            name="previewRec"
                            checked={vIdx === previewIdx}
                            onChange={() => setPreviewIdx(vIdx)}
                          />
                        )}
                      </td>
                      <td className="p-2.5">{r.row}</td>
                      <td className="p-2.5">{r.household_id}</td>
                      <td className="p-2.5 font-medium">{r.owner}</td>
                      <td className="p-2.5">
                        {r.sheet}/{r.parcel}
                      </td>
                      <td className="p-2.5">{r.area}</td>
                      <td className="p-2.5" style={{ color: r.valid ? "var(--ok)" : "var(--err)" }}>
                        {r.valid ? "Hợp lệ" : r.error}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}

interface RegPreviewRow {
  source_row: number;
  household_id: string;
  full_name: string;
  sheet: string;
  parcel: string;
  area: string;
  field_name: string;
  valid: boolean;
  message: string;
}

export function RegistrationBuilderView({ workspace, onUpdateWorkspace, onLog }: Stage2Props) {
  const [headers, setHeaders] = useState<HeaderColumn[]>([]);
  const [headerRow2, setHeaderRow2] = useState<number | null>(null);
  const [startRow, setStartRow] = useState<number>(Math.max(2, workspace.header_row + 1));
  const [endRow, setEndRow] = useState("");
  const [tplPath, setTplPath] = useState("");
  const [placeholders, setPlaceholders] = useState<string[]>([]);
  const [sysMapping, setSysMapping] = useState<Record<string, string>>({});
  const [customValues, setCustomValues] = useState<Record<string, string>>({});

  const [hhCol, setHhCol] = useState(workspace.source_mapping.household_stt || "A");
  const [nameCol, setNameCol] = useState(workspace.source_mapping.person_name || "B");
  const [birthCol, setBirthCol] = useState(workspace.source_mapping.birth_date || "");
  const [idCol, setIdCol] = useState(workspace.source_mapping.cccd || "C");
  const [sheetCol, setSheetCol] = useState(workspace.source_mapping.sheet_number || "D");
  const [parcelCol, setParcelCol] = useState(workspace.source_mapping.parcel_number || "E");
  const [parcelFb, setParcelFb] = useState("");
  const [areaCol, setAreaCol] = useState(workspace.source_mapping.area || "F");
  const [fieldCol, setFieldCol] = useState(workspace.source_mapping.land_location || "");

  const [outDir, setOutDir] = useState(
    workspace.generated_docs_dir || workspace.work_dir || parentDirOf(workspace.source_excel),
  );
  const [pattern, setPattern] = useState("{STT}_{HO_TEN}_To_{SO_TO}_Thua_{SO_THUA}");
  const [generateSeparate, setGenerateSeparate] = useState(true);
  const [generateMerged, setGenerateMerged] = useState(false);
  const [mergedFilename, setMergedFilename] = useState("don_dang_ky_gop.docx");
  const [previews, setPreviews] = useState<RegPreviewRow[]>([]);
  const [lastRegResult, setLastRegResult] = useState<{ output_dir: string; log_xlsx: string; merged_file?: string } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setStartRow(Math.max(2, (headerRow2 ?? workspace.header_row) + 1));
  }, [workspace.header_row, headerRow2]);

  useEffect(() => {
    if (!outDir.trim()) {
      const fb = workspace.generated_docs_dir || workspace.work_dir || parentDirOf(workspace.source_excel);
      if (fb) setOutDir(fb);
    }
  }, [workspace.generated_docs_dir, workspace.work_dir, workspace.source_excel, outDir]);

  const inspectTpl = async () => {
    try {
      const info = await api.invokeCommand<{
        placeholders: string[];
        template_path: string;
        suggested_mapping: Record<string, string>;
      }>("inspect_reg_template", { templatePath: tplPath.trim() ? tplPath : null });
      setPlaceholders(info.placeholders);
      setSysMapping(info.suggested_mapping || {});
      onLog("registration_builder", "info", `Mẫu DDK gồm ${info.placeholders.length} trường: ${info.placeholders.join(", ")}`);
    } catch (e) {
      onLog("registration_builder", "error", String(e));
    }
  };

  const autoDetect = async () => {
    try {
      const cols = await api.invokeCommand<Record<string, string>>("auto_detect_reg_columns", {
        excelPath: workspace.source_excel,
        sheetName: workspace.sheet_name,
        headerRow: workspace.header_row,
        headerRow2,
      });
      if (cols.household_id) setHhCol(cols.household_id);
      if (cols.full_name) setNameCol(cols.full_name);
      if (cols.birth_date) setBirthCol(cols.birth_date);
      if (cols.identity_number) setIdCol(cols.identity_number);
      if (cols.map_sheet_number) setSheetCol(cols.map_sheet_number);
      if (cols.parcel_number_primary) setParcelCol(cols.parcel_number_primary);
      if (cols.parcel_number_fallback) setParcelFb(cols.parcel_number_fallback);
      if (cols.area) setAreaCol(cols.area);
      if (cols.field_name) setFieldCol(cols.field_name);
      onLog("registration_builder", "info", "Đã tự nhận diện ánh xạ cột Excel cho Đơn đăng ký.");
    } catch (e) {
      onLog("registration_builder", "error", String(e));
    }
  };

  const buildRegConfig = () => ({
    excel_path: workspace.source_excel,
    sheet_name: workspace.sheet_name,
    header_row: workspace.header_row,
    header_row_2: headerRow2,
    start_row: startRow,
    end_row: endRow.trim() ? Number(endRow) : null,
    template_path: tplPath,
    output_dir: (outDir || workspace.generated_docs_dir || workspace.work_dir || parentDirOf(workspace.source_excel)).trim(),
    filename_pattern: pattern,
    generate_separate: generateSeparate,
    generate_merged: generateMerged,
    merged_filename: mergedFilename,
    columns: {
      household_id: hhCol,
      full_name: nameCol,
      birth_date: birthCol,
      identity_number: idCol,
      map_sheet_number: sheetCol,
      parcel_number_primary: parcelCol,
      parcel_number_fallback: parcelFb,
      area: areaCol,
      field_name: fieldCol,
    },
    system_to_placeholder: sysMapping,
    custom_values: customValues,
  });

  const registrationConfigKey = JSON.stringify(buildRegConfig());
  useEffect(() => { setPreviews([]); setLastRegResult(null); }, [registrationConfigKey]);

  const handlePreview = async () => {
    setBusy(true);
    try {
      const rows = await api.invokeCommand<RegPreviewRow[]>("preview_reg_records", { config: buildRegConfig() });
      setPreviews(rows);
      const okCount = rows.filter((r) => r.valid).length;
      onLog("registration_builder", "info", `Xem trước ${rows.length} thửa (${okCount} hợp lệ).`);
    } catch (e) {
      onLog("registration_builder", "error", String(e));
    } finally {
      setBusy(false);
    }
  };

  const runGenerate = async () => {
    setBusy(true);
    try {
      const res = await api.invokeCommand<{
        success: number;
        skipped: number;
        output_dir: string;
        log_xlsx: string;
        merged_file?: string;
      }>("generate_reg_docs", {
        config: buildRegConfig(),
      });
      setLastRegResult({ output_dir: res.output_dir, log_xlsx: res.log_xlsx, merged_file: res.merged_file });
      onLog(
        "registration_builder",
        "info",
        `Đã tạo ${res.success} tệp DDK (bỏ qua ${res.skipped})${res.merged_file ? ` + file gộp ${res.merged_file}` : ""} tại ${res.output_dir}`,
      );
      await onUpdateWorkspace({ generated_docs_dir: res.output_dir });
    } catch (e) {
      onLog("registration_builder", "error", String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5 max-w-6xl">
      <div className="pb-4 border-b" style={{ borderColor: "var(--border)" }}>
        <h2 className="text-lg font-bold tracking-tight" style={{ color: "var(--text-primary)" }}>
          Tạo Đơn đăng ký đất đai (Mẫu số 21)
        </h2>
        <p className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
          Hỗ trợ chọn mẫu .docx riêng, tự nhận diện cột, ghép placeholder và xem trước từng thửa trước khi xuất Word.
        </p>
      </div>

      <ExcelSourceBar
        workspace={workspace}
        onUpdateWorkspace={onUpdateWorkspace}
        onHeadersLoaded={setHeaders}
        onLog={onLog}
        toolId="registration_builder"
        showHeaderRow2
        headerRow2={headerRow2}
        onChangeHeaderRow2={setHeaderRow2}
      />

      <ToolProfileBar toolKey="registration_builder" onLog={onLog} getCurrentState={() => ({ config: buildRegConfig() })}
        onApplyProfile={({ config }) => {
          setTplPath(config.template_path); setOutDir(config.output_dir); setPattern(config.filename_pattern);
          setHeaderRow2(config.header_row_2); setStartRow(config.start_row); setEndRow(config.end_row == null ? "" : String(config.end_row));
          setGenerateSeparate(config.generate_separate); setGenerateMerged(config.generate_merged); setMergedFilename(config.merged_filename);
          setSysMapping(config.system_to_placeholder); setCustomValues(config.custom_values);
          const columns = config.columns;
          setHhCol(columns.household_id); setNameCol(columns.full_name); setBirthCol(columns.birth_date); setIdCol(columns.identity_number);
          setSheetCol(columns.map_sheet_number); setParcelCol(columns.parcel_number_primary); setParcelFb(columns.parcel_number_fallback);
          setAreaCol(columns.area); setFieldCol(columns.field_name);
        }} />

      <section
        className="rounded-lg border p-4 space-y-4"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-semibold" style={{ color: "var(--text-primary)" }}>
            Ánh xạ cột Excel & Mẫu Word
          </span>
          <div className="flex gap-2">
            <button onClick={autoDetect} disabled={!workspace.source_excel} className="btn-secondary !py-1 text-xs">
              <Wand2 className="w-3.5 h-3.5" /> Tự nhận diện cột
            </button>
            <button onClick={inspectTpl} className="btn-secondary !py-1 text-xs">
              Đọc trường trong Mẫu Word ({placeholders.length})
            </button>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          <ColumnSelect label="STT / Mã hộ" value={hhCol} onChange={setHhCol} headers={headers} />
          <ColumnSelect label="Họ và tên" value={nameCol} onChange={setNameCol} headers={headers} allowEmpty={false} />
          <ColumnSelect label="Ngày sinh" value={birthCol} onChange={setBirthCol} headers={headers} />
          <ColumnSelect label="Số CCCD" value={idCol} onChange={setIdCol} headers={headers} />
          <ColumnSelect label="Số tờ" value={sheetCol} onChange={setSheetCol} headers={headers} allowEmpty={false} />
          <ColumnSelect label="Số thửa chính" value={parcelCol} onChange={setParcelCol} headers={headers} allowEmpty={false} />
          <ColumnSelect label="Số thửa dự phòng" value={parcelFb} onChange={setParcelFb} headers={headers} />
          <ColumnSelect label="Diện tích" value={areaCol} onChange={setAreaCol} headers={headers} allowEmpty={false} />
          <ColumnSelect label="Xứ đồng" value={fieldCol} onChange={setFieldCol} headers={headers} />
          <div>
            <label className="field-label">Dòng bắt đầu dữ liệu</label>
            <input
              type="number"
              min={1}
              value={startRow}
              onChange={(e) => setStartRow(Math.max(1, Number(e.target.value) || 2))}
              className="field-input tabular-nums text-xs"
            />
          </div>
          <div>
            <label htmlFor="registration-end-row" className="field-label">Đến dòng (trống = hết)</label>
            <input id="registration-end-row" type="number" min={startRow} value={endRow}
              onChange={(e) => setEndRow(e.target.value)} className="field-input tabular-nums text-xs" />
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div>
            <label className="field-label">Mẫu Word (.docx) tùy chỉnh (trống = Mẫu 21 chuẩn)</label>
            <div className="flex gap-2">
              <input value={tplPath} onChange={(e) => setTplPath(e.target.value)} className="field-input flex-1 text-xs" />
              <button
                onClick={async () => {
                  const f = await pickFile("Chọn mẫu Word DDK", ["docx"]);
                  if (f) setTplPath(f);
                }}
                className="btn-secondary shrink-0"
              >
                Chọn
              </button>
            </div>
          </div>
          <div>
            <label className="field-label">Quy tắc đặt tên tệp đầu ra</label>
            <input value={pattern} onChange={(e) => setPattern(e.target.value)} className="field-input font-mono text-xs" />
          </div>
          <div>
            <label className="field-label">Thư mục xuất Đơn đăng ký</label>
            <div className="flex gap-2">
              <input value={outDir} onChange={(e) => setOutDir(e.target.value)} placeholder="Chọn thư mục..." className="field-input flex-1 text-xs" />
              <button
                onClick={async () => {
                  const d = await pickFolder("Chọn thư mục xuất DDK");
                  if (d) setOutDir(d);
                }}
                className="btn-secondary shrink-0"
              >
                Chọn
              </button>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-5 pt-1 text-xs" style={{ color: "var(--text-primary)" }}>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={generateSeparate} onChange={(e) => setGenerateSeparate(e.target.checked)} />
            Tạo từng file riêng cho từng thửa (khuyên dùng)
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={generateMerged} onChange={(e) => setGenerateMerged(e.target.checked)} />
            Tạo thêm 1 file Word gộp toàn bộ:
            <FieldHelp label="Tạo file Word gộp" tip={FIELD_HELP.ddkMerged} />
          </label>
          <input
            value={mergedFilename}
            disabled={!generateMerged}
            onChange={(e) => setMergedFilename(e.target.value)}
            className="field-input !w-52 !py-1 font-mono text-xs"
          />
        </div>

        {placeholders.length > 0 && (
          <div className="pt-2 border-t space-y-2" style={{ borderColor: "var(--border)" }}>
            <div className="text-xs font-semibold" style={{ color: "var(--text-primary)" }}>
              Điền cố định thêm cho các placeholder trong mẫu (nếu cần)
            </div>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
              {placeholders.map((ph) => (
                <div key={ph}>
                  <label className="field-label font-mono">{`{${ph}}`}</label>
                  <input
                    value={customValues[ph] ?? ""}
                    onChange={(e) => setCustomValues((prev) => ({ ...prev, [ph]: e.target.value }))}
                    placeholder="Tự điền hoặc nhập cố định"
                    className="field-input text-xs"
                  />
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      <div className="flex flex-wrap gap-2">
        <button onClick={handlePreview} disabled={busy || !workspace.source_excel || !workspace.sheet_name} className="btn-secondary">
          <Eye className="w-3.5 h-3.5" /> Bước 1: Xem trước danh sách thửa
        </button>
        <button onClick={runGenerate} disabled={busy || !previews.some((row) => row.valid) || !outDir.trim()} className="btn-primary">
          <Sparkles className="w-3.5 h-3.5" /> Bước 2: Tạo Đơn đăng ký
        </button>
      </div>

      {lastRegResult && (
        <div
          className="rounded-lg border px-3.5 py-2.5 text-xs flex flex-wrap items-center gap-2.5"
          style={{ backgroundColor: "var(--ok-soft)", borderColor: "var(--ok)", color: "var(--text-primary)" }}
        >
          <span>Xuất xong tại {lastRegResult.output_dir}</span>
          <button
            onClick={() => void api.invokeCommand("open_local_file", { path: lastRegResult.output_dir })}
            className="btn-secondary !py-1 text-xs"
          >
            <ExternalLink className="w-3.5 h-3.5" /> Mở thư mục
          </button>
          {lastRegResult.merged_file && (
            <button
              onClick={() => void api.invokeCommand("open_local_file", { path: lastRegResult.merged_file })}
              className="btn-secondary !py-1 text-xs"
            >
              <FileText className="w-3.5 h-3.5" /> Mở file Word gộp
            </button>
          )}
          <button
            onClick={() => void api.invokeCommand("open_local_file", { path: lastRegResult.log_xlsx })}
            className="btn-secondary !py-1 text-xs"
          >
            Mở Nhật ký Excel
          </button>
        </div>
      )}

      {previews.length > 0 && (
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
                  <th className="p-2.5">Dòng</th>
                  <th className="p-2.5">STT Hộ</th>
                  <th className="p-2.5">Họ và tên</th>
                  <th className="p-2.5">Tờ / Thửa</th>
                  <th className="p-2.5">Diện tích</th>
                  <th className="p-2.5">Trạng thái</th>
                </tr>
              </thead>
              <tbody className="divide-y" style={{ borderColor: "var(--border)" }}>
                {previews.map((r) => (
                  <tr key={r.source_row}>
                    <td className="p-2.5">{r.source_row}</td>
                    <td className="p-2.5">{r.household_id}</td>
                    <td className="p-2.5 font-medium">{r.full_name}</td>
                    <td className="p-2.5">
                      {r.sheet}/{r.parcel}
                    </td>
                    <td className="p-2.5">{r.area}</td>
                    <td className="p-2.5" style={{ color: r.valid ? "var(--ok)" : "var(--err)" }}>
                      {r.message || (r.valid ? "Hợp lệ" : "Thiếu dữ liệu")}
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

interface PlannedAction {
  id: number;
  source_path: string;
  source_name: string;
  matched_person: string;
  stt: string;
  sheet: string;
  parcel: string;
  target_name: string;
  target_path: string;
  status: string;
  issue: string;
  selected: boolean;
}

export function FileGeneratorView({ workspace, onUpdateWorkspace, onLog, onHandoff }: Stage2Props) {
  const [headers, setHeaders] = useState<HeaderColumn[]>([]);
  const [headerRow2, setHeaderRow2] = useState<number | null>(null);
  const [sttCol, setSttCol] = useState(workspace.source_mapping.household_stt || "A");
  const [nameCol, setNameCol] = useState(workspace.source_mapping.person_name || "B");
  const [sheetCol, setSheetCol] = useState(workspace.source_mapping.sheet_number || "D");
  const [parcelCol, setParcelCol] = useState(workspace.source_mapping.parcel_number || "E");

  const [srcDir, setSrcDir] = useState(workspace.generated_docs_dir || workspace.work_dir);
  const [outDir, setOutDir] = useState(workspace.output_dir || workspace.work_dir);
  const [prefix, setPrefix] = useState(workspace.prefix || "CHUACOGIAY");
  const [maDvhc, setMaDvhc] = useState(workspace.commune_code || "");
  const [suffix, setSuffix] = useState("DDK");
  const [template, setTemplate] = useState("{PREFIX}_{MA_DVHC}_{SO_TO}_{SO_THUA}-{HAU_TO}");
  const [recursive, setRecursive] = useState(false);
  const [overwrite, setOverwrite] = useState(false);

  const [plan, setPlan] = useState<{ ready_count: number; conflict_count: number; unmatched_count: number; actions: PlannedAction[] } | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { setPlan(null); }, [workspace.source_excel, workspace.sheet_name, workspace.header_row,
    headerRow2, sttCol, nameCol, sheetCol, parcelCol, srcDir, outDir, prefix, maDvhc, suffix, template, recursive, overwrite]);

  const previewPlan = async () => {
    setBusy(true);
    try {
      const res = await api.invokeCommand<{ ready_count: number; conflict_count: number; unmatched_count: number; actions: PlannedAction[] }>(
        "preview_file_rename",
        {
          config: {
            excel_path: workspace.source_excel,
            sheet_name: workspace.sheet_name,
            header_row: workspace.header_row,
            header_row_2: headerRow2,
            stt_column: sttCol,
            name_column: nameCol,
            sheet_column: sheetCol,
            parcel_column: parcelCol,
            source_dir: srcDir,
            output_dir: outDir,
            recursive,
            prefix,
            ma_dvhc: maDvhc,
            suffix,
            filename_template: template,
            overwrite,
          },
        },
      );
      setPlan(res);
      onLog(
        "file_generator",
        "info",
        `Dự kiến đổi tên: ${res.ready_count} tệp sẵn sàng, ${res.conflict_count} trùng tên, ${res.unmatched_count} chưa khớp.`,
      );
    } catch (e) {
      onLog("file_generator", "error", String(e));
    } finally {
      setBusy(false);
    }
  };

  const toggleAction = (id: number) => {
    setPlan((prev) =>
      prev
        ? {
            ...prev,
            actions: prev.actions.map((a) => (a.id === id ? { ...a, selected: !a.selected } : a)),
          }
        : null,
    );
  };

  const selectedCount = plan ? plan.actions.filter((a) => a.selected).length : 0;

  const execPlan = async () => {
    if (!plan) return;
    setBusy(true);
    try {
      const res = await api.invokeCommand<{ success: number; errors: string[]; output_dir: string }>("execute_file_rename", {
        actions: plan.actions,
        outputDir: outDir,
      });
      onLog("file_generator", "info", `Đã sao chép và đặt tên ${res.success} tệp (lỗi: ${res.errors.length}).`);
      onHandoff("hpnet_upload", { generated_docs_dir: res.output_dir });
    } catch (e) {
      onLog("file_generator", "error", String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5 max-w-6xl">
      <div className="pb-4 border-b" style={{ borderColor: "var(--border)" }}>
        <h2 className="text-lg font-bold tracking-tight" style={{ color: "var(--text-primary)" }}>
          Đặt tên hồ sơ tự động
        </h2>
        <p className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
          Đối chiếu tên chủ hộ & STT từ Excel với tệp Word/PDF gốc; xem trước bảng ánh xạ từng tệp trước khi sao chép hàng loạt.
        </p>
      </div>

      <ExcelSourceBar
        workspace={workspace}
        onUpdateWorkspace={onUpdateWorkspace}
        onHeadersLoaded={setHeaders}
        onLog={onLog}
        toolId="file_generator"
        showHeaderRow2
        headerRow2={headerRow2}
        onChangeHeaderRow2={setHeaderRow2}
      />

      <ToolProfileBar toolKey="file_generator" onLog={onLog}
        getCurrentState={() => ({ headerRow2, sttCol, nameCol, sheetCol, parcelCol, srcDir, outDir, prefix, maDvhc, suffix, template, recursive, overwrite })}
        onApplyProfile={(profile) => {
          setHeaderRow2(profile.headerRow2); setSttCol(profile.sttCol); setNameCol(profile.nameCol);
          setSheetCol(profile.sheetCol); setParcelCol(profile.parcelCol); setSrcDir(profile.srcDir); setOutDir(profile.outDir);
          setPrefix(profile.prefix); setMaDvhc(profile.maDvhc); setSuffix(profile.suffix); setTemplate(profile.template);
          setRecursive(profile.recursive); setOverwrite(profile.overwrite);
        }} />

      <section
        className="rounded-lg border p-4 space-y-4"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <ColumnSelect label="Cột STT Hộ" value={sttCol} onChange={setSttCol} headers={headers} help={FIELD_HELP.renameSecondaryKey} />
          <ColumnSelect label="Cột Họ tên" value={nameCol} onChange={setNameCol} headers={headers} allowEmpty={false} />
          <ColumnSelect label="Cột Số tờ" value={sheetCol} onChange={setSheetCol} headers={headers} allowEmpty={false} />
          <ColumnSelect label="Cột Số thửa" value={parcelCol} onChange={setParcelCol} headers={headers} allowEmpty={false} />
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div>
            <label className="field-label">Thư mục tệp nguồn</label>
            <div className="flex gap-2">
              <input value={srcDir} onChange={(e) => setSrcDir(e.target.value)} className="field-input flex-1 text-xs" />
              <button
                onClick={async () => {
                  const d = await pickFolder("Thư mục nguồn");
                  if (d) setSrcDir(d);
                }}
                className="btn-secondary shrink-0"
              >
                Chọn
              </button>
            </div>
          </div>
          <div>
            <label className="field-label">Thư mục đích</label>
            <div className="flex gap-2">
              <input value={outDir} onChange={(e) => setOutDir(e.target.value)} className="field-input flex-1 text-xs" />
              <button
                onClick={async () => {
                  const d = await pickFolder("Thư mục đích");
                  if (d) setOutDir(d);
                }}
                className="btn-secondary shrink-0"
              >
                Chọn
              </button>
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
          <div>
            <label className="field-label">Tiền tố (PREFIX)</label>
            <input value={prefix} onChange={(e) => setPrefix(e.target.value)} className="field-input text-xs" />
          </div>
          <div>
            <label className="field-label">Mã ĐVHC (MA_DVHC)</label>
            <input value={maDvhc} onChange={(e) => setMaDvhc(e.target.value)} className="field-input tabular-nums text-xs" />
          </div>
          <div>
            <label className="field-label">Hậu tố (nhiều hậu tố cách nhau bằng dấu phẩy)</label>
            <input value={suffix} onChange={(e) => setSuffix(e.target.value)} className="field-input text-xs" />
          </div>
          <div>
            <label className="field-label">Mẫu tên tệp đích</label>
            <input value={template} onChange={(e) => setTemplate(e.target.value)} className="field-input font-mono text-xs" />
          </div>
        </div>

        <div className="flex flex-wrap gap-5 text-xs" style={{ color: "var(--text-primary)" }}>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={recursive} onChange={(e) => setRecursive(e.target.checked)} />
            Quét cả thư mục con
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={overwrite} onChange={(e) => setOverwrite(e.target.checked)} />
            Ghi đè nếu tệp đích đã tồn tại
          </label>
        </div>
      </section>

      <div className="flex flex-wrap gap-2">
        <button onClick={previewPlan} disabled={busy || !workspace.source_excel || !srcDir || !outDir} className="btn-secondary">
          Xem trước kế hoạch đặt tên
        </button>
        {plan && (
          <>
            <button
              onClick={async () => {
                const out = await pickSaveFile("Xuất báo cáo kế hoạch đặt tên (CSV)", "BaoCao_DatTenHoSo.csv", ["csv"]);
                if (!out) return;
                try {
                  const p = await api.invokeCommand<string>("export_file_plan_csv_cmd", { actions: plan.actions, outputPath: out });
                  onLog("file_generator", "info", `Đã xuất báo cáo CSV tại ${p}`);
                } catch (e) {
                  onLog("file_generator", "error", String(e));
                }
              }}
              disabled={busy}
              className="btn-secondary"
            >
              <Download className="w-3.5 h-3.5" /> Xuất báo cáo CSV
            </button>
            <button onClick={execPlan} disabled={busy || selectedCount === 0} className="btn-primary">
              Thực hiện sao chép ({selectedCount} tệp đã chọn)
            </button>
          </>
        )}
      </div>

      {plan && (
        <section
          className="rounded-lg border overflow-hidden"
          style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
        >
          <div
            className="px-4 py-2 border-b text-xs flex flex-wrap gap-5 tabular-nums"
            style={{ backgroundColor: "var(--bg-subtle)", borderColor: "var(--border)" }}
          >
            <span style={{ color: "var(--ok)" }}>
              Sẵn sàng: <b>{plan.ready_count}</b>
            </span>
            <span style={{ color: "var(--warn)" }}>
              Trùng đích: <b>{plan.conflict_count}</b>
            </span>
            <span style={{ color: "var(--err)" }}>
              Chưa khớp hộ/thửa: <b>{plan.unmatched_count}</b>
            </span>
          </div>
          <div className="max-h-72 overflow-y-auto">
            <table className="w-full text-xs text-left tabular-nums">
              <thead
                className="sticky top-0 border-b"
                style={{ backgroundColor: "var(--bg-canvas)", borderColor: "var(--border)", color: "var(--text-secondary)" }}
              >
                <tr>
                  <th className="p-2.5">Chọn</th>
                  <th className="p-2.5">Tệp nguồn</th>
                  <th className="p-2.5">Chủ hộ khớp</th>
                  <th className="p-2.5">Tờ / Thửa</th>
                  <th className="p-2.5">Tên đích</th>
                  <th className="p-2.5">Trạng thái</th>
                </tr>
              </thead>
              <tbody className="divide-y" style={{ borderColor: "var(--border)" }}>
                {plan.actions.map((a) => (
                  <tr key={a.id}>
                    <td className="p-2.5">
                      <input type="checkbox" checked={a.selected} disabled={!['READY', 'CONFLICT'].includes(a.status)} onChange={() => toggleAction(a.id)} />
                    </td>
                    <td className="p-2.5 font-mono">{a.source_name}</td>
                    <td className="p-2.5">{a.matched_person || "—"}</td>
                    <td className="p-2.5">
                      {a.sheet ? `${a.sheet}/${a.parcel}` : "—"}
                    </td>
                    <td className="p-2.5 font-mono">{a.target_name || "—"}</td>
                    <td className="p-2.5" style={{ color: a.status === "READY" ? "var(--ok)" : "var(--warn)" }}>
                      {a.issue || a.status}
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
