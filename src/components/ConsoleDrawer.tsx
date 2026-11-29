import { ChevronDown, ChevronUp, Square, Terminal } from "lucide-react";
import { useState } from "react";
import type { JobLogEvent, JobProgressEvent } from "../types";

interface ConsoleDrawerProps {
  logs: JobLogEvent[];
  progress: JobProgressEvent | null;
  running: boolean;
  onCancel: () => void;
  onClear: () => void;
}

export function ConsoleDrawer({ logs, progress, running, onCancel, onClear }: ConsoleDrawerProps) {
  const [open, setOpen] = useState(true);
  const [filter, setFilter] = useState<"all" | "info" | "warn" | "error">("all");

  const filtered = logs.filter((l) => filter === "all" || l.level === filter);
  const pct = progress && progress.total > 0 ? Math.round((progress.current / progress.total) * 100) : 0;

  return (
    <div
      className="border-t shrink-0"
      style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
    >
      <div className="h-9 px-4 flex items-center justify-between gap-3 select-none">
        <button
          onClick={() => setOpen((v) => !v)}
          className="flex items-center gap-2 text-xs font-medium cursor-pointer"
          style={{ color: "var(--text-primary)" }}
        >
          <Terminal className="w-3.5 h-3.5" style={{ color: "var(--accent)" }} />
          <span className="tabular-nums">Nhật ký xử lý ({logs.length})</span>
          {open ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronUp className="w-3.5 h-3.5" />}
        </button>

        {progress && (
          <div className="flex items-center gap-2 flex-1 max-w-md">
            <div
              className="flex-1 h-1.5 rounded-full overflow-hidden"
              style={{ backgroundColor: "var(--bg-subtle)" }}
            >
              <div className="h-full transition-all" style={{ width: `${pct}%`, backgroundColor: "var(--accent)" }} />
            </div>
            <span className="text-[11px] tabular-nums truncate max-w-44" style={{ color: "var(--text-secondary)" }}>
              {progress.stage} ({progress.current}/{progress.total})
            </span>
          </div>
        )}

        <div className="flex items-center gap-2">
          <span className="hidden md:inline text-[11px]" style={{ color: "var(--text-muted)" }}>
            Tự ẩn số CCCD trong nhật ký
          </span>
          {open && (
            <>
              <select
                value={filter}
                onChange={(e) => setFilter(e.target.value as typeof filter)}
                className="rounded border px-1.5 py-0.5 text-[11px]"
                style={{
                  backgroundColor: "var(--bg-canvas)",
                  borderColor: "var(--border)",
                  color: "var(--text-primary)",
                }}
              >
                <option value="all">Tất cả</option>
                <option value="info">Thông tin</option>
                <option value="warn">Cảnh báo</option>
                <option value="error">Lỗi</option>
              </select>
              <button
                onClick={onClear}
                className="text-[11px] px-1.5 py-0.5 cursor-pointer"
                style={{ color: "var(--text-secondary)" }}
              >
                Xóa nhật ký
              </button>
            </>
          )}
          {running && (
            <button
              onClick={onCancel}
              className="btn-secondary !py-0.5 !px-2 !text-[11px]"
              style={{ borderColor: "var(--err)", color: "var(--err)" }}
            >
              <Square className="w-2.5 h-2.5 fill-current" />
              Dừng tác vụ
            </button>
          )}
        </div>
      </div>

      {open && (
        <div
          className="h-32 overflow-y-auto px-4 py-2 font-mono text-[11px] space-y-1 border-t tabular-nums"
          style={{ backgroundColor: "var(--bg-canvas)", borderColor: "var(--border)" }}
        >
          {filtered.length === 0 ? (
            <div className="italic" style={{ color: "var(--text-muted)" }}>
              Chưa có nhật ký hoạt động nào.
            </div>
          ) : (
            filtered.map((entry, i) => (
              <div
                key={i}
                style={{
                  color:
                    entry.level === "error"
                      ? "var(--err)"
                      : entry.level === "warn"
                        ? "var(--warn)"
                        : "var(--text-primary)",
                }}
              >
                <span style={{ color: "var(--text-muted)" }}>[{entry.timestamp}]</span>{" "}
                <span className="font-semibold">[{entry.tool}]</span> {entry.message}
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
