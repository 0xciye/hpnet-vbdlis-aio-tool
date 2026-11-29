import { invoke } from "@tauri-apps/api/core";
import { open, save } from "@tauri-apps/plugin-dialog";
import type { BrowserInfo, HeaderColumn, HelpDoc, WorkspaceState } from "./types";

export async function pickFile(title: string, extensions: string[]): Promise<string | null> {
  const res = await open({
    title,
    multiple: false,
    directory: false,
    filters: [{ name: title, extensions }],
  });
  return typeof res === "string" ? res : null;
}

export async function pickFolder(title: string): Promise<string | null> {
  const res = await open({
    title,
    multiple: false,
    directory: true,
  });
  return typeof res === "string" ? res : null;
}

export async function pickSaveFile(title: string, defaultPath: string, extensions: string[]): Promise<string | null> {
  const res = await save({
    title,
    defaultPath,
    filters: [{ name: title, extensions }],
  });
  return res ?? null;
}

export const api = {
  getWorkspace: () => invoke<WorkspaceState>("get_workspace"),
  saveWorkspace: (state: WorkspaceState) => invoke<WorkspaceState>("save_workspace_state", { state }),
  listBrowsers: (customPath?: string) => invoke<BrowserInfo[]>("list_browsers", { customPath: customPath ?? null }),
  runBrowserSelfTest: (browserId: string, customBrowserPath?: string) =>
    invoke<Record<string, unknown>>("run_browser_self_test", {
      browserId,
      customBrowserPath: customBrowserPath || null,
    }),
  listSheets: (path: string) => invoke<string[]>("list_sheets", { path }),
  getExcelHeaders: (path: string, sheet: string, headerRow: number, headerRow2?: number | null) =>
    invoke<HeaderColumn[]>("get_excel_headers", {
      path,
      sheet,
      headerRow,
      headerRow2: headerRow2 ?? null,
    }),
  getHelpDocs: () => invoke<HelpDoc[]>("get_help_docs"),
  cancelJob: (jobId: string) => invoke<boolean>("cancel_job", { jobId }),
  cancelAllJobs: () => invoke<void>("cancel_all_jobs"),
  invokeCommand: <T,>(cmd: string, args?: Record<string, unknown>) => invoke<T>(cmd, args),
};
