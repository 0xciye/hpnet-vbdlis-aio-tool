import { FolderOpen, RefreshCw } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api, pickFile } from "../api";
import { FIELD_HELP } from "../lib/fieldHelpTexts";
import type { HeaderColumn, WorkspaceState } from "../types";
import { FieldHelp } from "./FieldHelp";
import { SelectMenu, type SelectOption } from "./SelectMenu";

interface ExcelSourceBarProps {
  workspace: WorkspaceState;
  onUpdateWorkspace: (patch: Partial<WorkspaceState>) => Promise<void> | void;
  onHeadersLoaded?: (headers: HeaderColumn[]) => void;
  onLog?: (tool: string, level: "info" | "warn" | "error", msg: string) => void;
  toolId?: string;
  showHeaderRow2?: boolean;
  headerRow2?: number | null;
  onChangeHeaderRow2?: (val: number | null) => void;
}

export function ExcelSourceBar({
  workspace,
  onUpdateWorkspace,
  onHeadersLoaded,
  onLog,
  toolId = "workspace",
  showHeaderRow2 = false,
  headerRow2 = null,
  onChangeHeaderRow2,
}: ExcelSourceBarProps) {
  const [sheets, setSheets] = useState<string[]>([]);
  const [headers, setHeaders] = useState<HeaderColumn[]>([]);
  const [loading, setLoading] = useState(false);

  const loadMetadata = async (path: string, preferredSheet?: string, hRow = workspace.header_row, hRow2 = headerRow2) => {
    if (!path.trim()) {
      setSheets([]);
      setHeaders([]);
      onHeadersLoaded?.([]);
      return;
    }
    setLoading(true);
    try {
      const sheetList = await api.listSheets(path);
      setSheets(sheetList);
      const nextSheet =
        (preferredSheet && sheetList.includes(preferredSheet) ? preferredSheet : undefined) ??
        (workspace.sheet_name && sheetList.includes(workspace.sheet_name) ? workspace.sheet_name : undefined) ??
        sheetList[0] ??
        "";
      if (nextSheet && nextSheet !== workspace.sheet_name) {
        await onUpdateWorkspace({ source_excel: path, sheet_name: nextSheet });
      }
      if (nextSheet) {
        const cols = await api.getExcelHeaders(path, nextSheet, Math.max(1, hRow), hRow2);
        setHeaders(cols);
        onHeadersLoaded?.(cols);
      }
    } catch (e) {
      onLog?.(toolId, "warn", `Không đọc được tiêu đề Excel: ${String(e)}`);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadMetadata(workspace.source_excel, workspace.sheet_name, workspace.header_row, headerRow2);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspace.source_excel, workspace.sheet_name, workspace.header_row, headerRow2]);

  const handlePickFile = async () => {
    const file = await pickFile("Chọn tệp Excel dữ liệu nguồn", ["xlsx", "xlsm"]);
    if (!file) return;
    try {
      const sheetList = await api.listSheets(file);
      setSheets(sheetList);
      const nextSheet = sheetList[0] ?? "";
      await onUpdateWorkspace({ source_excel: file, sheet_name: nextSheet });
      onLog?.(toolId, "info", `Đã nạp tệp Excel: ${file.split(/[\\/]/).pop()} (${sheetList.length} sheet).`);
    } catch (e) {
      onLog?.(toolId, "error", `Lỗi mở Excel: ${String(e)}`);
    }
  };

  const sheetOptions = useMemo<SelectOption[]>(() => {
    if (!workspace.source_excel.trim() || sheets.length === 0) return [];
    return sheets.map<SelectOption>((s) => ({ value: s, label: s }));
  }, [sheets, workspace.source_excel]);

  return (
    <section
      className="rounded-lg border p-3.5 space-y-3"
      style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
    >
      <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
        <div className={showHeaderRow2 ? "md:col-span-5" : "md:col-span-6"}>
          <label className="field-label">Tệp Excel nguồn (.xlsx / .xlsm)</label>
          <div className="flex gap-2">
            <input
              value={workspace.source_excel}
              onChange={(e) => void onUpdateWorkspace({ source_excel: e.target.value })}
              placeholder="Chưa chọn tệp Excel — bấm Chọn tệp..."
              className="field-input flex-1 text-xs"
            />
            <button onClick={handlePickFile} className="btn-secondary shrink-0">
              <FolderOpen className="w-3.5 h-3.5" style={{ color: "var(--accent)" }} />
              Chọn tệp
            </button>
          </div>
        </div>

        <div className="md:col-span-3">
          <label className="field-label inline-flex items-center">
            Trang tính (Sheet)
            <FieldHelp label="Trang tính (Sheet)" tip={FIELD_HELP.sheetName} />
          </label>
          <SelectMenu
            value={workspace.sheet_name}
            onChange={(val) => void onUpdateWorkspace({ sheet_name: val })}
            options={sheetOptions}
            disabled={sheetOptions.length === 0}
            placeholder={workspace.source_excel ? (loading ? "Đang đọc sheet..." : "Chọn trang tính...") : "Chọn tệp Excel trước..."}
            emptyText="Chưa có trang tính nào"
            ariaLabel="Chọn trang tính Excel"
          />
        </div>

        <div className="md:col-span-2">
          <label className="field-label inline-flex items-center">
            Dòng tiêu đề
            <FieldHelp label="Dòng tiêu đề" tip={FIELD_HELP.headerRow} />
          </label>
          <input
            type="number"
            min={1}
            value={workspace.header_row}
            onChange={(e) => void onUpdateWorkspace({ header_row: Math.max(1, Number(e.target.value) || 1) })}
            className="field-input tabular-nums text-xs"
          />
        </div>

        {showHeaderRow2 && (
          <div className="md:col-span-2">
            <label className="field-label inline-flex items-center">
              Tiêu đề tầng 2
              <FieldHelp label="Tiêu đề tầng 2" tip={FIELD_HELP.headerRow2} />
            </label>
            <input
              type="number"
              min={0}
              value={headerRow2 ?? 0}
              onChange={(e) => {
                const n = Number(e.target.value);
                onChangeHeaderRow2?.(n > 0 ? n : null);
              }}
              placeholder="0 = 1 tầng"
              className="field-input tabular-nums text-xs"
              title="Nhập 0 nếu bảng chỉ có 1 dòng tiêu đề"
            />
          </div>
        )}

        {!showHeaderRow2 && (
          <div className="md:col-span-1 flex justify-end">
            <button
              onClick={() => void loadMetadata(workspace.source_excel, workspace.sheet_name)}
              disabled={!workspace.source_excel || loading}
              className="btn-secondary !px-2.5"
              title="Đọc lại danh sách sheet & cột từ Excel"
              aria-label="Đọc lại danh sách sheet và cột từ Excel"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            </button>
          </div>
        )}
      </div>

      {workspace.source_excel && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]" style={{ color: "var(--text-secondary)" }}>
          <span>
            {headers.length > 0
              ? `Đã nhận diện ${headers.length} cột từ sheet "${workspace.sheet_name}" (dòng tiêu đề ${workspace.header_row}).`
              : "Chọn sheet và dòng tiêu đề để tự động nạp danh sách tên cột."}
          </span>
          {showHeaderRow2 && (
            <button
              onClick={() => void loadMetadata(workspace.source_excel, workspace.sheet_name)}
              disabled={loading}
              className="underline hover:opacity-80"
            >
              Nạp lại tiêu đề cột
            </button>
          )}
        </div>
      )}
    </section>
  );
}

