export type ThemeMode = "light" | "dark" | "system";

export type ToolId =
  | "workspace"
  | "duplicate_parcel"
  | "excel_builder"
  | "notice_builder"
  | "registration_builder"
  | "file_generator"
  | "hpnet_upload"
  | "hpnet_approve"
  | "hpnet_download"
  | "pdf_cleaner"
  | "vbdlis_validation"
  | "browsers_security"
  | "help";

export interface WorkspaceState {
  source_excel: string;
  sheet_name: string;
  header_row: number;
  work_dir: string;
  output_dir: string;
  generated_docs_dir: string;
  signed_pdf_dir: string;
  vbdlis_upload_excel: string;
  commune_code: string;
  commune_name: string;
  village_name: string;
  address: string;
  prefix: string;
  profile_name: string;
  selected_browser_id: string;
  custom_browser_path: string;
  hpnet_base_url: string;
  source_mapping: Record<string, string>;
}

export interface BrowserInfo {
  id: string;
  name: string;
  engine: "chromium" | "firefox";
  executable_path: string;
  detected: boolean;
}

export interface HeaderColumn {
  letter: string;
  index: number;
  label: string;
}

export interface JobLogEvent {
  job_id: string;
  tool: string;
  level: "info" | "warn" | "error";
  timestamp: string;
  message: string;
}

export interface JobProgressEvent {
  job_id: string;
  tool: string;
  current: number;
  total: number;
  stage: string;
}

export interface JobDoneEvent {
  job_id: string;
  tool: string;
  status: string;
  summary: Record<string, unknown>;
}

export interface HelpDoc {
  id: string;
  title: string;
  content: string;
}

export interface DuplicateScanResult {
  config: Record<string, unknown>;
  records: Array<{
    household: number;
    row: number;
    owner_name: string;
    sheet: string;
    parcel: string;
    area: string | null;
    location: string;
    status: string;
    action: string;
    related_rows: number[];
    selected: boolean;
  }>;
  summary_rows: number[];
  total_rows_scanned: number;
  exact_duplicate_rows: number;
  conflict_rows: number;
}

export interface BuilderProcessResult {
  can_export: boolean;
  rows: Array<Record<string, string>>;
  issues: Array<{
    severity: string;
    code: string;
    message: string;
    source_row: number;
    household_id: string;
    value: string;
  }>;
  stats: Record<string, number>;
}

export interface NoticeInspection {
  source_path: string;
  source_hash: string;
  records: Array<{
    index: number;
    row: number;
    household_id: string;
    owner: string;
    identity: string;
    sheet: string;
    parcel: string;
    area: string;
    location: string;
    valid: boolean;
    error: string;
  }>;
  valid_count: number;
  invalid_count: number;
}

export interface PdfCleanScanResult {
  plans: Array<{
    id: number;
    signed_path: string | null;
    unsigned_path: string | null;
    target_path: string;
    action: string;
    status: string;
    message: string;
    selected: boolean;
  }>;
  ready_count: number;
  warning_count: number;
  skipped_count: number;
}

export interface FieldSchema {
  field_id: string;
  item: string;
  column: string;
  name: string;
  required: boolean;
  mode: string;
  source: string;
  default: string;
  transformer: string;
  fallback: string;
  condition: string;
}

export interface TemplateSchemaDoc {
  schema_sheet: string;
  item_row: number;
  data_start_row: number;
  fields: FieldSchema[];
}

export interface FieldRuleOverride {
  mode: string;
  source: string;
  default: string;
  transformer: string;
  fallback: string;
  required: boolean;
  condition: string;
}

export interface ExcelMappingProfile {
  skip_invalid_data?: boolean;
  source_header_row_2?: number | null;
  profile_name: string;
  commune_code: string;
  address: string;
  prefix: string;
  entity_type: string;
  owner_value: string;
  member_value: string;
  document_type: string;
  item_2_template: string;
  item_49_template: string;
  location_fallback: string;
  location_fallback_value: string;
  invalid_cccd_action: string;
  normalize_names: boolean;
  household_mode: boolean;
  keep_reference_sheets: boolean;
  custom_template_path?: string;
  source_mapping: Record<string, string>;
  field_rules: Record<string, FieldRuleOverride>;
}

export interface ValidationSummary {
  total_parcels: number;
  valid_parcels: number;
  issue_parcels: number;
  ready_to_upload: number;
  need_signature: number;
  missing_or_invalid: number;
  items: Array<{
    sheet: string;
    parcel: string;
    owner: string;
    upload_rows?: number[];
    status: string;
    readiness: string;
    issues: string[];
    description: string;
    recommendation: string;
    tbxn_file: string;
    ddk_file: string;
  }>;
  report_path: string;
  package_dir?: string;
  ready_excel?: string;
  need_signature_excel?: string;
  invalid_excel?: string;
  document_complete_excel?: string;
  document_actions_dir?: string;
}
