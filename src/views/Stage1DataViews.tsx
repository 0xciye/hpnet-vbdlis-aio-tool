import { ArrowRight, CheckCircle2, Download, Plus, Save, Search, Trash2, Wand2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api, pickFile, pickFolder, pickSaveFile } from "../api";
import { ColumnSelect, ExcelSourceBar } from "../components/ExcelSourceBar";
import { FieldHelp } from "../components/FieldHelp";
import { FIELD_HELP } from "../lib/fieldHelpTexts";
import type {
  BuilderProcessResult,
  DuplicateScanResult,
  ExcelMappingProfile,
  FieldRuleOverride,
  HeaderColumn,
  TemplateSchemaDoc,
  ToolId,
  WorkspaceState,
} from "../types";

interface Stage1Props {
  workspace: WorkspaceState;
  onUpdateWorkspace: (patch: Partial<WorkspaceState>) => Promise<void>;
  onLog: (tool: string, level: "info" | "warn" | "error", msg: string) => void;
  onHandoff: (nextTool: ToolId, patch?: Partial<WorkspaceState>) => void;
}

const DEFAULT_PROFILE: ExcelMappingProfile = {
  profile_name: "Mặc định",
  commune_code: "",
  address: "",
  prefix: "CHUACOGIAY",
  entity_type: "Hộ gia đình",
  owner_value: "Chủ hộ",
  member_value: "Thành viên hộ gia đình",
  document_type: "Loại 5",
  item_2_template: "{PREFIX}_{MA_XA}_{SO_TO}_{SO_THUA}",
  item_49_template: "{PREFIX}_{MA_XA}_{SO_TO}_{SO_THUA}-TBXN.pdf, {PREFIX}_{MA_XA}_{SO_TO}_{SO_THUA}-DDK.pdf",
  location_fallback: "address",
  location_fallback_value: "",
  invalid_cccd_action: "keep",
  normalize_names: true,
  household_mode: true,
  keep_reference_sheets: false,
  source_mapping: {},
  field_rules: {},
};

function parentDirOf(filePath: string): string {
  const idx = Math.max(filePath.lastIndexOf("\\"), filePath.lastIndexOf("/"));
  return idx > 0 ? filePath.slice(0, idx) : "";
}

function guessColumn(headers: HeaderColumn[], patterns: RegExp[], fallback: string): string {
  for (const pat of patterns) {
    const found = headers.find((h) => pat.test(h.label.toLowerCase()));
    if (found) return found.letter;
  }
  return fallback;
}