interface ColumnSelectProps {
  label: string;
  value: string;
  onChange: (colLetter: string) => void;
  headers: HeaderColumn[];
  allowEmpty?: boolean;
  placeholder?: string;
  help?: string;
}

export function ColumnSelect({
  label,
  value,
  onChange,
  headers,
  allowEmpty = true,
  placeholder = "Chọn cột...",
  help,
}: ColumnSelectProps) {
  const normalized = value.trim().toUpperCase();
  const hasHeaders = headers.length > 0;

  const options = useMemo<SelectOption[]>(() => {
    if (!hasHeaders) return [];
    const list: SelectOption[] = [];
    if (allowEmpty) {
      list.push({ value: "", label: "— Không chọn —" });
    }
    for (const h of headers) {
      list.push({
        value: h.letter,
        label: `${h.letter} — ${h.label || "(Cột trống)"}`,
      });
    }
    return list;
  }, [headers, hasHeaders, allowEmpty]);

  const effectiveValue = hasHeaders && options.some((o) => o.value === normalized) ? normalized : "";

  return (
    <div>
      <label className="field-label inline-flex items-center">
        {label}
        {help && <FieldHelp label={label} tip={help} />}
      </label>
      <SelectMenu
        value={effectiveValue}
        onChange={onChange}
        options={options}
        disabled={!hasHeaders}
        placeholder={hasHeaders ? placeholder : "Chưa nạp Excel..."}
        emptyText="Chưa có dữ liệu cột từ Excel"
        searchable
        minMenuWidth={200}
        ariaLabel={label}
        triggerClassName="tabular-nums text-xs"
      />
    </div>
  );
}
