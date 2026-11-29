import { Save, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";

interface ToolProfileBarProps<T extends Record<string, unknown>> {
  toolKey: string;
  getCurrentState: () => T;
  onApplyProfile: (data: T) => void;
  onLog: (tool: string, level: "info" | "warn" | "error", msg: string) => void;
}

export function ToolProfileBar<T extends Record<string, unknown>>({
  toolKey,
  getCurrentState,
  onApplyProfile,
  onLog,
}: ToolProfileBarProps<T>) {
  const [profiles, setProfiles] = useState<Record<string, T>>({});
  const [selected, setSelected] = useState("");
  const [nameInput, setNameInput] = useState("");

  useEffect(() => {
    api
      .invokeCommand<Record<string, T>>("load_tool_profiles_cmd", { tool: toolKey })
      .then((map) => setProfiles(map || {}))
      .catch(() => {});
  }, [toolKey]);

  const handleSave = async () => {
    const clean = nameInput.trim();
    if (!clean) return;
    try {
      const updated = await api.invokeCommand<Record<string, T>>("save_tool_profile_cmd", {
        tool: toolKey,
        name: clean,
        data: getCurrentState(),
      });
      setProfiles(updated);
      setSelected(clean);
      onLog(toolKey, "info", `Đã lưu cấu hình "${clean}".`);
    } catch (e) {
      onLog(toolKey, "error", String(e));
    }
  };

  const handleDelete = async () => {
    const target = selected || nameInput.trim();
    if (!target) return;
    try {
      const updated = await api.invokeCommand<Record<string, T>>("delete_tool_profile_cmd", {
        tool: toolKey,
        name: target,
      });
      setProfiles(updated);
      if (selected === target) setSelected("");
      onLog(toolKey, "info", `Đã xóa cấu hình "${target}".`);
    } catch (e) {
      onLog(toolKey, "error", String(e));
    }
  };

  const names = Object.keys(profiles).sort();

  return (
    <section
      className="rounded-lg border p-3 grid grid-cols-1 md:grid-cols-12 gap-2.5 items-end"
      style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
    >
      <div className="md:col-span-5">
        <label className="field-label">Nạp hồ sơ cấu hình đã lưu (Profile)</label>
        <select
          value={selected}
          onChange={(e) => {
            const key = e.target.value;
            setSelected(key);
            if (key && profiles[key]) {
              setNameInput(key);
              onApplyProfile(profiles[key]);
              onLog(toolKey, "info", `Đã nạp cấu hình "${key}".`);
            }
          }}
          className="field-input text-xs"
        >
          <option value="">— Chọn Profile ({names.length}) —</option>
          {names.map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </select>
      </div>
      <div className="md:col-span-4">
        <label className="field-label">Tên Profile để lưu mới / cập nhật</label>
        <input
          value={nameInput}
          onChange={(e) => setNameInput(e.target.value)}
          placeholder="VD: Xa_Mao_Dien_TBXN"
          className="field-input text-xs"
        />
      </div>
      <div className="md:col-span-3 flex gap-2">
        <button onClick={() => void handleSave()} disabled={!nameInput.trim()} className="btn-secondary flex-1">
          <Save className="w-3.5 h-3.5" /> Lưu
        </button>
        <button
          onClick={() => void handleDelete()}
          disabled={!selected && !nameInput.trim()}
          className="btn-secondary !px-2.5"
          title="Xóa Profile đang chọn"
          aria-label="Xóa Profile"
        >
          <Trash2 className="w-3.5 h-3.5" />
        </button>
      </div>
    </section>
  );
}
