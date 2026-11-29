import { FolderOpen, Globe, Monitor, Moon, RefreshCw, Settings2, ShieldCheck, Sun } from "lucide-react";
import { useMemo } from "react";
import type { BrowserInfo, ThemeMode, WorkspaceState } from "../types";
import { SelectMenu, type SelectOption } from "./SelectMenu";

interface TopBarProps {
  workspace: WorkspaceState;
  browsers: BrowserInfo[];
  theme: ThemeMode;
  onChangeTheme: (mode: ThemeMode) => void;
  onChangeBrowser: (id: string) => void;
  onRefreshBrowsers: () => void;
  onSelfTestBrowser: () => void;
  onPickExcel: () => void;
  onOpenWorkspace: () => void;
}

export function TopBar({
  workspace,
  browsers,
  theme,
  onChangeTheme,
  onChangeBrowser,
  onRefreshBrowsers,
  onSelfTestBrowser,
  onPickExcel,
  onOpenWorkspace,
}: TopBarProps) {
  const activeBrowser = browsers.find((b) => b.id === workspace.selected_browser_id);
  const excelName = workspace.source_excel ? workspace.source_excel.split(/[\\/]/).pop() : "Chọn Excel nguồn...";

  const browserOptions = useMemo<SelectOption[]>(() => {
    const installed = browsers
      .filter((b) => b.detected)
      .map<SelectOption>((b) => ({
        value: b.id,
        label: b.name,
        badge: "Sẵn sàng",
        badgeTone: "ok",
        group: "Sẵn sàng trên máy",
      }));
    const missing = browsers
      .filter((b) => !b.detected)
      .map<SelectOption>((b) => ({
        value: b.id,
        label: b.name,
        badge: "Chưa cài",
        badgeTone: "muted",
        group: "Chưa cài đặt",
      }));
    return [...installed, ...missing];
  }, [browsers]);

  return (
    <header
      className="h-13 shrink-0 px-5 flex items-center justify-between gap-4 border-b"
      style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
    >
      <div className="flex items-center gap-2 min-w-0">
        <button
          onClick={onPickExcel}
          className="btn-secondary !py-1.5 !px-3 min-w-0"
          title={workspace.source_excel || "Bấm để chọn tệp Excel dữ liệu nguồn (.xlsx / .xlsm)"}
        >
          <FolderOpen className="w-3.5 h-3.5 shrink-0" style={{ color: "var(--accent)" }} />
          <span className="font-medium truncate max-w-52">{excelName}</span>
          {workspace.sheet_name && (
            <span
              className="rounded px-1.5 py-0.5 text-[11px] font-medium"
              style={{ backgroundColor: "var(--bg-subtle)", color: "var(--text-secondary)" }}
            >
              {workspace.sheet_name}
            </span>
          )}
          {workspace.commune_code && (
            <span
              className="tabular-nums rounded px-1.5 py-0.5 text-[11px] font-semibold"
              style={{ backgroundColor: "var(--bg-subtle)", color: "var(--text-secondary)" }}
            >
              {workspace.commune_code}
            </span>
          )}
        </button>

        <button
          onClick={onOpenWorkspace}
          className="btn-secondary !py-1.5 !px-2.5 shrink-0"
          title="Mở trang Thiết lập đợt hồ sơ dùng chung"
          aria-label="Thiết lập đợt hồ sơ"
        >
          <Settings2 className="w-3.5 h-3.5" />
        </button>

        {workspace.work_dir && (
          <span
            className="hidden 2xl:inline-block text-xs truncate max-w-52"
            style={{ color: "var(--text-muted)" }}
            title={workspace.work_dir}
          >
            {workspace.work_dir}
          </span>
        )}
      </div>

      <div className="flex items-center gap-2 shrink-0">
        <SelectMenu
          value={workspace.selected_browser_id}
          onChange={onChangeBrowser}
          options={browserOptions}
          searchable={false}
          ariaLabel="Chọn trình duyệt thao tác HPNet"
          minMenuWidth={256}
          className="w-60"
          triggerClassName="!py-1.5 !px-2.5 !bg-[var(--bg-canvas)] text-xs font-medium"
          leadingIcon={
            <Globe
              className="w-3.5 h-3.5 shrink-0"
              style={{ color: activeBrowser?.detected ? "var(--ok)" : "var(--text-muted)" }}
            />
          }
          trailingBadge={
            <span
              className="rounded px-1.5 py-0.5 text-[10px] font-medium"
              style={{ backgroundColor: "var(--bg-subtle)", color: "var(--text-secondary)" }}
              title="Mở trình duyệt trắng mới mỗi lần chạy, không lưu cookie VNeID"
            >
              Phiên trắng
            </span>
          }
        />

        <button
          onClick={onRefreshBrowsers}
          className="btn-secondary !p-1.5"
          title="Quét lại trình duyệt trên máy"
          aria-label="Quét lại trình duyệt trên máy"
        >
          <RefreshCw className="w-3.5 h-3.5" />
        </button>

        <button
          onClick={onSelfTestBrowser}
          disabled={!activeBrowser?.detected}
          className="btn-secondary !py-1.5 !px-2.5"
          title="Mở thử trình duyệt trắng để kiểm tra kết nối"
        >
          <ShieldCheck className="w-3.5 h-3.5" style={{ color: "var(--ok)" }} />
          <span className="hidden sm:inline">Thử trình duyệt</span>
        </button>

        <div
          role="group"
          aria-label="Chế độ giao diện"
          className="inline-flex items-center rounded-md border p-0.5 gap-0.5"
          style={{ backgroundColor: "var(--bg-canvas)", borderColor: "var(--border)" }}
        >
          {(
            [
              { id: "light", label: "Sáng", icon: Sun },
              { id: "dark", label: "Tối", icon: Moon },
              { id: "system", label: "Hệ thống", icon: Monitor },
            ] as const
          ).map(({ id, label, icon: Icon }) => {
            const active = theme === id;
            return (
              <button
                key={id}
                type="button"
                data-testid={`theme-btn-${id}`}
                aria-pressed={active}
                title={`Giao diện: ${label}`}
                aria-label={`Giao diện ${label}`}
                onClick={() => onChangeTheme(id)}
                className="inline-flex items-center gap-1 rounded px-2 py-1 text-[11px] font-medium transition-colors cursor-pointer"
                style={{
                  backgroundColor: active ? "var(--bg-surface)" : "transparent",
                  color: active ? "var(--accent)" : "var(--text-secondary)",
                  boxShadow: active ? "0 1px 2px rgba(0,0,0,0.06)" : "none",
                }}
              >
                <Icon className="w-3.5 h-3.5" />
                <span className="hidden 2xl:inline">{label}</span>
              </button>
            );
          })}
        </div>
      </div>
    </header>
  );
}
