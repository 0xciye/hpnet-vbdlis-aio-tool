import { listen } from "@tauri-apps/api/event";
import { useEffect, useState } from "react";
import { api, pickFile } from "./api";
import { ConsoleDrawer } from "./components/ConsoleDrawer";
import { Sidebar } from "./components/Sidebar";
import { TopBar } from "./components/TopBar";
import type {
  BrowserInfo,
  JobDoneEvent,
  JobLogEvent,
  JobProgressEvent,
  ThemeMode,
  ToolId,
  WorkspaceState,
} from "./types";
import { DuplicateParcelView, ExcelBuilderView } from "./views/Stage1DataViews";
import { FileGeneratorView, NoticeBuilderView, RegistrationBuilderView } from "./views/Stage2DocViews";
import { HpnetApproveView, HpnetDownloadView, HpnetUploadView } from "./views/Stage3HpnetViews";
import { BrowsersSecurityView, HelpView, PdfCleanerView, VbdlisValidationView } from "./views/Stage4PostViews";
import { WorkspaceView } from "./views/WorkspaceView";

const DEFAULT_WORKSPACE: WorkspaceState = {
  source_excel: "",
  sheet_name: "",
  header_row: 1,
  work_dir: "",
  output_dir: "",
  generated_docs_dir: "",
  signed_pdf_dir: "",
  vbdlis_upload_excel: "",
  commune_code: "",
  commune_name: "",
  village_name: "",
  address: "",
  prefix: "CHUACOGIAY",
  profile_name: "Mặc định",
  selected_browser_id: "msedge",
  custom_browser_path: "",
  hpnet_base_url: "https://qlvb.hpnet.vn",
  source_mapping: {},
};