export function DuplicateParcelView({ workspace, onUpdateWorkspace, onLog, onHandoff }: Stage1Props) {
  const [headers, setHeaders] = useState<HeaderColumn[]>([]);
  const [startRow, setStartRow] = useState<number>(Math.max(2, workspace.header_row + 1));
  const [nameCol, setNameCol] = useState(workspace.source_mapping.person_name || "B");
  const [sheetCol, setSheetCol] = useState(workspace.source_mapping.sheet_number || "D");
  const [parcelCol, setParcelCol] = useState(workspace.source_mapping.parcel_number || "E");
  const [areaCol, setAreaCol] = useState(workspace.source_mapping.area || "F");
  const [locCol, setLocCol] = useState(workspace.source_mapping.land_location || "G");
  const [clearStart, setClearStart] = useState("D");
  const [clearEnd, setClearEnd] = useState("G");
  const [showOnlyIssues, setShowOnlyIssues] = useState(true);
  const [scan, setScan] = useState<DuplicateScanResult | null>(null);
  const [selectedRows, setSelectedRows] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setStartRow(Math.max(2, workspace.header_row + 1));
  }, [workspace.header_row]);

  const handleHeadersLoaded = (cols: HeaderColumn[]) => {
    setHeaders(cols);
  };

  const autoDetectDupColumns = () => {
    if (headers.length === 0) return;
    const n = guessColumn(headers, [/họ.*tên|chủ.*hộ|tên/], nameCol);
    const s = guessColumn(headers, [/số\s*tờ|tờ\s*bđ/], sheetCol);
    const p = guessColumn(headers, [/số\s*thửa|thửa\s*bđ/], parcelCol);
    const a = guessColumn(headers, [/diện\s*tích/], areaCol);
    const l = guessColumn(headers, [/xứ\s*đồng|vị\s*trí|địa\s*danh/], locCol);
    setNameCol(n);
    setSheetCol(s);
    setParcelCol(p);
    setAreaCol(a);
    setLocCol(l);
    setClearStart(s);
    setClearEnd(l || a || p);
    onLog("duplicate_parcel", "info", "Đã tự nhận diện cột theo tiêu đề Excel.");
  };

  const runScan = async () => {
    setBusy(true);
    try {
      const res = await api.invokeCommand<DuplicateScanResult>("scan_duplicate_parcels", {
        config: {
          source: workspace.source_excel,
          sheet_name: workspace.sheet_name,
          start_row: startRow,
          name_column: nameCol,
          sheet_column: sheetCol,
          parcel_column: parcelCol,
          area_column: areaCol,
          location_column: locCol,
          clear_start_column: clearStart,
          clear_end_column: clearEnd,
        },
      });
      setScan(res);
      setSelectedRows(res.records.filter((r) => r.selected).map((r) => r.row));
      onLog(
        "duplicate_parcel",
        "info",
        `Đã quét ${res.total_rows_scanned} dòng: ${res.exact_duplicate_rows} dòng trùng chính xác, ${res.conflict_rows} dòng xung đột cần xem.`,
      );
    } catch (e) {
      onLog("duplicate_parcel", "error", String(e));
    } finally {
      setBusy(false);
    }
  };

  const exportReportOnly = async () => {
    if (!scan) return;
    const out = await pickSaveFile("Xuất báo cáo thửa đất trùng", "BaoCao_ThuaTrung.xlsx", ["xlsx"]);
    if (!out) return;
    setBusy(true);
    try {
      const path = await api.invokeCommand<string>("export_duplicate_report_cmd", { scan, outputPath: out });
      onLog("duplicate_parcel", "info", `Đã xuất báo cáo kiểm tra tại ${path}`);
    } catch (e) {
      onLog("duplicate_parcel", "error", String(e));
    } finally {
      setBusy(false);
    }
  };

  const applyCleanup = async () => {
    if (!scan) return;
    const out = await pickSaveFile("Lưu Excel đã làm sạch thửa trùng", "Excel_DaLamSach.xlsx", ["xlsx"]);
    if (!out) return;
    setBusy(true);
    try {
      const res = await api.invokeCommand<{ output_path: string; backup_path: string; cleared_rows: number[] }>(
        "execute_duplicate_cleanup",
        {
          scan,
          outputPath: out,
          selectedRows,
        },
      );
      onLog(
        "duplicate_parcel",
        "info",
        `Đã xóa ${res.cleared_rows.length} dòng trùng tại ${res.output_path} (Bản sao lưu gốc: ${res.backup_path})`,
      );
      onHandoff("excel_builder", { source_excel: res.output_path });
    } catch (e) {
      onLog("duplicate_parcel", "error", String(e));
    } finally {
      setBusy(false);
    }
  };

  const visibleRecords = useMemo(() => {
    if (!scan) return [];
    return showOnlyIssues ? scan.records.filter((r) => r.status !== "OK") : scan.records;
  }, [scan, showOnlyIssues]);

  const selectableRows = useMemo(
    () => (scan ? scan.records.filter((r) => r.status === "EXACT_DUPLICATE").map((r) => r.row) : []),
    [scan],
  );

  return (
    <div className="space-y-5 max-w-6xl">
      <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b" style={{ borderColor: "var(--border)" }}>
        <div>
          <h2 className="text-lg font-bold tracking-tight" style={{ color: "var(--text-primary)" }}>
            Kiểm tra thửa đất trùng
          </h2>
          <p className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
            Chọn trực tiếp tệp Excel hoặc dùng tệp Workspace; giữ nguyên dòng Tổng diện tích và tự sao lưu bản gốc trước khi xóa trùng.
          </p>
        </div>
        <button onClick={() => onHandoff("excel_builder")} className="btn-secondary">
          Sang Chuẩn bị VBDLIS <ArrowRight className="w-3.5 h-3.5" />
        </button>
      </div>

      <ExcelSourceBar
        workspace={workspace}
        onUpdateWorkspace={onUpdateWorkspace}
        onHeadersLoaded={handleHeadersLoaded}
        onLog={onLog}
        toolId="duplicate_parcel"
      />

      <section
        className="rounded-lg border p-4 grid grid-cols-2 sm:grid-cols-4 md:grid-cols-8 gap-3"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        <div>
          <label className="field-label">Dòng bắt đầu</label>
          <input
            type="number"
            min={1}
            value={startRow}
            onChange={(e) => setStartRow(Math.max(1, Number(e.target.value) || 2))}
            className="field-input tabular-nums text-xs"
          />
        </div>
        <ColumnSelect label="Cột Họ tên" value={nameCol} onChange={setNameCol} headers={headers} allowEmpty={false} />
        <ColumnSelect label="Cột Số tờ" value={sheetCol} onChange={setSheetCol} headers={headers} allowEmpty={false} />
        <ColumnSelect label="Cột Số thửa" value={parcelCol} onChange={setParcelCol} headers={headers} allowEmpty={false} />
        <ColumnSelect label="Cột Diện tích" value={areaCol} onChange={setAreaCol} headers={headers} />
        <ColumnSelect label="Cột Xứ đồng" value={locCol} onChange={setLocCol} headers={headers} />
        <ColumnSelect label="Xóa từ cột" value={clearStart} onChange={setClearStart} headers={headers} allowEmpty={false} help={FIELD_HELP.dupClearRange} />
        <ColumnSelect label="Đến cột" value={clearEnd} onChange={setClearEnd} headers={headers} allowEmpty={false} help={FIELD_HELP.dupClearRange} />
      </section>

      <div className="flex flex-wrap items-center gap-2">
        <button onClick={autoDetectDupColumns} disabled={headers.length === 0} className="btn-secondary">
          <Wand2 className="w-3.5 h-3.5" /> Tự nhận diện cột
        </button>
        <button onClick={runScan} disabled={busy || !workspace.source_excel || !workspace.sheet_name} className="btn-secondary">
          <Search className="w-3.5 h-3.5" /> Quét xem trước thửa trùng
        </button>
        {scan && (
          <>
            <button onClick={exportReportOnly} disabled={busy} className="btn-secondary">
              <Download className="w-3.5 h-3.5" /> Xuất báo cáo (.xlsx)
            </button>
            <button onClick={applyCleanup} disabled={busy || selectedRows.length === 0} className="btn-primary">
              <CheckCircle2 className="w-3.5 h-3.5" /> Áp dụng làm sạch ({selectedRows.length} dòng)
            </button>
          </>
        )}
      </div>

      {scan && (
        <section
          className="rounded-lg border overflow-hidden"
          style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
        >
          <div
            className="px-4 py-2.5 border-b text-xs flex flex-wrap items-center justify-between gap-4 tabular-nums"
            style={{ backgroundColor: "var(--bg-subtle)", borderColor: "var(--border)" }}
          >
            <div className="flex flex-wrap gap-5">
              <span>
                Tổng dòng quét: <b>{scan.total_rows_scanned}</b>
              </span>
              <span style={{ color: "var(--warn)" }}>
                Trùng chính xác: <b>{scan.exact_duplicate_rows}</b>
              </span>
              <span style={{ color: "var(--err)" }}>
                Cần kiểm tra (khác diện tích/xứ đồng): <b>{scan.conflict_rows}</b>
              </span>
            </div>
            <div className="flex items-center gap-3">
              {selectableRows.length > 0 && (
                <button
                  onClick={() =>
                    setSelectedRows((cur) => (cur.length === selectableRows.length ? [] : selectableRows))
                  }
                  className="underline hover:opacity-80"
                >
                  {selectedRows.length === selectableRows.length ? "Bỏ chọn tất cả" : "Chọn tất cả dòng trùng"}
                </button>
              )}
              <label className="flex items-center gap-1.5 cursor-pointer">
                <input
                  type="checkbox"
                  checked={showOnlyIssues}
                  onChange={(e) => setShowOnlyIssues(e.target.checked)}
                />
                Chỉ hiện dòng trùng / lỗi
              </label>
            </div>
          </div>
          <div className="max-h-80 overflow-y-auto">
            <table className="w-full text-xs text-left tabular-nums">
              <thead
                className="sticky top-0 border-b"
                style={{ backgroundColor: "var(--bg-canvas)", borderColor: "var(--border)", color: "var(--text-secondary)" }}
              >
                <tr>
                  <th className="p-2.5">Chọn</th>
                  <th className="p-2.5">Hộ</th>
                  <th className="p-2.5">Chủ hộ</th>
                  <th className="p-2.5">Dòng</th>
                  <th className="p-2.5">Tờ</th>
                  <th className="p-2.5">Thửa</th>
                  <th className="p-2.5">Diện tích</th>
                  <th className="p-2.5">Xứ đồng</th>
                  <th className="p-2.5">Trạng thái</th>
                  <th className="p-2.5">Hành động</th>
                  <th className="p-2.5">Trùng với dòng</th>
                </tr>
              </thead>
              <tbody className="divide-y" style={{ borderColor: "var(--border)" }}>
                {visibleRecords.map((r) => (
                  <tr key={`${r.household}-${r.row}`}>
                    <td className="p-2.5">
                      <input
                        type="checkbox"
                        disabled={r.status !== "EXACT_DUPLICATE"}
                        checked={selectedRows.includes(r.row)}
                        onChange={(e) =>
                          setSelectedRows((prev) =>
                            e.target.checked ? [...prev, r.row] : prev.filter((x) => x !== r.row),
                          )
                        }
                      />
                    </td>
                    <td className="p-2.5">{r.household}</td>
                    <td className="p-2.5 font-medium">{r.owner_name}</td>
                    <td className="p-2.5">{r.row}</td>
                    <td className="p-2.5">{r.sheet}</td>
                    <td className="p-2.5">{r.parcel}</td>
                    <td className="p-2.5">{r.area ?? ""}</td>
                    <td className="p-2.5">{r.location}</td>
                    <td
                      className="p-2.5 font-medium"
                      style={{
                        color:
                          r.status === "EXACT_DUPLICATE"
                            ? "var(--warn)"
                            : r.status === "OK"
                              ? "var(--ok)"
                              : "var(--err)",
                      }}
                    >
                      {r.status}
                    </td>
                    <td className="p-2.5">{r.action}</td>
                    <td className="p-2.5" style={{ color: "var(--text-secondary)" }}>
                      {r.related_rows.join(", ")}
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

type BuilderTab = "source" | "mapping" | "vbdlis" | "rules" | "export";

export function ExcelBuilderView({ workspace, onUpdateWorkspace, onLog, onHandoff }: Stage1Props) {
  const [headerRow2, setHeaderRow2] = useState<number | null>(null);
  const [skipInvalidData, setSkipInvalidData] = useState(true);
  const [tab, setTab] = useState<BuilderTab>("source");
  const [headers, setHeaders] = useState<HeaderColumn[]>([]);
  const [profiles, setProfiles] = useState<Record<string, ExcelMappingProfile>>({});
  const [schema, setSchema] = useState<TemplateSchemaDoc | null>(null);
  const [profileName, setProfileName] = useState(workspace.profile_name || "Mặc định");
  const [ruleSearch, setRuleSearch] = useState("");

  const [sttCol, setSttCol] = useState(workspace.source_mapping.household_stt || "A");
  const [nameCol, setNameCol] = useState(workspace.source_mapping.person_name || "B");
  const [cccdCol, setCccdCol] = useState(workspace.source_mapping.cccd || "C");
  const [birthCol, setBirthCol] = useState(workspace.source_mapping.birth_date || "");
  const [sheetCol, setSheetCol] = useState(workspace.source_mapping.sheet_number || "D");
  const [parcelCol, setParcelCol] = useState(workspace.source_mapping.parcel_number || "E");
  const [areaCol, setAreaCol] = useState(workspace.source_mapping.area || "F");
  const [locCol, setLocCol] = useState(workspace.source_mapping.land_location || "");
  const [gcnIssueNum, setGcnIssueNum] = useState("");
  const [gcnIssueDate, setGcnIssueDate] = useState("");
  const [gcnRegNum, setGcnRegNum] = useState("");
  const [gcnType, setGcnType] = useState("");
  const [gcnAuth, setGcnAuth] = useState("");

  const [entityType, setEntityType] = useState(DEFAULT_PROFILE.entity_type);
  const [ownerValue, setOwnerValue] = useState(DEFAULT_PROFILE.owner_value);
  const [memberValue, setMemberValue] = useState(DEFAULT_PROFILE.member_value);
  const [documentType, setDocumentType] = useState(DEFAULT_PROFILE.document_type);
  const [item2Tpl, setItem2Tpl] = useState(DEFAULT_PROFILE.item_2_template);
  const [item49Tpl, setItem49Tpl] = useState(DEFAULT_PROFILE.item_49_template);
  const [locFallback, setLocFallback] = useState("address");
  const [locFallbackVal, setLocFallbackVal] = useState("");
  const [invalidCccdAction, setInvalidCccdAction] = useState("keep");
  const [normalizeNames, setNormalizeNames] = useState(true);
  const [householdMode, setHouseholdMode] = useState(true);
  const [keepRefSheets, setKeepRefSheets] = useState(false);
  const [customTplPath, setCustomTplPath] = useState("");

  const [fieldRules, setFieldRules] = useState<Record<string, FieldRuleOverride>>({
    MUC_29: {
      mode: "fixed",
      source: "",
      default: "Đến ngày 01 tháng 8 năm 2074",
      transformer: "",
      fallback: "",
      required: true,
      condition: "",
    },
  });

  const [outDir, setOutDir] = useState(workspace.work_dir || parentDirOf(workspace.source_excel));
  const [outName, setOutName] = useState("VBDLIS_Output.xlsx");
  const [preview, setPreview] = useState<BuilderProcessResult | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!outDir.trim()) {
      const fallback = workspace.work_dir || parentDirOf(workspace.source_excel);
      if (fallback) setOutDir(fallback);
    }
  }, [workspace.work_dir, workspace.source_excel, outDir]);

  useEffect(() => {
    api.invokeCommand<Record<string, ExcelMappingProfile>>("load_vbdlis_profiles").then(setProfiles).catch(() => {});
    api.invokeCommand<TemplateSchemaDoc>("get_vbdlis_schema").then(setSchema).catch(() => {});
  }, []);

  const applyProfileData = (p: ExcelMappingProfile) => {
    setProfileName(p.profile_name);
    setEntityType(p.entity_type);
    setOwnerValue(p.owner_value);
    setMemberValue(p.member_value);
    setDocumentType(p.document_type);
    setItem2Tpl(p.item_2_template);
    setItem49Tpl(p.item_49_template);
    setLocFallback(p.location_fallback || "address");
    setLocFallbackVal(p.location_fallback_value || "");
    setInvalidCccdAction(p.invalid_cccd_action || "keep");
    setHeaderRow2(p.source_header_row_2 ?? null);
    setSkipInvalidData(p.skip_invalid_data ?? true);
    setNormalizeNames(p.normalize_names);
    setHouseholdMode(p.household_mode);
    setKeepRefSheets(p.keep_reference_sheets);
    if (p.source_mapping) {
      if (p.source_mapping.household_stt !== undefined) setSttCol(p.source_mapping.household_stt);
      if (p.source_mapping.person_name !== undefined) setNameCol(p.source_mapping.person_name);
      if (p.source_mapping.cccd !== undefined) setCccdCol(p.source_mapping.cccd);
      if (p.source_mapping.birth_date !== undefined) setBirthCol(p.source_mapping.birth_date);
      if (p.source_mapping.sheet_number !== undefined) setSheetCol(p.source_mapping.sheet_number);
      if (p.source_mapping.parcel_number !== undefined) setParcelCol(p.source_mapping.parcel_number);
      if (p.source_mapping.area !== undefined) setAreaCol(p.source_mapping.area);
      if (p.source_mapping.land_location !== undefined) setLocCol(p.source_mapping.land_location);
    }
    if (p.field_rules && Object.keys(p.field_rules).length > 0) {
      setFieldRules(p.field_rules);
    }
    if (p.commune_code || p.address || p.prefix) {
      void onUpdateWorkspace({
        commune_code: p.commune_code || workspace.commune_code,
        address: p.address || workspace.address,
        prefix: p.prefix || workspace.prefix,
        profile_name: p.profile_name,
      });
    }
  };

  const buildProfile = (): ExcelMappingProfile => ({
    source_header_row_2: headerRow2,
    skip_invalid_data: skipInvalidData,
    profile_name: profileName.trim() || "Mặc định",
    commune_code: workspace.commune_code,
    address: workspace.address,
    prefix: workspace.prefix || "CHUACOGIAY",
    entity_type: entityType,
    owner_value: ownerValue,
    member_value: memberValue,
    document_type: documentType,
    item_2_template: item2Tpl,
    item_49_template: item49Tpl,
    location_fallback: locFallback,
    location_fallback_value: locFallbackVal,
    invalid_cccd_action: invalidCccdAction,
    normalize_names: normalizeNames,
    household_mode: householdMode,
    keep_reference_sheets: keepRefSheets,
    custom_template_path: customTplPath,
    source_mapping: {
      household_stt: sttCol,
      person_name: nameCol,
      cccd: cccdCol,
      birth_date: birthCol,
      sheet_number: sheetCol,
      parcel_number: parcelCol,
      area: areaCol,
      land_location: locCol,
      gcn_issue_number: gcnIssueNum,
      gcn_issue_date: gcnIssueDate,
      gcn_registry_number: gcnRegNum,
      gcn_type: gcnType,
      gcn_authority: gcnAuth,
    },
    field_rules: fieldRules,
  });

  const previewInputKey = JSON.stringify([workspace.source_excel, workspace.sheet_name, workspace.header_row, buildProfile()]);
  useEffect(() => { setPreview(null); }, [previewInputKey]);

  const autoDetectColumns = () => {
    if (headers.length === 0) return;
    setSttCol(guessColumn(headers, [/stt|thứ tự hộ/], sttCol));
    setNameCol(guessColumn(headers, [/họ.*tên|chủ.*hộ|họ và tên/], nameCol));
    setCccdCol(guessColumn(headers, [/cccd|cmnd|căn cước|định danh/], cccdCol));
    setBirthCol(guessColumn(headers, [/ngày.*sinh|năm.*sinh/], birthCol));
    setSheetCol(guessColumn(headers, [/số\s*tờ|tờ\s*bđ/], sheetCol));
    setParcelCol(guessColumn(headers, [/số\s*thửa|thửa\s*bđ/], parcelCol));
    setAreaCol(guessColumn(headers, [/diện\s*tích/], areaCol));
    setLocCol(guessColumn(headers, [/xứ\s*đồng|vị\s*trí|địa\s*danh/], locCol));
    onLog("excel_builder", "info", "Đã tự nhận diện cột theo tiêu đề Excel.");
  };

  const handleSaveProfile = async () => {
    try {
      const updated = await api.invokeCommand<Record<string, ExcelMappingProfile>>("save_vbdlis_profile", {
        profile: buildProfile(),
      });
      setProfiles(updated);
      onLog("excel_builder", "info", `Đã lưu hồ sơ cấu hình "${profileName}".`);
    } catch (e) {
      onLog("excel_builder", "error", String(e));
    }
  };

  const handleDeleteProfile = async () => {
    try {
      const updated = await api.invokeCommand<Record<string, ExcelMappingProfile>>("delete_vbdlis_profile", {
        profileName,
      });
      setProfiles(updated);
      onLog("excel_builder", "info", `Đã xóa hồ sơ cấu hình "${profileName}".`);
    } catch (e) {
      onLog("excel_builder", "error", String(e));
    }
  };

  const handleProcess = async () => {
    setBusy(true);
    try {
      const profile = buildProfile();
      await onUpdateWorkspace({ source_mapping: profile.source_mapping });
      const res = await api.invokeCommand<BuilderProcessResult>("preview_vbdlis_excel", {
        sourceExcel: workspace.source_excel,
        sheetName: workspace.sheet_name,
        headerRow: workspace.header_row,
        profile,
      });
      setPreview(res);
      setTab("export");
      onLog(
        "excel_builder",
        res.can_export ? "info" : "warn",
        `Đã chuẩn hóa ${res.rows.length} dòng hồ sơ (${res.issues.length} lưu ý).`,
      );
    } catch (e) {
      onLog("excel_builder", "error", String(e));
    } finally {
      setBusy(false);
    }
  };

  const handleExport = async () => {
    if (!preview) return;
    const targetDir = (outDir || workspace.work_dir || parentDirOf(workspace.source_excel)).trim();
    if (!targetDir) {
      onLog("excel_builder", "error", "Vui lòng chọn Thư mục xuất tệp VBDLIS trước khi xuất.");
      setTab("export");
      return;
    }
    setBusy(true);
    try {
      const res = await api.invokeCommand<{ output_path: string; report_path: string; verification_pass: boolean }>(
        "export_vbdlis_workbook",
        {
          result: preview,
          profile: buildProfile(),
          outputDir: targetDir,
          outputFilename: outName,
        },
      );
      onLog(
        "excel_builder",
        "info",
        `Đã xuất bảng VBDLIS (${res.verification_pass ? "Đạt kiểm tra" : "Cần rà soát"}): ${res.output_path}`,
      );
      onHandoff("notice_builder", { vbdlis_upload_excel: res.output_path });
    } catch (e) {
      onLog("excel_builder", "error", String(e));
    } finally {
      setBusy(false);
    }
  };

  const filteredSchema = useMemo(() => {
    if (!schema) return [];
    const q = ruleSearch.trim().toLowerCase();
    if (!q) return schema.fields;
    return schema.fields.filter(
      (f) =>
        f.field_id.toLowerCase().includes(q) ||
        f.name.toLowerCase().includes(q) ||
        f.column.toLowerCase().includes(q) ||
        f.item.toLowerCase().includes(q),
    );
  }, [schema, ruleSearch]);

  const updateRule = (fieldId: string, base: TemplateSchemaDoc["fields"][number], patch: Partial<FieldRuleOverride>) => {
    setFieldRules((prev) => {
      const current = prev[fieldId] ?? {
        mode: base.mode,
        source: base.source,
        default: base.default,
        transformer: base.transformer,
        fallback: base.fallback,
        required: base.required,
        condition: base.condition,
      };
      return { ...prev, [fieldId]: { ...current, ...patch } };
    });
  };

  const tabs: Array<[BuilderTab, string]> = [
    ["source", "1. Nguồn & Hồ sơ"],
    ["mapping", "2. Ánh xạ cột"],
    ["vbdlis", "3. Cấu hình VBDLIS"],
    ["rules", `4. Quy tắc ${schema?.fields.length ?? 61} trường`],
    ["export", "5. Kiểm tra & Xuất"],
  ];

  return (
    <div className="space-y-5 max-w-6xl">
      <div className="flex flex-wrap items-start justify-between gap-3 pb-4 border-b" style={{ borderColor: "var(--border)" }}>
        <div>
          <h2 className="text-lg font-bold tracking-tight" style={{ color: "var(--text-primary)" }}>
            Chuẩn bị hồ sơ VBDLIS (61 cột)
          </h2>
          <p className="text-xs mt-1" style={{ color: "var(--text-secondary)" }}>
            Hỗ trợ Profile cấu hình, ánh xạ cột theo tên tiêu đề Excel, quy tắc 61 cột VBDLIS và tự suy giới tính từ CCCD.
          </p>
        </div>
        <button onClick={() => onHandoff("notice_builder")} className="btn-secondary">
          Sang Tạo TBXN (Mẫu 22) <ArrowRight className="w-3.5 h-3.5" />
        </button>
      </div>

      <ExcelSourceBar
        workspace={workspace}
        onUpdateWorkspace={onUpdateWorkspace}
        onHeadersLoaded={setHeaders}
        onLog={onLog}
        toolId="excel_builder"
        showHeaderRow2
        headerRow2={headerRow2}
        onChangeHeaderRow2={setHeaderRow2}
      />

      <div className="flex flex-wrap gap-1.5 border-b pb-2" style={{ borderColor: "var(--border)" }}>
        {tabs.map(([id, label]) => (
          <button
            key={id}
            onClick={() => setTab(id)}
            className="px-3 py-1.5 rounded-md text-xs font-medium transition-colors"
            style={{
              backgroundColor: tab === id ? "var(--accent-soft)" : "transparent",
              color: tab === id ? "var(--accent)" : "var(--text-secondary)",
              border: tab === id ? "1px solid var(--accent-border)" : "1px solid transparent",
            }}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "source" && (
        <section
          className="rounded-lg border p-4 space-y-4"
          style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
        >
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
            <div>
              <label className="field-label inline-flex items-center">
                Nạp hồ sơ cấu hình có sẵn
                <FieldHelp label="Hồ sơ cấu hình (Profile)" tip={FIELD_HELP.vbdlisProfile} />
              </label>
              <select
                value={profileName}
                onChange={(e) => {
                  const chosen = profiles[e.target.value];
                  setProfileName(e.target.value);
                  if (chosen) applyProfileData(chosen);
                }}
                className="field-input text-xs"
              >
                {Object.keys(profiles).length === 0 && <option value="Mặc định">Mặc định</option>}
                {Object.keys(profiles).map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="field-label">Tên hồ sơ để lưu mới / ghi đè</label>
              <input value={profileName} onChange={(e) => setProfileName(e.target.value)} className="field-input text-xs" />
            </div>
            <div className="flex gap-2">
              <button onClick={handleSaveProfile} className="btn-secondary">
                <Save className="w-3.5 h-3.5" /> Lưu Profile
              </button>
              <button onClick={handleDeleteProfile} className="btn-secondary" title="Xóa Profile tùy chỉnh">
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div>
              <label className="field-label inline-flex items-center">
                Mã ĐVHC cấp xã (5 chữ số)
                <FieldHelp label="Mã ĐVHC cấp xã" tip={FIELD_HELP.vbdlisCommuneCode} />
              </label>
              <input
                value={workspace.commune_code}
                onChange={(e) => void onUpdateWorkspace({ commune_code: e.target.value })}
                placeholder="Ví dụ: 10930"
                className="field-input tabular-nums text-xs"
              />
            </div>
            <div>
              <label className="field-label">Tiền tố hồ sơ (Prefix)</label>
              <input
                value={workspace.prefix}
                onChange={(e) => void onUpdateWorkspace({ prefix: e.target.value })}
                className="field-input text-xs"
              />
            </div>
            <div>
              <label className="field-label">Địa chỉ mặc định (Mục 11 & fallback xứ đồng)</label>
              <input
                value={workspace.address}
                onChange={(e) => void onUpdateWorkspace({ address: e.target.value })}
                className="field-input text-xs"
              />
            </div>
          </div>

          <div>
            <label className="field-label">Tệp biểu mẫu VBDLIS (.xlsx) tùy chỉnh (để trống = dùng biểu mẫu 61 cột chuẩn)</label>
            <div className="flex gap-2">
              <input
                value={customTplPath}
                onChange={(e) => setCustomTplPath(e.target.value)}
                placeholder="Mặc định dùng BieuMauThuThapThongTinGiayChungNhan.xlsx đóng gói sẵn..."
                className="field-input flex-1 text-xs"
              />
              <button
                onClick={async () => {
                  const f = await pickFile("Chọn biểu mẫu VBDLIS (.xlsx)", ["xlsx"]);
                  if (f) setCustomTplPath(f);
                }}
                className="btn-secondary shrink-0"
              >
                Chọn .xlsx
              </button>
            </div>
          </div>
        </section>
      )}

      {tab === "mapping" && (
        <section
          className="rounded-lg border p-4 space-y-4"
          style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
        >
          <div className="flex items-center justify-between">
            <div className="text-xs font-semibold" style={{ color: "var(--text-primary)" }}>
              Ánh xạ 8 cột dữ liệu chính từ Excel nguồn
            </div>
            <button onClick={autoDetectColumns} disabled={headers.length === 0} className="btn-secondary !py-1 text-xs">
              <Wand2 className="w-3.5 h-3.5" /> Tự nhận diện theo tiêu đề
            </button>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <ColumnSelect label="STT Hộ" value={sttCol} onChange={setSttCol} headers={headers} />
            <ColumnSelect label="Họ và tên" value={nameCol} onChange={setNameCol} headers={headers} allowEmpty={false} />
            <ColumnSelect label="Số CCCD / CMND" value={cccdCol} onChange={setCccdCol} headers={headers} allowEmpty={false} />
            <ColumnSelect label="Ngày sinh" value={birthCol} onChange={setBirthCol} headers={headers} />
            <ColumnSelect label="Số tờ bản đồ" value={sheetCol} onChange={setSheetCol} headers={headers} allowEmpty={false} />
            <ColumnSelect label="Số thửa" value={parcelCol} onChange={setParcelCol} headers={headers} allowEmpty={false} />
            <ColumnSelect label="Diện tích" value={areaCol} onChange={setAreaCol} headers={headers} allowEmpty={false} />
            <ColumnSelect label="Xứ đồng / Vị trí" value={locCol} onChange={setLocCol} headers={headers} />
          </div>

          <div className="pt-3 border-t" style={{ borderColor: "var(--border)" }}>
            <div className="text-xs font-semibold mb-2.5" style={{ color: "var(--text-primary)" }}>
              Cột thông tin Giấy chứng nhận (nếu đã cấp GCN — tùy chọn)
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
              <ColumnSelect label="Số phát hành GCN" value={gcnIssueNum} onChange={setGcnIssueNum} headers={headers} />
              <ColumnSelect label="Ngày cấp GCN" value={gcnIssueDate} onChange={setGcnIssueDate} headers={headers} />
              <ColumnSelect label="Số vào sổ" value={gcnRegNum} onChange={setGcnRegNum} headers={headers} />
              <ColumnSelect label="Loại GCN" value={gcnType} onChange={setGcnType} headers={headers} />
              <ColumnSelect label="Cơ quan cấp" value={gcnAuth} onChange={setGcnAuth} headers={headers} />
            </div>
          </div>
        </section>
      )}

      {tab === "vbdlis" && (
        <section
          className="rounded-lg border p-4 space-y-4"
          style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
        >
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
            <div>
              <label className="field-label">Loại đối tượng (Mục 13)</label>
              <input value={entityType} onChange={(e) => setEntityType(e.target.value)} className="field-input text-xs" />
            </div>
            <div>
              <label className="field-label">Giá trị Chủ hộ</label>
              <input value={ownerValue} onChange={(e) => setOwnerValue(e.target.value)} className="field-input text-xs" />
            </div>
            <div>
              <label className="field-label">Giá trị Thành viên</label>
              <input value={memberValue} onChange={(e) => setMemberValue(e.target.value)} className="field-input text-xs" />
            </div>
            <div>
              <label className="field-label">Loại giấy tờ nhân thân (Mục 7)</label>
              <input value={documentType} onChange={(e) => setDocumentType(e.target.value)} className="field-input text-xs" />
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div>
              <label className="field-label">Mẫu tên hồ sơ (Mục 2)</label>
              <input value={item2Tpl} onChange={(e) => setItem2Tpl(e.target.value)} className="field-input font-mono text-xs" />
            </div>
            <div>
              <label className="field-label">Mẫu tên file đính kèm (Mục 49)</label>
              <input value={item49Tpl} onChange={(e) => setItem49Tpl(e.target.value)} className="field-input font-mono text-xs" />
            </div>
          </div>

          <div className="flex flex-wrap gap-1.5 text-[11px]" style={{ color: "var(--text-secondary)" }}>
            <span>Biến mẫu hỗ trợ:</span>
            {["{PREFIX}", "{MA_XA}", "{SO_TO}", "{SO_THUA}", "{GCN}", "{HO_TEN}", "{STT}"].map((tok) => (
              <button
                key={tok}
                onClick={() => setItem49Tpl((v) => `${v}${tok}`)}
                className="px-1.5 py-0.5 rounded border font-mono hover:opacity-80"
                style={{ borderColor: "var(--border)", backgroundColor: "var(--bg-subtle)" }}
              >
                + {tok}
              </button>
            ))}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <div>
              <label className="field-label">Khi trống Xứ đồng</label>
              <select value={locFallback} onChange={(e) => setLocFallback(e.target.value)} className="field-input text-xs">
                <option value="address">Lấy địa chỉ mặc định</option>
                <option value="value">Dùng giá trị cố định</option>
                <option value="blank">Để trống</option>
              </select>
            </div>
            <div>
              <label className="field-label">Giá trị fallback Xứ đồng</label>
              <input
                value={locFallbackVal}
                onChange={(e) => setLocFallbackVal(e.target.value)}
                disabled={locFallback !== "value"}
                className="field-input text-xs"
              />
            </div>
            <div>
              <label className="field-label">Khi CCCD/CMND sai độ dài</label>
              <select
                value={invalidCccdAction}
                onChange={(e) => setInvalidCccdAction(e.target.value)}
                className="field-input text-xs"
              >
                <option value="keep">Giữ nguyên và cảnh báo</option>
                <option value="error">Chặn xuất nếu lỗi</option>
                <option value="blank">Xóa trống giá trị sai</option>
              </select>
            </div>
          </div>

          <div className="flex flex-wrap gap-5 text-xs pt-1" style={{ color: "var(--text-primary)" }}>
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={householdMode} onChange={(e) => setHouseholdMode(e.target.checked)} />
              Gom theo hộ (cùng STT hộ ghép nhiều thửa & người)
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={normalizeNames} onChange={(e) => setNormalizeNames(e.target.checked)} />
              Viết HOA và chuẩn hóa khoảng trắng Họ tên
            </label>
            <label className="flex items-center gap-2 text-xs cursor-pointer">
              <input type="checkbox" checked={skipInvalidData} onChange={(e) => setSkipInvalidData(e.target.checked)} />
              Bỏ qua thửa xung đột giữa các hộ; bỏ chọn để dừng xuất và yêu cầu xử lý
            </label>
            <label className="flex items-center gap-2 cursor-pointer">
              <input type="checkbox" checked={keepRefSheets} onChange={(e) => setKeepRefSheets(e.target.checked)} />
              Giữ các sheet danh mục tham chiếu trong tệp xuất
            </label>
          </div>
        </section>
      )}

      {tab === "rules" && (
        <section
          className="rounded-lg border overflow-hidden"
          style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
        >
          <div className="p-3 border-b flex flex-wrap items-center justify-between gap-3" style={{ borderColor: "var(--border)" }}>
            <input
              value={ruleSearch}
              onChange={(e) => setRuleSearch(e.target.value)}
              placeholder="Tìm theo mã cột (VD: MUC_29, AD, tên trường)..."
              className="field-input max-w-sm text-xs"
            />
            <span className="text-xs" style={{ color: "var(--text-secondary)" }}>
              Hiển thị {filteredSchema.length}/{schema?.fields.length ?? 0} trường VBDLIS
            </span>
          </div>
          <div className="max-h-96 overflow-y-auto">
            <table className="w-full text-xs text-left tabular-nums">
              <thead
                className="sticky top-0 border-b"
                style={{ backgroundColor: "var(--bg-canvas)", borderColor: "var(--border)", color: "var(--text-secondary)" }}
              >
                <tr>
                  <th className="p-2.5">Mã trường</th>
                  <th className="p-2.5">Cột</th>
                  <th className="p-2.5">Tên mục VBDLIS</th>
                  <th className="p-2.5">Chế độ</th>
                  <th className="p-2.5">Giá trị mặc định / cố định</th>
                  <th className="p-2.5">Bắt buộc</th>
                </tr>
              </thead>
              <tbody className="divide-y" style={{ borderColor: "var(--border)" }}>
                {filteredSchema.map((f) => {
                  const ov = fieldRules[f.field_id];
                  const mode = ov?.mode ?? f.mode;
                  const defVal = ov?.default ?? f.default;
                  const req = ov?.required ?? f.required;
                  return (
                    <tr key={f.field_id}>
                      <td className="p-2 font-mono text-[11px]">{f.field_id}</td>
                      <td className="p-2 font-semibold">{f.column}</td>
                      <td className="p-2">{f.name}</td>
                      <td className="p-2">
                        <select
                          value={mode}
                          onChange={(e) => updateRule(f.field_id, f, { mode: e.target.value })}
                          className="field-input !py-1 text-xs"
                        >
                          <option value="computed">computed</option>
                          <option value="fixed">fixed</option>
                          <option value="conditional">conditional</option>
                          <option value="keep_template">keep_template</option>
                          <option value="blank">blank</option>
                        </select>
                      </td>
                      <td className="p-2">
                        <input
                          value={defVal}
                          onChange={(e) => updateRule(f.field_id, f, { default: e.target.value })}
                          className="field-input !py-1 text-xs"
                        />
                      </td>
                      <td className="p-2 text-center">
                        <input
                          type="checkbox"
                          checked={req}
                          onChange={(e) => updateRule(f.field_id, f, { required: e.target.checked })}
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {tab === "export" && (
        <section
          className="rounded-lg border p-4 grid grid-cols-1 md:grid-cols-2 gap-3"
          style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
        >
          <div>
            <label className="field-label">Thư mục xuất tệp VBDLIS</label>
            <div className="flex gap-2">
              <input value={outDir} onChange={(e) => setOutDir(e.target.value)} className="field-input flex-1 text-xs" />
              <button
                onClick={async () => {
                  const d = await pickFolder("Thư mục xuất VBDLIS");
                  if (d) setOutDir(d);
                }}
                className="btn-secondary shrink-0"
              >
                Chọn
              </button>
            </div>
          </div>
          <div>
            <label className="field-label">Tên tệp Excel VBDLIS xuất ra</label>
            <input value={outName} onChange={(e) => setOutName(e.target.value)} className="field-input text-xs" />
          </div>
        </section>
      )}

      <div className="flex flex-wrap gap-2">
        <button
          onClick={handleProcess}
          disabled={busy || !workspace.source_excel || !workspace.sheet_name}
          className="btn-secondary"
        >
          <Plus className="w-3.5 h-3.5" /> Kiểm tra và tổng hợp dữ liệu
        </button>
        {preview && (
          <button onClick={handleExport} disabled={busy || !preview.can_export} className="btn-primary">
            <CheckCircle2 className="w-3.5 h-3.5" /> Xuất tệp VBDLIS ({preview.rows.length} dòng) và tiếp tục
          </button>
        )}
      </div>

      {preview && (
        <section
          className="rounded-lg border p-4 text-xs space-y-2.5 tabular-nums"
          style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
        >
          <div className="flex flex-wrap gap-5" style={{ color: "var(--text-primary)" }}>
            <span>
              Số hộ: <b>{preview.stats.households ?? 0}</b>
            </span>
            <span>
              Số dòng xuất: <b>{preview.rows.length}</b>
            </span>
            <span>
              Dòng tổng đã bỏ: <b>{preview.stats.summary_rows_skipped ?? 0}</b>
            </span>
            <span>
              Thửa trùng nội bộ đã bỏ: <b>{preview.stats.duplicate_parcels_removed ?? 0}</b>
            </span>
            <span style={{ color: "var(--ok)" }}>
              CCCD hợp lệ: <b>{preview.stats.valid_cccd ?? 0}</b>
            </span>
          </div>
          {preview.issues.length > 0 && (
            <div className="max-h-48 overflow-y-auto space-y-1 border-t pt-2.5" style={{ borderColor: "var(--border)" }}>
              {preview.issues.slice(0, 50).map((iss, idx) => (
                <div key={idx} style={{ color: iss.severity === "ERROR" ? "var(--err)" : iss.severity === "WARNING" ? "var(--warn)" : "var(--text-secondary)" }}>
                  [{iss.severity}] Dòng {iss.source_row} (Hộ {iss.household_id}): {iss.message} {iss.value ? `— ${iss.value}` : ""}
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
