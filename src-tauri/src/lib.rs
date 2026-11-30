pub mod browsers;
pub mod jobs;
pub mod security;
pub mod sidecar;
pub mod tools;
pub mod workspace;

use browsers::{detect_browsers, BrowserInfo};
use jobs::{cleanup_job_temp, emit_done, emit_log, job_temp_dir, new_job_id, JobRegistry};
use security::safe_existing_path;
use serde_json::Value;
use sidecar::run_hpnet_rpc;
use std::path::PathBuf;
use tauri::{AppHandle, Manager, State};
use tools::duplicate_parcel::{
    apply_duplicate_cleanup, export_duplicate_report_only, scan_duplicates, CleanupResult, DuplicateScanConfig,
    DuplicateScanResult,
};
use tools::excel_builder::{
    delete_profile, export_vbdlis_excel, load_profiles, load_template_schema, process_vbdlis_excel, save_profile,
    BuilderExportResult, BuilderProcessResult, ExcelMappingProfile, TemplateSchemaDoc,
};
use tools::file_generator::{
    build_file_plan, execute_file_plan, export_file_plan_csv, FileExecutionSummary, FileGeneratorConfig,
    FilePlanPreview, PlannedFileAction,
};
use tools::help::{load_help_docs, HelpDoc};
use tools::land_id::{list_excel_sheets, read_excel_headers, HeaderColumn};
use tools::notice_builder::{
    export_notice_inspection_report, generate_notices, inspect_notice_workbook, inspect_notice_workbook_ex,
    preview_notice, NoticeBatchConfig, NoticeColumnMapping, NoticeGenerateResult, NoticeInspectParams,
    NoticeInspection, NoticePreviewResult,
};
use tools::pdf_cleaner::{
    execute_pdf_cleaner, export_pdf_cleaner_csv, scan_pdf_cleaner, PdfActionPlan, PdfCleanExecResult,
    PdfCleanScanConfig, PdfCleanScanResult,
};
use tools::registration_builder::{
    generate_registrations, inspect_registration_template,
    preview_registration_records, RegistrationColumnMapping, RegistrationConfig,
    RegistrationGenerateResult, RegistrationRecordPreview, RegistrationTemplateInfo,
};
use tools::vbdlis_validation::{
    run_vbdlis_validation, validate_pdf_signature, SignatureResult, ValidationRunConfig, ValidationSummary,
};
use workspace::{
    delete_tool_profile, load_tool_profiles, load_workspace, save_tool_profile, save_workspace, WorkspaceState,
};

fn res_dir(app: &AppHandle) -> Option<PathBuf> {
    if let Ok(p) = app.path().resource_dir() {
        let sub = p.join("resources");
        if sub.is_dir() {
            return Some(sub);
        }
        if p.join("config").is_dir() || p.join("templates").is_dir() {
            return Some(p);
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            let sub = dir.join("resources");
            if sub.is_dir() {
                return Some(sub);
            }
        }
    }
    None
}

#[tauri::command]
fn get_workspace() -> WorkspaceState {
    load_workspace()
}

#[tauri::command]
fn save_workspace_state(state: WorkspaceState) -> Result<WorkspaceState, String> {
    save_workspace(&state)
}

#[tauri::command]
fn list_browsers(custom_path: Option<String>) -> Vec<BrowserInfo> {
    detect_browsers(custom_path.as_deref())
}

#[tauri::command]
fn list_sheets(path: String) -> Result<Vec<String>, String> {
    let p = safe_existing_path(&path).map_err(|e| e.to_string())?;
    list_excel_sheets(&p)
}

#[tauri::command]
fn get_excel_headers(
    path: String,
    sheet: String,
    header_row: usize,
    header_row_2: Option<usize>,
) -> Result<Vec<HeaderColumn>, String> {
    let p = safe_existing_path(&path).map_err(|e| e.to_string())?;
    read_excel_headers(&p, &sheet, header_row, header_row_2)
}

#[tauri::command]
fn scan_duplicate_parcels(config: DuplicateScanConfig) -> Result<DuplicateScanResult, String> {
    scan_duplicates(config)
}

