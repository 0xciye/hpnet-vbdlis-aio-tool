import { ArrowRight, FolderOpen, Save } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api, pickFile, pickFolder } from "../api";
import { SelectMenu, type SelectOption } from "../components/SelectMenu";
import type { ToolId, WorkspaceState } from "../types";

interface WorkspaceViewProps {
  workspace: WorkspaceState;
  onUpdate: (next: WorkspaceState) => Promise<void>;
  onNavigate: (tool: ToolId) => void;
}

export function WorkspaceView({ workspace, onUpdate, onNavigate }: WorkspaceViewProps) {
  const [draft, setDraft] = useState<WorkspaceState>(workspace);
  const [sheets, setSheets] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState("");

  useEffect(() => {
    setDraft(workspace);
    if (workspace.source_excel) {
      api.listSheets(workspace.source_excel).then(setSheets).catch(() => {});
    }
  }, [workspace]);

  const pickExcel = async () => {
    const file = await pickFile("Chọn Excel nguồn", ["xlsx", "xlsm"]);
    if (!file) return;
    try {
      const s = await api.listSheets(file);
      setSheets(s);
      setDraft((d) => ({ ...d, source_excel: file, sheet_name: s[0] ?? d.sheet_name }));
      setStatus(`Đã đọc ${s.length} sheet từ tệp Excel.`);
    } catch (e) {
      setStatus(`Lỗi đọc Excel: ${String(e)}`);
    }
  };

  const sheetOptions = useMemo<SelectOption[]>(() => {
    if (!draft.source_excel.trim() || sheets.length === 0) return [];
    return sheets.map<SelectOption>((s) => ({ value: s, label: s }));
  }, [sheets, draft.source_excel]);

  const handleSave = async () => {
    setSaving(true);
    try {
      await onUpdate(draft);
      setStatus("Đã lưu thông tin đợt hồ sơ dùng chung cho toàn bộ quy trình.");
    } catch (e) {
      setStatus(`Lỗi lưu: ${String(e)}`);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6 max-w-4xl">
      <div className="pb-4 border-b" style={{ borderColor: "var(--border)" }}>
        <h1 className="text-xl font-bold tracking-tight" style={{ color: "var(--text-primary)" }}>
          Thiết lập đợt hồ sơ dùng chung
        </h1>
        <p className="text-xs mt-1.5 leading-relaxed max-w-[68ch]" style={{ color: "var(--text-secondary)" }}>
          Chọn một lần tệp Excel nguồn, thư mục lưu trữ và thông tin đơn vị hành chính để dùng xuyên suốt cả bốn giai đoạn xử lý.
        </p>
      </div>

      <section
        className="rounded-lg border p-5 space-y-5"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="md:col-span-2">
            <label className="field-label">Tệp Excel nguồn (.xlsx / .xlsm)</label>
            <div className="flex gap-2">
              <input
                value={draft.source_excel}
                onChange={(e) => setDraft({ ...draft, source_excel: e.target.value })}
                placeholder="Chọn đường dẫn tệp Excel dữ liệu gốc..."
                className="field-input flex-1"
              />
              <button onClick={pickExcel} className="btn-secondary shrink-0">
                <FolderOpen className="w-3.5 h-3.5" style={{ color: "var(--accent)" }} />
                Chọn tệp
              </button>
            </div>
          </div>

          <div>
            <label className="field-label">Trang tính (Sheet)</label>
            <SelectMenu
              value={draft.sheet_name}
              onChange={(val) => setDraft({ ...draft, sheet_name: val })}
              options={sheetOptions}
              disabled={sheetOptions.length === 0}
              placeholder={draft.source_excel ? "Chọn trang tính..." : "Chọn tệp Excel trước..."}
              emptyText="Chưa có trang tính nào"
              ariaLabel="Chọn trang tính Excel"
            />
          </div>

          <div>
            <label className="field-label">Dòng tiêu đề</label>
            <input
              type="number"
              min={1}
              value={draft.header_row}
              onChange={(e) => setDraft({ ...draft, header_row: Number(e.target.value) || 1 })}
              className="field-input tabular-nums"
            />
          </div>

          <div className="md:col-span-2">
            <label className="field-label">Thư mục xuất kết quả mặc định</label>
            <div className="flex gap-2">
              <input
                value={draft.work_dir}
                onChange={(e) => setDraft({ ...draft, work_dir: e.target.value, output_dir: e.target.value })}
                placeholder="Chọn thư mục làm việc chung..."
                className="field-input flex-1"
              />
              <button
                onClick={async () => {
                  const dir = await pickFolder("Chọn thư mục làm việc");
                  if (dir) setDraft({ ...draft, work_dir: dir, output_dir: dir });
                }}
                className="btn-secondary shrink-0"
              >
                Chọn thư mục
              </button>
            </div>
          </div>

          <div>
            <label className="field-label">Mã ĐVHC cấp xã (5 chữ số)</label>
            <input
              value={draft.commune_code}
              onChange={(e) => setDraft({ ...draft, commune_code: e.target.value })}
              placeholder="Ví dụ: 10930"
              className="field-input tabular-nums"
            />
          </div>

          <div>
            <label className="field-label">Tiền tố hồ sơ</label>
            <input
              value={draft.prefix}
              onChange={(e) => setDraft({ ...draft, prefix: e.target.value })}
              placeholder="CHUACOGIAY"
              className="field-input"
            />
          </div>

          <div>
            <label className="field-label">Tên thôn / khu vực</label>
            <input
              value={draft.village_name}
              onChange={(e) => setDraft({ ...draft, village_name: e.target.value })}
              placeholder="Ví dụ: Thôn Đông"
              className="field-input"
            />
          </div>

          <div>
            <label className="field-label">Địa chỉ hành chính mặc định</label>
            <input
              value={draft.address}
              onChange={(e) => setDraft({ ...draft, address: e.target.value })}
              placeholder="Ví dụ: Xã Mao Điền, TP Hải Phòng"
              className="field-input"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-4 border-t" style={{ borderColor: "var(--border)" }}>
          <div className="text-xs" style={{ color: "var(--ok)" }}>
            {status}
          </div>
          <div className="flex items-center gap-2">
            <button onClick={handleSave} disabled={saving} className="btn-primary">
              <Save className="w-3.5 h-3.5" />
              Lưu thiết lập
            </button>
            <button onClick={() => onNavigate("duplicate_parcel")} className="btn-secondary">
              Sang Kiểm tra thửa trùng
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}