export function App() {
  const [theme, setTheme] = useState<ThemeMode>(() => {
    const saved = localStorage.getItem("hpnet_vbdlis_theme");
    return saved === "dark" || saved === "light" || saved === "system" ? saved : "system";
  });
  const [activeTool, setActiveTool] = useState<ToolId>("workspace");
  const [workspace, setWorkspace] = useState<WorkspaceState>(DEFAULT_WORKSPACE);
  const [browsers, setBrowsers] = useState<BrowserInfo[]>([]);
  const [logs, setLogs] = useState<JobLogEvent[]>([]);
  const [progress, setProgress] = useState<JobProgressEvent | null>(null);
  const [activeJobId, setActiveJobId] = useState<string | null>(null);

  useEffect(() => {
    localStorage.setItem("hpnet_vbdlis_theme", theme);
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      const resolved = theme === "system" ? (mq.matches ? "dark" : "light") : theme;
      document.documentElement.setAttribute("data-theme", resolved);
    };
    apply();
    if (theme === "system") {
      mq.addEventListener("change", apply);
      return () => mq.removeEventListener("change", apply);
    }
  }, [theme]);

  const maskClientPii = (text: string) =>
    text
      .replace(/\b(\d{4})\d{4}(\d{4})\b/g, "$1****$2")
      .replace(/\b(\d{3})\d{3}(\d{3})\b/g, "$1***$2");

  const appendLog = (tool: string, level: "info" | "warn" | "error", message: string) => {
    const timestamp = new Date().toLocaleTimeString("vi-VN", { hour12: false });
    setLogs((prev) => [...prev.slice(-400), { job_id: "local", tool, level, timestamp, message: maskClientPii(message) }]);
  };

  const refreshBrowsers = (customPath?: string, currentWorkspace?: WorkspaceState) => {
    api
      .listBrowsers(customPath ?? workspace.custom_browser_path)
      .then((list) => {
        setBrowsers(list);
        const ws = currentWorkspace ?? workspace;
        const selectedOk = list.some((b) => b.id === ws.selected_browser_id && b.detected);
        if (!selectedOk) {
          const fallback = list.find((b) => b.detected);
          if (fallback && fallback.id !== ws.selected_browser_id) {
            const updated = { ...ws, selected_browser_id: fallback.id };
            setWorkspace(updated);
            void api.saveWorkspace(updated).catch(() => {});
          }
        }
      })
      .catch(() => {});
  };

  useEffect(() => {
    api
      .getWorkspace()
      .then((ws) => {
        setWorkspace(ws);
        refreshBrowsers(ws.custom_browser_path, ws);
      })
      .catch(() => refreshBrowsers());

    const unlisteners: Array<() => void> = [];
    listen<JobLogEvent>("job:log", (ev) => {
      setActiveJobId(ev.payload.job_id);
      setLogs((prev) => [...prev.slice(-400), ev.payload]);
    }).then((u) => unlisteners.push(u));

    listen<JobProgressEvent>("job:progress", (ev) => {
      setActiveJobId(ev.payload.job_id);
      setProgress(ev.payload);
    }).then((u) => unlisteners.push(u));

    listen<JobDoneEvent>("job:done", () => {
      setActiveJobId(null);
      setProgress(null);
      refreshBrowsers();
    }).then((u) => unlisteners.push(u));

    return () => {
      unlisteners.forEach((u) => u());
    };
  }, []);

  const updateWorkspace = async (next: WorkspaceState) => {
    const saved = await api.saveWorkspace(next);
    setWorkspace(saved);
  };

  const patchWorkspace = async (patch: Partial<WorkspaceState>) => {
    await updateWorkspace({ ...workspace, ...patch });
  };

  const handlePickExcelFromTopBar = async () => {
    const file = await pickFile("Chọn tệp Excel dữ liệu nguồn", ["xlsx", "xlsm"]);
    if (!file) return;
    try {
      const sheets = await api.listSheets(file);
      const sheetName = sheets[0] ?? workspace.sheet_name;
      await updateWorkspace({ ...workspace, source_excel: file, sheet_name: sheetName });
      appendLog("workspace", "info", `Đã chọn Excel nguồn: ${file.split(/[\\/]/).pop()} (Sheet: ${sheetName || "?"})`);
    } catch (e) {
      appendLog("workspace", "error", `Không đọc được tệp Excel: ${String(e)}`);
    }
  };

  const handleHandoff = async (nextTool: ToolId, patch?: Partial<WorkspaceState>) => {
    if (patch) {
      await updateWorkspace({ ...workspace, ...patch });
    }
    setActiveTool(nextTool);
  };

  const handleSelfTestBrowser = async () => {
    appendLog("browser", "info", "Đang mở thử trình duyệt trắng...");
    try {
      const res = await api.runBrowserSelfTest(workspace.selected_browser_id, workspace.custom_browser_path);
      appendLog("browser", "info", `Trình duyệt hoạt động ổn định: ${String(res.browser ?? workspace.selected_browser_id)}`);
    } catch (e) {
      appendLog("browser", "error", String(e));
    }
  };

  return (
    <div
      className="h-screen w-screen flex flex-col overflow-hidden"
      style={{ backgroundColor: "var(--bg-canvas)", color: "var(--text-primary)" }}
    >
      <div className="flex flex-1 min-h-0">
        <Sidebar activeTool={activeTool} onSelect={setActiveTool} />
        <div className="flex-1 flex flex-col min-w-0">
          <TopBar
            workspace={workspace}
            browsers={browsers}
            theme={theme}
            onChangeTheme={setTheme}
            onChangeBrowser={(id) => void updateWorkspace({ ...workspace, selected_browser_id: id })}
            onRefreshBrowsers={() => refreshBrowsers()}
            onSelfTestBrowser={handleSelfTestBrowser}
            onPickExcel={() => void handlePickExcelFromTopBar()}
            onOpenWorkspace={() => setActiveTool("workspace")}
          />
          <main className="flex-1 overflow-y-auto px-8 py-6">
            {activeTool === "workspace" && (
              <WorkspaceView workspace={workspace} onUpdate={updateWorkspace} onNavigate={setActiveTool} />
            )}
            {activeTool === "duplicate_parcel" && (
              <DuplicateParcelView
                workspace={workspace}
                onUpdateWorkspace={patchWorkspace}
                onLog={appendLog}
                onHandoff={handleHandoff}
              />
            )}
            {activeTool === "excel_builder" && (
              <ExcelBuilderView
                workspace={workspace}
                onUpdateWorkspace={patchWorkspace}
                onLog={appendLog}
                onHandoff={handleHandoff}
              />
            )}
            {activeTool === "notice_builder" && (
              <NoticeBuilderView
                workspace={workspace}
                onUpdateWorkspace={patchWorkspace}
                onLog={appendLog}
                onHandoff={handleHandoff}
              />
            )}
            {activeTool === "registration_builder" && (
              <RegistrationBuilderView
                workspace={workspace}
                onUpdateWorkspace={patchWorkspace}
                onLog={appendLog}
                onHandoff={handleHandoff}
              />
            )}
            {activeTool === "file_generator" && (
              <FileGeneratorView
                workspace={workspace}
                onUpdateWorkspace={patchWorkspace}
                onLog={appendLog}
                onHandoff={handleHandoff}
              />
            )}
            {activeTool === "hpnet_upload" && (
              <HpnetUploadView workspace={workspace} onLog={appendLog} onHandoff={handleHandoff} />
            )}
            {activeTool === "hpnet_approve" && (
              <HpnetApproveView workspace={workspace} onLog={appendLog} onHandoff={handleHandoff} />
            )}
            {activeTool === "hpnet_download" && (
              <HpnetDownloadView workspace={workspace} onLog={appendLog} onHandoff={handleHandoff} />
            )}
            {activeTool === "pdf_cleaner" && (
              <PdfCleanerView workspace={workspace} onLog={appendLog} onHandoff={handleHandoff} />
            )}
            {activeTool === "vbdlis_validation" && (
              <VbdlisValidationView
                workspace={workspace}
                onUpdateWorkspace={patchWorkspace}
                onLog={appendLog}
                onHandoff={handleHandoff}
              />
            )}
            {activeTool === "browsers_security" && (
              <BrowsersSecurityView
                workspace={workspace}
                browsers={browsers}
                onSaveWorkspace={updateWorkspace}
                onRefreshBrowsers={() => refreshBrowsers()}
              />
            )}
            {activeTool === "help" && <HelpView />}
          </main>
          <ConsoleDrawer
            logs={logs}
            progress={progress}
            running={Boolean(activeJobId)}
            onCancel={() => {
              if (activeJobId) void api.cancelJob(activeJobId);
              else void api.cancelAllJobs();
            }}
            onClear={() => setLogs([])}
          />
        </div>
      </div>
    </div>
  );
}

export default App;