#[tauri::command]
fn execute_duplicate_cleanup(
    scan: DuplicateScanResult,
    output_path: String,
    selected_rows: Vec<usize>,
) -> Result<CleanupResult, String> {
    apply_duplicate_cleanup(scan, &output_path, selected_rows)
}

#[tauri::command]
fn export_duplicate_report_cmd(scan: DuplicateScanResult, output_path: String) -> Result<String, String> {
    export_duplicate_report_only(&scan, &output_path)
}

#[tauri::command]
fn load_vbdlis_profiles(app: AppHandle) -> std::collections::HashMap<String, ExcelMappingProfile> {
    load_profiles(res_dir(&app).as_deref())
}

#[tauri::command]
fn get_vbdlis_schema(app: AppHandle) -> Result<TemplateSchemaDoc, String> {
    load_template_schema(res_dir(&app).as_deref())
}

#[tauri::command]
fn save_vbdlis_profile(
    app: AppHandle,
    profile: ExcelMappingProfile,
) -> Result<std::collections::HashMap<String, ExcelMappingProfile>, String> {
    save_profile(profile, res_dir(&app).as_deref())
}

#[tauri::command]
fn delete_vbdlis_profile(
    app: AppHandle,
    profile_name: String,
) -> Result<std::collections::HashMap<String, ExcelMappingProfile>, String> {
    delete_profile(&profile_name, res_dir(&app).as_deref())
}

#[tauri::command]
fn preview_vbdlis_excel(
    app: AppHandle,
    source_excel: String,
    sheet_name: String,
    header_row: usize,
    profile: ExcelMappingProfile,
) -> Result<BuilderProcessResult, String> {
    process_vbdlis_excel(&source_excel, &sheet_name, header_row, &profile, res_dir(&app).as_deref())
}

#[tauri::command]
fn export_vbdlis_workbook(
    app: AppHandle,
    result: BuilderProcessResult,
    profile: ExcelMappingProfile,
    output_dir: String,
    output_filename: String,
) -> Result<BuilderExportResult, String> {
    export_vbdlis_excel(&result, &profile, &output_dir, &output_filename, res_dir(&app).as_deref())
}

#[tauri::command]
fn inspect_notice_excel(
    excel_path: String,
    sheet_name: String,
    header_row: usize,
    start_row: usize,
    mapping: NoticeColumnMapping,
    require_identity: bool,
) -> Result<NoticeInspection, String> {
    inspect_notice_workbook(&excel_path, &sheet_name, header_row, start_row, mapping, require_identity)
}

#[tauri::command]
fn inspect_notice_excel_ex(params: NoticeInspectParams) -> Result<NoticeInspection, String> {
    inspect_notice_workbook_ex(&params)
}

#[tauri::command]
fn export_notice_inspection_cmd(inspection: NoticeInspection, output_path: String) -> Result<String, String> {
    export_notice_inspection_report(&inspection, &output_path)
}

#[tauri::command]
fn export_file_plan_csv_cmd(actions: Vec<PlannedFileAction>, output_path: String) -> Result<String, String> {
    export_file_plan_csv(&actions, &output_path)
}

#[tauri::command]
fn export_pdf_cleaner_csv_cmd(plans: Vec<PdfActionPlan>, output_path: String) -> Result<String, String> {
    export_pdf_cleaner_csv(&plans, &output_path)
}

#[tauri::command]
fn load_tool_profiles_cmd(tool: String) -> std::collections::HashMap<String, Value> {
    load_tool_profiles(&tool)
}

#[tauri::command]
fn save_tool_profile_cmd(
    tool: String,
    name: String,
    data: Value,
) -> Result<std::collections::HashMap<String, Value>, String> {
    save_tool_profile(&tool, &name, data)
}

#[tauri::command]
fn delete_tool_profile_cmd(
    tool: String,
    name: String,
) -> Result<std::collections::HashMap<String, Value>, String> {
    delete_tool_profile(&tool, &name)
}

