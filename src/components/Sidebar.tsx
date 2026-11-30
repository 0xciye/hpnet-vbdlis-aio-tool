import {
  BookOpen,
  CheckCircle2,
  CopyCheck,
  Download,
  FileCheck2,
  FileSpreadsheet,
  FileText,
  FolderSync,
  Layers,
  Send,
  Shield,
  Sparkles,
  Upload,
} from "lucide-react";
import type { ToolId } from "../types";

export interface NavItem {
  id: ToolId;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}

export const WORKFLOW_GROUPS: Array<{ title: string; items: NavItem[] }> = [
  {
    title: "Bàn làm việc",
    items: [{ id: "workspace", label: "Thiết lập đợt hồ sơ", icon: Layers }],
  },
  {
    title: "Chuẩn hóa dữ liệu",
    items: [
      { id: "duplicate_parcel", label: "Kiểm tra thửa đất trùng", icon: CopyCheck },
      { id: "excel_builder", label: "Chuẩn bị hồ sơ VBDLIS", icon: FileSpreadsheet },
    ],
  },
  {
    title: "Sinh hồ sơ",
    items: [
      { id: "notice_builder", label: "Tạo TBXN (Mẫu 22)", icon: FileText },
      { id: "registration_builder", label: "Tạo DDK (Mẫu 21)", icon: FileCheck2 },
      { id: "file_generator", label: "Đặt tên hồ sơ tự động", icon: FolderSync },
    ],
  },
  {
    title: "Cổng HPNet",
    items: [
      { id: "hpnet_upload", label: "Upload Dự Thảo", icon: Upload },
      { id: "hpnet_approve", label: "Duyệt Dự Thảo", icon: Send },
      { id: "hpnet_download", label: "PDF Downloader", icon: Download },
    ],
  },
  {
    title: "Hậu kiểm VBDLIS",
    items: [
      { id: "pdf_cleaner", label: "Làm sạch tệp PDF", icon: Sparkles },
      { id: "vbdlis_validation", label: "Đối soát upload VBDLIS", icon: CheckCircle2 },
    ],
  },
  {
    title: "Hệ thống",
    items: [
      { id: "browsers_security", label: "Trình duyệt & An toàn", icon: Shield },
      { id: "help", label: "Hướng dẫn sử dụng", icon: BookOpen },
    ],
  },
];

interface SidebarProps {
  activeTool: ToolId;
  onSelect: (id: ToolId) => void;
}

export function Sidebar({ activeTool, onSelect }: SidebarProps) {
  return (
    <aside
      className="w-64 shrink-0 border-r flex flex-col overflow-y-auto"
      style={{ backgroundColor: "var(--bg-subtle)", borderColor: "var(--border)" }}
    >
      <div className="px-4 h-13 flex items-center justify-between border-b" style={{ borderColor: "var(--border)" }}>
        <span className="text-sm font-bold tracking-tight" style={{ color: "var(--text-primary)" }}>
          HPNET & VBDLIS
        </span>
        <span
          className="text-[11px] font-medium tabular-nums"
          style={{ color: "var(--text-muted)" }}
        >
          v4.0.1
        </span>
      </div>

      <nav className="p-3 space-y-5 flex-1">
        {WORKFLOW_GROUPS.map((group) => (
          <div key={group.title}>
            <div
              className="px-2.5 pb-1.5 text-[11px] font-semibold"
              style={{ color: "var(--text-muted)" }}
            >
              {group.title}
            </div>
            <div className="space-y-0.5">
              {group.items.map((item) => {
                const Icon = item.icon;
                const active = activeTool === item.id;
                return (
                  <button
                    key={item.id}
                    onClick={() => onSelect(item.id)}
                    className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-md text-xs font-medium transition cursor-pointer border"
                    style={{
                      backgroundColor: active ? "var(--accent-soft)" : "transparent",
                      borderColor: active ? "var(--accent-border)" : "transparent",
                      color: active ? "var(--accent)" : "var(--text-primary)",
                    }}
                  >
                    <Icon className="w-4 h-4 shrink-0" />
                    <span className="truncate">{item.label}</span>
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </nav>
    </aside>
  );
}