#[tauri::command]
fn open_local_file(path: String) -> Result<(), String> {
    let p = safe_existing_path(&path).map_err(|e| e.to_string())?;
    if !p.is_dir() {
        let ext = p
            .extension()
            .and_then(|s| s.to_str())
            .map(|s| s.to_ascii_lowercase())
            .unwrap_or_default();
        if !matches!(ext.as_str(), "docx" | "doc" | "xlsx" | "xlsm" | "pdf" | "txt" | "csv") {
            return Err("Chỉ hỗ trợ mở thư mục hoặc tệp tài liệu (.docx, .xlsx, .pdf, .txt, .csv).".to_string());
        }
    }
    #[cfg(windows)]
    {
        let raw_str = p.to_string_lossy();
        let clean_path = raw_str.strip_prefix(r"\\?\").unwrap_or(&raw_str);
        std::process::Command::new("explorer")
            .arg(clean_path)
            .spawn()
            .map_err(|e| format!("Không mở được tệp/thư mục: {}", e))?;
    }
    Ok(())
}

#[tauri::command]
fn preview_notice_doc(
    app: AppHandle,
    inspection: NoticeInspection,
    config: NoticeBatchConfig,
    output_dir: String,
    record_index: usize,
) -> Result<NoticePreviewResult, String> {
    let jid = new_job_id();
    let pdir = job_temp_dir(&jid);
    preview_notice(&inspection, &config, &output_dir, record_index, &pdir, res_dir(&app).as_deref())
}

#[tauri::command]
fn generate_notice_docs(
    app: AppHandle,
    inspection: NoticeInspection,
    config: NoticeBatchConfig,
    output_dir: String,
    approval_signature: String,
    preview_path: String,
    preview_digest: String,
) -> Result<NoticeGenerateResult, String> {
    tools::notice_builder::verify_notice_preview(&preview_path, &preview_digest)?;
    generate_notices(&inspection, &config, &output_dir, &approval_signature, res_dir(&app).as_deref())
}

#[tauri::command]
fn inspect_reg_template(app: AppHandle, template_path: Option<String>) -> Result<RegistrationTemplateInfo, String> {
    inspect_registration_template(template_path.as_deref(), res_dir(&app).as_deref())
}

#[tauri::command]
fn auto_detect_reg_columns(
    excel_path: String,
    sheet_name: String,
    header_row: usize,
    header_row_2: Option<usize>,
) -> Result<RegistrationColumnMapping, String> {
    tools::registration_builder::auto_recognize_excel_columns_ex(&excel_path, &sheet_name, header_row, header_row_2)
}

#[tauri::command]
fn preview_reg_records(config: RegistrationConfig) -> Result<Vec<RegistrationRecordPreview>, String> {
    preview_registration_records(&config)
}

#[tauri::command]
fn generate_reg_docs(app: AppHandle, config: RegistrationConfig) -> Result<RegistrationGenerateResult, String> {
    generate_registrations(&config, res_dir(&app).as_deref())
}

#[tauri::command]
fn preview_file_rename(config: FileGeneratorConfig) -> Result<FilePlanPreview, String> {
    build_file_plan(&config)
}

#[tauri::command]
fn execute_file_rename(actions: Vec<PlannedFileAction>, output_dir: String) -> Result<FileExecutionSummary, String> {
    execute_file_plan(actions, &output_dir)
}

#[tauri::command]
fn scan_pdf_cleaner_cmd(config: PdfCleanScanConfig) -> Result<PdfCleanScanResult, String> {
    scan_pdf_cleaner(&config)
}

#[tauri::command]
fn execute_pdf_cleaner_cmd(plans: Vec<PdfActionPlan>, use_recycle_bin: bool) -> PdfCleanExecResult {
    execute_pdf_cleaner(plans, use_recycle_bin)
}

#[tauri::command]
fn run_validation_cmd(config: ValidationRunConfig) -> Result<ValidationSummary, String> {
    run_vbdlis_validation(&config)
}

#[tauri::command]
fn validate_single_pdf_sig(path: String) -> Result<SignatureResult, String> {
    let p = safe_existing_path(&path).map_err(|e| e.to_string())?;
    Ok(validate_pdf_signature(&p))
}

#[tauri::command]
fn get_help_docs(app: AppHandle) -> Vec<HelpDoc> {
    load_help_docs(res_dir(&app).as_deref())
}

async fn run_sidecar_job(
    app: AppHandle,
    registry: State<'_, JobRegistry>,
    tool: &str,
    method: &str,
    browser_id: String,
    custom_browser_path: Option<String>,
    params: Value,
) -> Result<Value, String> {
    let job_id = new_job_id();
    let cancel_flag = registry.register(&job_id);
    let _tmp = job_temp_dir(&job_id);

    let res = run_hpnet_rpc(
        &app,
        &job_id,
        tool,
        method,
        &browser_id,
        custom_browser_path.as_deref(),
        params,
        cancel_flag,
    )
    .await;

    registry.unregister(&job_id);
    cleanup_job_temp(&job_id);

    match &res {
        Ok(val) => {
            emit_log(&app, &job_id, tool, "info", "Hoàn tất tác vụ.");
            emit_done(&app, &job_id, tool, "done", val.clone());
        }
        Err(err) => {
            emit_log(&app, &job_id, tool, "error", err);
            emit_done(&app, &job_id, tool, "error", serde_json::json!({ "error": err }));
        }
    }
    res
}

#[tauri::command]
async fn run_browser_self_test(
    app: AppHandle,
    registry: State<'_, JobRegistry>,
    browser_id: String,
    custom_browser_path: Option<String>,
) -> Result<Value, String> {
    run_sidecar_job(
        app,
        registry,
        "browser_self_test",
        "self_test",
        browser_id,
        custom_browser_path,
        serde_json::json!({}),
    )
    .await
}

#[tauri::command]
async fn run_hpnet_upload(
    app: AppHandle,
    registry: State<'_, JobRegistry>,
    browser_id: String,
    custom_browser_path: Option<String>,
    params: Value,
) -> Result<Value, String> {
    run_sidecar_job(
        app,
        registry,
        "hpnet_upload",
        "upload_draft",
        browser_id,
        custom_browser_path,
        params,
    )
    .await
}

#[tauri::command]
async fn run_hpnet_approve(
    app: AppHandle,
    registry: State<'_, JobRegistry>,
    browser_id: String,
    custom_browser_path: Option<String>,
    params: Value,
) -> Result<Value, String> {
    run_sidecar_job(
        app,
        registry,
        "hpnet_approve",
        "approve_draft",
        browser_id,
        custom_browser_path,
        params,
    )
    .await
}

#[tauri::command]
async fn run_hpnet_download(
    app: AppHandle,
    registry: State<'_, JobRegistry>,
    browser_id: String,
    custom_browser_path: Option<String>,
    params: Value,
) -> Result<Value, String> {
    run_sidecar_job(
        app,
        registry,
        "hpnet_download",
        "download_pdf",
        browser_id,
        custom_browser_path,
        params,
    )
    .await
}

#[tauri::command]
fn cancel_job(registry: State<'_, JobRegistry>, job_id: String) -> bool {
    registry.cancel(&job_id)
}

#[tauri::command]
fn cancel_all_jobs(registry: State<'_, JobRegistry>) {
    registry.cancel_all();
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .manage(JobRegistry::default())
        .invoke_handler(tauri::generate_handler![
            get_workspace,
            save_workspace_state,
            list_browsers,
            list_sheets,
            get_excel_headers,
            scan_duplicate_parcels,
            execute_duplicate_cleanup,
            export_duplicate_report_cmd,
            load_vbdlis_profiles,
            get_vbdlis_schema,
            save_vbdlis_profile,
            delete_vbdlis_profile,
            preview_vbdlis_excel,
            export_vbdlis_workbook,
            inspect_notice_excel,
            inspect_notice_excel_ex,
            export_notice_inspection_cmd,
            export_file_plan_csv_cmd,
            export_pdf_cleaner_csv_cmd,
            load_tool_profiles_cmd,
            save_tool_profile_cmd,
            delete_tool_profile_cmd,
            open_local_file,
            preview_notice_doc,
            generate_notice_docs,
            inspect_reg_template,
            auto_detect_reg_columns,
            preview_reg_records,
            generate_reg_docs,
            preview_file_rename,
            execute_file_rename,
            scan_pdf_cleaner_cmd,
            execute_pdf_cleaner_cmd,
            run_validation_cmd,
            validate_single_pdf_sig,
            get_help_docs,
            run_browser_self_test,
            run_hpnet_upload,
            run_hpnet_approve,
            run_hpnet_download,
            cancel_job,
            cancel_all_jobs,
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
