use crate::security::{
    app_data_root, atomic_write, ensure_within_base, file_sha256, open_safe_zip, read_zip_entry_bounded,
    safe_existing_path, safe_output_path, sanitize_excel_cell, validate_xml_safety,
};
use crate::tools::land_id::{
    cell_to_string, excel_identifier, fold_vietnamese, infer_gender_from_cccd, is_blank_str, is_summary_label,
    normalize_cccd, normalize_land_identifier, normalize_whitespace, read_excel_rows, sanitize_windows_filename,
};
use crate::tools::notice_builder::templates_dir;
use calamine::{open_workbook_auto, Reader};
use regex::Regex;
use rust_xlsxwriter::{Format, Workbook};
use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet};
use std::fs::{self, File};
use std::io::{Cursor, Write};
use std::path::{Path, PathBuf};
use zip::write::SimpleFileOptions;
use zip::{CompressionMethod, ZipWriter};

const MAX_XLSX_ENTRIES: usize = 500;
const MAX_XLSX_UNCOMPRESSED: u64 = 104_857_600;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FieldSchema {
    pub field_id: String,
    pub item: String,
    pub column: String,
    pub name: String,
    pub required: bool,
    pub mode: String,
    pub source: String,
    pub default: String,
    pub transformer: String,
    pub fallback: String,
    pub condition: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TemplateSchemaDoc {
    pub schema_sheet: String,
    pub item_row: usize,
    pub data_start_row: usize,
    pub fields: Vec<FieldSchema>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct FieldRuleOverride {
    pub mode: String,
    pub source: String,
    pub default: String,
    pub transformer: String,
    pub fallback: String,
    pub required: bool,
    pub condition: String,
}

impl Default for FieldRuleOverride {
    fn default() -> Self {
        Self {
            mode: "fixed".to_string(),
            source: String::new(),
            default: String::new(),
            transformer: String::new(),
            fallback: String::new(),
            required: false,
            condition: String::new(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct ExcelMappingProfile {
    pub profile_name: String,
    pub commune_code: String,
    pub address: String,
    pub prefix: String,
    pub entity_type: String,
    pub owner_value: String,
    pub member_value: String,
    pub document_type: String,
    pub item_2_template: String,
    pub item_49_template: String,
    pub location_fallback: String,
    pub location_fallback_value: String,
    pub invalid_cccd_action: String,
    pub skip_invalid_data: bool,
    pub normalize_names: bool,
    pub household_mode: bool,
    pub keep_reference_sheets: bool,
    pub custom_template_path: String,
    pub source_mapping: HashMap<String, String>,
    pub source_header_row_2: Option<usize>,
    pub field_rules: HashMap<String, FieldRuleOverride>,
}

impl Default for ExcelMappingProfile {
    fn default() -> Self {
        Self {
            profile_name: "Mặc định".to_string(),
            commune_code: String::new(),
            address: String::new(),
            prefix: "CHUACOGIAY".to_string(),
            entity_type: "Hộ gia đình".to_string(),
            owner_value: "Chủ hộ".to_string(),
            member_value: "Thành viên hộ gia đình".to_string(),
            document_type: "Loại 5".to_string(),
            item_2_template: "{PREFIX}_{MA_XA}_{SO_TO}_{SO_THUA}".to_string(),
            item_49_template: "{PREFIX}_{MA_XA}_{SO_TO}_{SO_THUA}-TBXN.pdf, {PREFIX}_{MA_XA}_{SO_TO}_{SO_THUA}-DDK.pdf".to_string(),
            location_fallback: "address".to_string(),
            location_fallback_value: String::new(),
            invalid_cccd_action: "keep".to_string(),
            skip_invalid_data: true,
            normalize_names: true,
            household_mode: true,
            keep_reference_sheets: false,
            custom_template_path: String::new(),
            source_mapping: HashMap::new(),
            source_header_row_2: None,
            field_rules: HashMap::new(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BuilderIssue {
    pub severity: String,
    pub code: String,
    pub message: String,
    pub source_row: usize,
    pub household_id: String,
    pub value: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BuilderProcessResult {
    pub can_export: bool,
    pub rows: Vec<HashMap<String, String>>,
    pub issues: Vec<BuilderIssue>,
    pub stats: HashMap<String, usize>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BuilderExportResult {
    pub output_path: String,
    pub report_path: String,
    pub verification_pass: bool,
    pub checks: HashMap<String, bool>,
}

#[derive(Debug, Clone)]
struct Person {
    name: String,
    cccd: String,
    birth_date: String,
    is_head: bool,
}

#[derive(Debug, Clone)]
struct Parcel {
    source_row: usize,
    sheet_number: String,
    parcel_number: String,
    area: String,
    location: String,
    gcn_values: HashMap<String, String>,
}

#[derive(Debug, Clone)]
struct Household {
    household_id: String,
    people: Vec<Person>,
    parcels: Vec<Parcel>,
}

pub fn load_template_schema(resource_dir: Option<&Path>) -> Result<TemplateSchemaDoc, String> {
    let base = if let Some(r) = resource_dir {
        r.join("config")
    } else {
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("resources").join("config")
    };
    let raw = fs::read_to_string(base.join("template_schema.json"))
        .map_err(|e| format!("Không đọc được template_schema.json: {}", e))?;
    serde_json::from_str(&raw).map_err(|e| format!("Lỗi parse template_schema.json: {}", e))
}

pub fn user_profiles_path() -> PathBuf {
    app_data_root().join("profiles.json")
}

pub fn load_profiles(resource_dir: Option<&Path>) -> HashMap<String, ExcelMappingProfile> {
    let base = if let Some(r) = resource_dir {
        r.join("config")
    } else {
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("resources").join("config")
    };
    let mut map: HashMap<String, ExcelMappingProfile> = fs::read_to_string(base.join("profiles.json"))
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_default();
    if let Ok(user_raw) = fs::read_to_string(user_profiles_path()) {
        if let Ok(user_map) = serde_json::from_str::<HashMap<String, ExcelMappingProfile>>(&user_raw) {
            for (k, v) in user_map {
                map.insert(k, v);
            }
        }
    }
    map
}

pub fn save_profile(profile: ExcelMappingProfile, resource_dir: Option<&Path>) -> Result<HashMap<String, ExcelMappingProfile>, String> {
    let name = profile.profile_name.trim();
    if name.is_empty() {
        return Err("Tên hồ sơ cấu hình không được để trống.".to_string());
    }
    let path = user_profiles_path();
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    let mut user_map: HashMap<String, ExcelMappingProfile> = fs::read_to_string(&path)
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_default();
    user_map.insert(name.to_string(), profile);
    let json = serde_json::to_string_pretty(&user_map).map_err(|e| e.to_string())?;
    atomic_write(&path, json.as_bytes()).map_err(|e| e.to_string())?;
    Ok(load_profiles(resource_dir))
}

pub fn delete_profile(profile_name: &str, resource_dir: Option<&Path>) -> Result<HashMap<String, ExcelMappingProfile>, String> {
    let path = user_profiles_path();
    let mut user_map: HashMap<String, ExcelMappingProfile> = fs::read_to_string(&path)
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_default();
    user_map.remove(profile_name);
    let json = serde_json::to_string_pretty(&user_map).map_err(|e| e.to_string())?;
    atomic_write(&path, json.as_bytes()).map_err(|e| e.to_string())?;
    Ok(load_profiles(resource_dir))
}

pub fn default_vbdlis_template(resource_dir: Option<&Path>) -> Result<PathBuf, String> {
    let p = templates_dir(resource_dir).join("BieuMauThuThapThongTinGiayChungNhan.xlsx");
    if !p.is_file() {
        return Err(format!("Không tìm thấy biểu mẫu VBDLIS: {}", p.display()));
    }
    Ok(p)
}

fn mapped_val<'a>(row: &'a HashMap<String, String>, mapping: &HashMap<String, String>, key: &str) -> &'a str {
    mapping
        .get(key)
        .and_then(|col| row.get(&col.to_ascii_uppercase()))
        .map(|s| s.as_str())
        .unwrap_or("")
}

fn safe_template_replace(tpl: &str, vals: &HashMap<&str, String>) -> String {
    let re = Regex::new(r"\{\{([A-Z_0-9]+)\}\}|\{([A-Z_0-9]+)\}").unwrap();
    re.replace_all(tpl, |caps: &regex::Captures| {
        let k = caps.get(1).or_else(|| caps.get(2)).map(|m| m.as_str()).unwrap_or("");
        vals.get(k).cloned().unwrap_or_default()
    })
    .into_owned()
}

pub fn process_vbdlis_excel(
    source_excel: &str,
    sheet_name: &str,
    header_row: usize,
    profile: &ExcelMappingProfile,
    resource_dir: Option<&Path>,
) -> Result<BuilderProcessResult, String> {
    let path = safe_existing_path(source_excel).map_err(|e| e.to_string())?;
    let schema = load_template_schema(resource_dir)?;
    let raw_rows = read_excel_rows(&path, sheet_name, profile.source_header_row_2.unwrap_or(header_row) + 1)?;
    let mapping = &profile.source_mapping;

    let mut households: Vec<Household> = Vec::new();
    let mut issues: Vec<BuilderIssue> = Vec::new();
    let mut summary_rows_skipped = 0usize;
    let mut duplicate_parcels_removed = 0usize;
    let mut current: Option<Household> = None;
    let mut implicit_id = 0usize;

    let finish_household = |hh_opt: Option<Household>,
                            out: &mut Vec<Household>,
                            issues: &mut Vec<BuilderIssue>,
                            dup_count: &mut usize| {
        let Some(mut hh) = hh_opt else { return };
        let mut seen = HashSet::new();
        let mut unique = Vec::new();
        for p in hh.parcels {
            let key = (p.sheet_number.clone(), p.parcel_number.clone(), p.area.clone(), p.location.clone());
            if !seen.insert(key) {
                *dup_count += 1;
                issues.push(BuilderIssue {
                    severity: "INFO".to_string(),
                    code: "DUPLICATE_PARCEL_REMOVED".to_string(),
                    message: "Đã loại một dòng thửa trùng hoàn toàn trong cùng hộ.".to_string(),
                    source_row: p.source_row,
                    household_id: hh.household_id.clone(),
                    value: format!("{}/{}", p.sheet_number, p.parcel_number),
                });
                continue;
            }
            unique.push(p);
        }
        hh.parcels = unique;
        if hh.people.is_empty() {
            issues.push(BuilderIssue {
                severity: "ERROR".to_string(),
                code: "HOUSEHOLD_WITHOUT_PERSON".to_string(),
                message: "Hộ không có người hợp lệ.".to_string(),
                source_row: 0,
                household_id: hh.household_id.clone(),
                value: String::new(),
            });
        }
        if hh.parcels.is_empty() {
            issues.push(BuilderIssue {
                severity: "WARNING".to_string(),
                code: "HOUSEHOLD_WITHOUT_PARCEL".to_string(),
                message: "Hộ không có thửa hợp lệ nên không sinh dòng output.".to_string(),
                source_row: 0,
                household_id: hh.household_id.clone(),
                value: String::new(),
            });
        }
        out.push(hh);
    };

    for (rnum, row) in raw_rows {
        let formula_errors: Vec<_> = mapping.keys().filter(|key| mapped_val(&row, mapping, key).trim().starts_with('#')).collect();
        if !formula_errors.is_empty() {
            issues.push(BuilderIssue { severity: "ERROR".into(), code: "SOURCE_CELL_ERROR".into(), source_row: rnum,
                household_id: String::new(), value: String::new(),
                message: format!("Dòng {}: ô nguồn báo lỗi hoặc công thức chưa có kết quả ({}). Mở Excel, tính lại và lưu file.",
                    rnum, formula_errors.iter().map(|s| s.as_str()).collect::<Vec<_>>().join(", ")) });
            continue;
        }
        let name_val = mapped_val(&row, mapping, "person_name");
        let stt_val = mapped_val(&row, mapping, "household_stt");
        let cccd_raw = mapped_val(&row, mapping, "cccd");
        let birth_raw = mapped_val(&row, mapping, "birth_date");

        let is_sum = is_summary_label(name_val)
            || (is_blank_str(name_val) && is_summary_label(stt_val));
        if is_sum && is_blank_str(cccd_raw) && is_blank_str(birth_raw) {
            summary_rows_skipped += 1;
            issues.push(BuilderIssue {
                severity: "INFO".to_string(),
                code: "SUMMARY_ROW_SKIPPED".to_string(),
                message: format!("Đã bỏ qua dòng tổng hợp '{}'.", normalize_whitespace(name_val)),
                source_row: rnum,
                household_id: current.as_ref().map(|h| h.household_id.clone()).unwrap_or_default(),
                value: normalize_whitespace(name_val),
            });
            continue;
        }

        let starts = if profile.household_mode {
            !is_blank_str(stt_val)
        } else {
            true
        };
        if starts {
            finish_household(current.take(), &mut households, &mut issues, &mut duplicate_parcels_removed);
            implicit_id += 1;
            let hid = if !profile.household_mode {
                rnum.to_string()
            } else {
                let id = excel_identifier(stt_val);
                if id.is_empty() { implicit_id.to_string() } else { id }
            };
            current = Some(Household {
                household_id: hid,
                people: Vec::new(),
                parcels: Vec::new(),
            });
        } else if current.is_none() {
            continue;
        }

        let hh = current.as_mut().unwrap();
        if !is_blank_str(name_val) {
            let mut name = normalize_whitespace(name_val);
            if profile.normalize_names {
                name = name.to_uppercase();
            }
            let (mut cccd, cccd_valid) = normalize_cccd(cccd_raw);
            if cccd.is_empty() {
                issues.push(BuilderIssue {
                    severity: "ERROR".to_string(),
                    code: "MISSING_CCCD".to_string(),
                    message: "CCCD là bắt buộc; người này đang thiếu CCCD.".to_string(),
                    source_row: rnum,
                    household_id: hh.household_id.clone(),
                    value: name.clone(),
                });
            } else if !cccd_valid {
                issues.push(BuilderIssue {
                    severity: if profile.invalid_cccd_action == "error" { "ERROR" } else { "WARNING" }.to_string(),
                    code: "INVALID_CCCD".to_string(),
                    message: "CCCD/CMND không ở dạng chuẩn 9 hoặc 12 chữ số.".to_string(),
                    source_row: rnum,
                    household_id: hh.household_id.clone(),
                    value: name.clone(),
                });
                if profile.invalid_cccd_action == "blank" {
                    cccd.clear();
                }
            }
            let exists = hh.people.iter().any(|p| p.name.eq_ignore_ascii_case(&name) && p.cccd == cccd);
            if !exists {
                let is_head = hh.people.is_empty();
                hh.people.push(Person {
                    name,
                    cccd,
                    birth_date: normalize_whitespace(birth_raw),
                    is_head,
                });
            }
        }

        let sheet_raw = mapped_val(&row, mapping, "sheet_number");
        let parcel_raw = mapped_val(&row, mapping, "parcel_number");
        if !is_blank_str(sheet_raw) || !is_blank_str(parcel_raw) {
            let s_norm = normalize_land_identifier(sheet_raw);
            let p_norm = normalize_land_identifier(parcel_raw);
            if s_norm.is_empty() || p_norm.is_empty() {
                issues.push(BuilderIssue {
                    severity: "ERROR".to_string(),
                    code: "INVALID_LAND_IDENTIFIER".to_string(),
                    message: "Số tờ hoặc số thửa không phải số nguyên dương.".to_string(),
                    source_row: rnum,
                    household_id: hh.household_id.clone(),
                    value: format!("{}/{}", sheet_raw, parcel_raw),
                });
            } else {
                let mut gcn_values = HashMap::new();
                for key in ["gcn_issue_number", "gcn_issue_date", "gcn_registry_number", "gcn_type", "gcn_authority"] {
                    let v = normalize_whitespace(mapped_val(&row, mapping, key));
                    if !v.is_empty() {
                        gcn_values.insert(key.to_string(), v);
                    }
                }
                hh.parcels.push(Parcel {
                    source_row: rnum,
                    sheet_number: s_norm,
                    parcel_number: p_norm,
                    area: normalize_whitespace(mapped_val(&row, mapping, "area")),
                    location: normalize_whitespace(mapped_val(&row, mapping, "land_location")),
                    gcn_values,
                });
            }
        }
    }
    finish_household(current.take(), &mut households, &mut issues, &mut duplicate_parcels_removed);

    // Cross-household parcel reconciliation matching TBXN (commit 8152701):
    // - Same head (name + CCCD) repeating an identical parcel under another STT -> keep first row only.
    // - Different households or conflicting parcel data -> skip all when skip_invalid_data is enabled (WARNING),
    //   or emit ERROR when skipping is off.
    let mut occurrences: HashMap<(String, String), Vec<(usize, usize)>> = HashMap::new();
    for (hi, hh) in households.iter().enumerate() {
        for (pi, p) in hh.parcels.iter().enumerate() {
            if !p.sheet_number.is_empty() && !p.parcel_number.is_empty() {
                occurrences
                    .entry((p.sheet_number.clone(), p.parcel_number.clone()))
                    .or_default()
                    .push((hi, pi));
            }
        }
    }
    let owner_key = |hh: &Household| -> (String, String) {
        if let Some(head) = hh.people.iter().find(|p| p.is_head).or_else(|| hh.people.first()) {
            (fold_vietnamese(&head.name), head.cccd.clone())
        } else {
            (String::new(), String::new())
        }
    };
    let mut drop_parcels: HashSet<(usize, usize)> = HashSet::new();
    let mut cross_household_conflicts = 0usize;
    for ((sheet, parcel), found) in occurrences {
        let distinct_hhs: HashSet<usize> = found.iter().map(|&(hi, _)| hi).collect();
        if distinct_hhs.len() < 2 {
            continue;
        }
        let rows_str = found
            .iter()
            .map(|&(hi, pi)| households[hi].parcels[pi].source_row.to_string())
            .collect::<Vec<_>>()
            .join(", ");
        let (first_hi, first_pi) = found[0];
        let first_p = &households[first_hi].parcels[first_pi];
        let first_owner = owner_key(&households[first_hi]);
        let same = found[1..].iter().all(|&(hi, pi)| {
            let p = &households[hi].parcels[pi];
            p.area == first_p.area
                && p.location == first_p.location
                && p.gcn_values == first_p.gcn_values
                && owner_key(&households[hi]) == first_owner
        });
        if same {
            for &(hi, pi) in &found[1..] {
                drop_parcels.insert((hi, pi));
                duplicate_parcels_removed += 1;
                issues.push(BuilderIssue {
                    severity: "WARNING".to_string(),
                    code: "DUPLICATE_PARCEL_ACROSS_HOUSEHOLDS".to_string(),
                    message: format!(
                        "Cùng chủ hộ, cùng tờ/thửa đã có ở dòng {}; chỉ giữ một dòng.",
                        first_p.source_row
                    ),
                    source_row: households[hi].parcels[pi].source_row,
                    household_id: households[hi].household_id.clone(),
                    value: format!("{}/{} (dòng {})", sheet, parcel, rows_str),
                });
            }
            continue;
        }
        cross_household_conflicts += 1;
        let skip = profile.skip_invalid_data;
        for &(hi, pi) in &found {
            if skip {
                drop_parcels.insert((hi, pi));
            }
            issues.push(BuilderIssue {
                severity: if skip { "WARNING" } else { "ERROR" }.to_string(),
                code: "PARCEL_CONFLICT_ACROSS_HOUSEHOLDS".to_string(),
                message: format!(
                    "Tờ/thửa {}/{} có ở nhiều hộ khác nhau (dòng {}). {}",
                    sheet,
                    parcel,
                    rows_str,
                    if skip {
                        "Đã bỏ cả nhóm, giống công cụ tạo TBXN."
                    } else {
                        "Sửa số tờ/thửa trong file nguồn trước khi xuất."
                    }
                ),
                source_row: households[hi].parcels[pi].source_row,
                household_id: households[hi].household_id.clone(),
                value: format!("{}/{}", sheet, parcel),
            });
        }
    }
    if !drop_parcels.is_empty() {
        for (hi, hh) in households.iter_mut().enumerate() {
            let mut kept = Vec::with_capacity(hh.parcels.len());
            for (pi, p) in hh.parcels.drain(..).enumerate() {
                if !drop_parcels.contains(&(hi, pi)) {
                    kept.push(p);
                }
            }
            hh.parcels = kept;
        }
    }

    let mut output_rows: Vec<HashMap<String, String>> = Vec::new();
    let mut stt = 0usize;
    let mut valid_cccd = 0usize;

    for hh in &households {
        for parcel in &hh.parcels {
            let loc = if !parcel.location.is_empty() {
                parcel.location.clone()
            } else if profile.location_fallback == "address" {
                profile.address.clone()
            } else if profile.location_fallback == "value" {
                profile.location_fallback_value.clone()
            } else {
                String::new()
            };

            for person in &hh.people {
                stt += 1;
                if normalize_cccd(&person.cccd).1 {
                    valid_cccd += 1;
                }
                let gcn_num = parcel.gcn_values.get("gcn_issue_number").cloned().unwrap_or_default();
                let mut tvals: HashMap<&str, String> = HashMap::new();
                tvals.insert("PREFIX", profile.prefix.clone());
                tvals.insert("MA_XA", profile.commune_code.clone());
                tvals.insert("MADVHC", profile.commune_code.clone());
                tvals.insert("SO_TO", parcel.sheet_number.clone());
                tvals.insert("SOTO", parcel.sheet_number.clone());
                tvals.insert("SO_THUA", parcel.parcel_number.clone());
                tvals.insert("SOTHUA", parcel.parcel_number.clone());
                tvals.insert("HO_TEN", person.name.clone());
                tvals.insert("CCCD", person.cccd.clone());
                tvals.insert("DIA_CHI", profile.address.clone());
                tvals.insert("XU_DONG", loc.clone());
                tvals.insert("STT", stt.to_string());
                tvals.insert("GCN", gcn_num.clone());

                let mut out_row = HashMap::new();
                for field in &schema.fields {
                    let rule = profile.field_rules.get(&field.field_id);
                    let mode = rule.map(|r| r.mode.as_str()).unwrap_or(field.mode.as_str());
                    let default_val = rule.map(|r| r.default.as_str()).unwrap_or(field.default.as_str());
                    let transformer = rule
                        .filter(|r| !r.transformer.is_empty())
                        .map(|r| r.transformer.as_str())
                        .unwrap_or(field.transformer.as_str());
                    let condition = rule
                        .filter(|r| !r.condition.is_empty())
                        .map(|r| r.condition.as_str())
                        .unwrap_or(field.condition.as_str());
                    let source = rule
                        .filter(|r| !r.source.is_empty())
                        .map(|r| r.source.as_str())
                        .unwrap_or(field.source.as_str());

                    let val = if field.transformer == "gender" {
                        infer_gender_from_cccd(&person.cccd).to_string()
                    } else if mode == "blank" {
                        String::new()
                    } else if mode == "fixed" || mode == "keep_template" {
                        default_val.to_string()
                    } else if mode == "computed" {
                        match transformer {
                            "output_stt" => stt.to_string(),
                            "commune_code" => profile.commune_code.clone(),
                            "dossier_name" => safe_template_replace(&profile.item_2_template, &tvals),
                            "dossier_or_gcn_issue_number" => {
                                if !gcn_num.is_empty() {
                                    gcn_num.clone()
                                } else {
                                    safe_template_replace(&profile.item_2_template, &tvals)
                                }
                            }
                            "person_name" => person.name.clone(),
                            "cccd" | "identity_copy" => person.cccd.clone(),
                            "birth_date" => person.birth_date.clone(),
                            "gender" => infer_gender_from_cccd(&person.cccd).to_string(),
                            "address" => profile.address.clone(),
                            "entity_type" => profile.entity_type.clone(),
                            "role" => {
                                if person.is_head {
                                    profile.owner_value.clone()
                                } else {
                                    profile.member_value.clone()
                                }
                            }
                            "sheet_number" => parcel.sheet_number.clone(),
                            "parcel_number" => parcel.parcel_number.clone(),
                            "land_location" => loc.clone(),
                            "area" | "area_copy" => parcel.area.clone(),
                            "document_files" => safe_template_replace(&profile.item_49_template, &tvals),
                            "document_type" => profile.document_type.clone(),
                            _ => default_val.to_string(),
                        }
                    } else if mode == "conditional" {
                        if condition == "has_cccd" && person.cccd.is_empty() {
                            String::new()
                        } else if condition == "has_gcn" && parcel.gcn_values.is_empty() {
                            String::new()
                        } else if !source.is_empty() {
                            parcel.gcn_values.get(source).cloned().unwrap_or_else(|| default_val.to_string())
                        } else {
                            default_val.to_string()
                        }
                    } else {
                        String::new()
                    };
                    out_row.insert(field.column.clone(), val);
                }
                output_rows.push(out_row);
            }
        }
    }

    let has_errors = issues.iter().any(|i| i.severity == "ERROR");
    let mut stats = HashMap::new();
    stats.insert("households".to_string(), households.len());
    stats.insert("people".to_string(), households.iter().map(|h| h.people.len()).sum());
    stats.insert("parcels".to_string(), households.iter().map(|h| h.parcels.len()).sum());
    stats.insert("output_rows".to_string(), output_rows.len());
    stats.insert("summary_rows_skipped".to_string(), summary_rows_skipped);
    stats.insert("duplicate_parcels_removed".to_string(), duplicate_parcels_removed);
    stats.insert("cross_household_conflicts".to_string(), cross_household_conflicts);
    stats.insert("valid_cccd".to_string(), valid_cccd);

    Ok(BuilderProcessResult {
        can_export: !has_errors && !output_rows.is_empty(),
        rows: output_rows,
        issues,
        stats,
    })
}

fn xml_escape_text(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for ch in s.chars() {
        match ch {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            '"' => out.push_str("&quot;"),
            _ => out.push(ch),
        }
    }
    out
}

fn patch_sheet1_xml(
    sheet_xml: &str,
    rows: &[HashMap<String, String>],
    fields: &[FieldSchema],
    item_row: usize,
) -> Result<String, String> {
    let close_tag = "</sheetData>";
    let close_pos = sheet_xml
        .find(close_tag)
        .ok_or_else(|| "Sheet1.xml trong biểu mẫu VBDLIS thiếu </sheetData>.".to_string())?;

    // Remove any template rows after item_row if present
    let mut prefix = sheet_xml[..close_pos].to_string();
    let re_extra_row = Regex::new(r#"(?s)<row\b[^>]*\br="(\d+)"[^>]*>.*?</row>"#).unwrap();
    let mut cut_at = None;
    for cap in re_extra_row.captures_iter(&prefix) {
        if let Some(m) = cap.get(0) {
            let rnum: usize = cap.get(1).and_then(|g| g.as_str().parse().ok()).unwrap_or(0);
            if rnum > item_row {
                cut_at = Some(m.start());
                break;
            }
        }
    }
    if let Some(pos) = cut_at {
        prefix.truncate(pos);
    }

    let mut rows_xml = String::with_capacity(rows.len() * 512);
    for (idx, row_data) in rows.iter().enumerate() {
        let excel_row = item_row + 1 + idx;
        rows_xml.push_str(&format!("<row r=\"{}\">", excel_row));
        for field in fields {
            let raw_val = row_data.get(&field.column).map(|s| s.as_str()).unwrap_or("");
            if raw_val.is_empty() {
                continue;
            }
            let safe_val = sanitize_excel_cell(raw_val);
            rows_xml.push_str(&format!(
                "<c r=\"{}{}\" t=\"inlineStr\"><is><t xml:space=\"preserve\">{}</t></is></c>",
                field.column,
                excel_row,
                xml_escape_text(&safe_val)
            ));
        }
        rows_xml.push_str("</row>");
    }

    let mut combined = String::with_capacity(prefix.len() + rows_xml.len() + sheet_xml.len() - close_pos);
    combined.push_str(&prefix);
    combined.push_str(&rows_xml);
    combined.push_str(&sheet_xml[close_pos..]);

    let end_row = item_row + rows.len();
    let re_dim = Regex::new(r#"<dimension ref="[A-Z]+\d+:[A-Z]+\d+"/>"#).unwrap();
    let updated = re_dim
        .replace(&combined, format!("<dimension ref=\"A1:BI{}\"/>", end_row))
        .into_owned();
    Ok(updated)
}

pub fn export_vbdlis_excel(
    result: &BuilderProcessResult,
    profile: &ExcelMappingProfile,
    output_folder: &str,
    output_filename: &str,
    resource_dir: Option<&Path>,
) -> Result<BuilderExportResult, String> {
    if !result.can_export {
        return Err("Dữ liệu còn lỗi hoặc trống, không thể export.".to_string());
    }
    let out_dir = safe_output_path(output_folder).map_err(|e| e.to_string())?;
    fs::create_dir_all(&out_dir).map_err(|e| e.to_string())?;
    let tpl_path = if !profile.custom_template_path.trim().is_empty() {
        safe_existing_path(&profile.custom_template_path).map_err(|e| e.to_string())?
    } else {
        default_vbdlis_template(resource_dir)?
    };
    let tpl_hash_before = file_sha256(&tpl_path).map_err(|e| e.to_string())?;
    let schema = load_template_schema(resource_dir)?;
    let main_sheet_name = schema.schema_sheet.clone();
    let item_row = schema.item_row;

    let tpl_file = File::open(&tpl_path).map_err(|e| e.to_string())?;
    let mut archive = open_safe_zip(tpl_file, MAX_XLSX_ENTRIES, MAX_XLSX_UNCOMPRESSED)
        .map_err(|e| format!("Không đọc được biểu mẫu VBDLIS: {}", e))?;

    let re_extra_sheet = Regex::new(r#"<sheet\b[^>]*\bsheetId="(?:[2-9]|\d{2,})"[^>]*/>"#).unwrap();
    let re_extra_rel = Regex::new(r#"<Relationship\b[^>]*\bTarget="worksheets/sheet(?:[2-9]|\d{2,})\.xml"[^>]*/>"#).unwrap();
    let re_extra_ct = Regex::new(r#"<Override\b[^>]*\bPartName="/xl/worksheets/sheet(?:[2-9]|\d{2,})\.xml"[^>]*/>"#).unwrap();
    let re_active_tab = Regex::new(r#"activeTab="\d+""#).unwrap();
    let re_extra_ws_path = Regex::new(r#"^xl/worksheets/(?:_rels/)?sheet(?:[2-9]|\d{2,})\.xml(?:\.rels)?$"#).unwrap();

    let mut out_buf = Cursor::new(Vec::new());
    let mut remaining_bytes = MAX_XLSX_UNCOMPRESSED;
    {
        let mut zw = ZipWriter::new(&mut out_buf);
        let opts = SimpleFileOptions::default().compression_method(CompressionMethod::Deflated);
        for i in 0..archive.len() {
            let entry = archive.by_index(i).map_err(|e| e.to_string())?;
            let name = entry.name().to_string();
            if entry.is_dir() {
                zw.add_directory(&name, opts).map_err(|e| e.to_string())?;
                continue;
            }
            if !profile.keep_reference_sheets && re_extra_ws_path.is_match(&name) {
                continue;
            }
            let data = read_zip_entry_bounded(entry, MAX_XLSX_UNCOMPRESSED, &mut remaining_bytes)
                .map_err(|e| e.to_string())?;
            if name.to_ascii_lowercase().ends_with(".xml") || name.to_ascii_lowercase().ends_with(".rels") {
                validate_xml_safety(&data).map_err(|e| e.to_string())?;
            }
            zw.start_file(&name, opts).map_err(|e| e.to_string())?;
            if name == "xl/worksheets/sheet1.xml" {
                let xml = String::from_utf8(data).map_err(|_| "sheet1.xml không phải UTF-8.".to_string())?;
                let patched = patch_sheet1_xml(&xml, &result.rows, &schema.fields, item_row)?;
                zw.write_all(patched.as_bytes()).map_err(|e| e.to_string())?;
            } else if name == "xl/workbook.xml" && !profile.keep_reference_sheets {
                let xml = String::from_utf8(data).map_err(|_| "workbook.xml không phải UTF-8.".to_string())?;
                let without_extra = re_extra_sheet.replace_all(&xml, "").into_owned();
                let patched = re_active_tab.replace_all(&without_extra, "activeTab=\"0\"").into_owned();
                zw.write_all(patched.as_bytes()).map_err(|e| e.to_string())?;
            } else if name == "xl/_rels/workbook.xml.rels" && !profile.keep_reference_sheets {
                let xml = String::from_utf8(data).map_err(|_| "workbook.xml.rels không phải UTF-8.".to_string())?;
                let patched = re_extra_rel.replace_all(&xml, "").into_owned();
                zw.write_all(patched.as_bytes()).map_err(|e| e.to_string())?;
            } else if name == "[Content_Types].xml" && !profile.keep_reference_sheets {
                let xml = String::from_utf8(data).map_err(|_| "[Content_Types].xml không phải UTF-8.".to_string())?;
                let patched = re_extra_ct.replace_all(&xml, "").into_owned();
                zw.write_all(patched.as_bytes()).map_err(|e| e.to_string())?;
            } else {
                zw.write_all(&data).map_err(|e| e.to_string())?;
            }
        }
        zw.finish().map_err(|e| e.to_string())?;
    }

    let raw_name = if output_filename.trim().is_empty() {
        "VBDLIS_Output.xlsx"
    } else {
        output_filename.trim()
    };
    let base_only = Path::new(raw_name)
        .file_name()
        .and_then(|s| s.to_str())
        .unwrap_or("VBDLIS_Output.xlsx");
    let mut safe_name = sanitize_windows_filename(base_only);
    if !safe_name.to_ascii_lowercase().ends_with(".xlsx") {
        safe_name.push_str(".xlsx");
    }
    let output_path = ensure_within_base(&out_dir, &out_dir.join(&safe_name)).map_err(|e| e.to_string())?;
    atomic_write(&output_path, &out_buf.into_inner()).map_err(|e| e.to_string())?;

    if file_sha256(&tpl_path).map_err(|e| e.to_string())? != tpl_hash_before {
        return Err("Template gốc đã bị thay đổi ngoài ý muốn.".to_string());
    }

    // Verification pass via calamine
    let mut verify_book = open_workbook_auto(&output_path)
        .map_err(|e| format!("Không kiểm chứng được file output: {}", e))?;
    let vws = verify_book
        .worksheet_range(&main_sheet_name)
        .map_err(|e| format!("File output thiếu sheet chính '{}': {}", main_sheet_name, e))?;
    let mut checks = HashMap::new();
    checks.insert("exists".to_string(), output_path.is_file());
    let mut stt_ok = true;
    let mut area_ok = true;
    let mut cccd_ok = true;
    for (idx, _r) in result.rows.iter().enumerate() {
        let er0 = item_row + idx; // 0-based calamine row index for Excel row (item_row + 1 + idx)
        let stt_val = vws.get((er0, 0)).map(cell_to_string).unwrap_or_default();
        if stt_val.trim() != (idx + 1).to_string() {
            stt_ok = false;
        }
        let y_val = vws.get((er0, 24)).map(cell_to_string).unwrap_or_default();
        let aa_val = vws.get((er0, 26)).map(cell_to_string).unwrap_or_default();
        if y_val != aa_val {
            area_ok = false;
        }
        let i_val = vws.get((er0, 8)).map(cell_to_string).unwrap_or_default();
        if i_val.trim().is_empty() {
            cccd_ok = false;
        }
    }
    checks.insert("stt_sequential".to_string(), stt_ok);
    checks.insert("area_copy_ok".to_string(), area_ok);
    checks.insert("cccd_non_empty".to_string(), cccd_ok);
    let verification_pass = checks.values().all(|&v| v);

    // Diagnostic report
    let report_path = out_dir.join(format!(
        "{}_audit_report.xlsx",
        output_path.file_stem().and_then(|s| s.to_str()).unwrap_or("VBDLIS")
    ));
    let mut rwb = Workbook::new();
    let rws = rwb.add_worksheet();
    let _ = rws.set_name("BaoCaoKiemTra");
    let bold = Format::new().set_bold();
    for (c, h) in ["Mức độ", "Mã", "Dòng nguồn", "Hộ", "Nội dung", "Giá trị"].iter().enumerate() {
        rws.write_string_with_format(0, c as u16, *h, &bold).map_err(|e| e.to_string())?;
    }
    for (i, iss) in result.issues.iter().enumerate() {
        let r = (i + 1) as u32;
        rws.write_string(r, 0, &iss.severity).map_err(|e| e.to_string())?;
        rws.write_string(r, 1, &iss.code).map_err(|e| e.to_string())?;
        rws.write_number(r, 2, iss.source_row as f64).map_err(|e| e.to_string())?;
        rws.write_string(r, 3, sanitize_excel_cell(&iss.household_id)).map_err(|e| e.to_string())?;
        rws.write_string(r, 4, sanitize_excel_cell(&iss.message)).map_err(|e| e.to_string())?;
        rws.write_string(r, 5, sanitize_excel_cell(&iss.value)).map_err(|e| e.to_string())?;
    }
    let rbuf = rwb.save_to_buffer().map_err(|e| e.to_string())?;
    atomic_write(&report_path, &rbuf).map_err(|e| e.to_string())?;

    Ok(BuilderExportResult {
        output_path: output_path.display().to_string(),
        report_path: report_path.display().to_string(),
        verification_pass,
        checks,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_vbdlis_excel_builder_smoke_equivalent() {
        let dir = tempfile::tempdir().unwrap();
        let src = dir.path().join("synthetic.xlsx");
        let mut wb = Workbook::new();
        let ws = wb.add_worksheet();
        let _ = ws.set_name("Du lieu");
        for (c, h) in ["STT", "Họ tên", "CCCD", "Số tờ", "Số thửa", "Diện tích"].iter().enumerate() {
            ws.write_string(0, c as u16, *h).unwrap();
        }
        ws.write_number(1, 0, 1).unwrap();
        ws.write_string(1, 1, "Nguyễn Văn Kiểm Thử").unwrap();
        ws.write_string(1, 2, "031080001234").unwrap();
        ws.write_number(1, 3, 10).unwrap();
        ws.write_number(1, 4, 300).unwrap();
        ws.write_number(1, 5, 100).unwrap();
        ws.write_string(2, 1, "TỔNG DT").unwrap();
        ws.write_number(2, 5, 100).unwrap();
        wb.save(&src).unwrap();

        let original_bytes = fs::read(&src).unwrap();
        let mut profile = ExcelMappingProfile::default();
        profile.commune_code = "10930".to_string();
        profile.address = "Địa chỉ kiểm thử".to_string();
        profile.source_mapping.insert("household_stt".into(), "A".into());
        profile.source_mapping.insert("person_name".into(), "B".into());
        profile.source_mapping.insert("cccd".into(), "C".into());
        profile.source_mapping.insert("sheet_number".into(), "D".into());
        profile.source_mapping.insert("parcel_number".into(), "E".into());
        profile.source_mapping.insert("area".into(), "F".into());
        profile.field_rules.insert(
            "MUC_29".into(),
            FieldRuleOverride {
                mode: "fixed".into(),
                default: "Không xác định".into(),
                required: true,
                ..Default::default()
            },
        );

        let proc_res = process_vbdlis_excel(&src.display().to_string(), "Du lieu", 1, &profile, None).unwrap();
        assert!(proc_res.can_export, "{:?}", proc_res.issues);
        assert_eq!(proc_res.rows.len(), 1);
        assert_eq!(proc_res.stats["summary_rows_skipped"], 1);

        let exp = export_vbdlis_excel(&proc_res, &profile, &dir.path().display().to_string(), "output.xlsx", None).unwrap();
        assert!(exp.verification_pass);
        assert!(Path::new(&exp.report_path).is_file());

        let mut saved = open_workbook_auto(&exp.output_path).unwrap();
        assert_eq!(saved.sheet_names(), &["Sheet1"]);
        let sws = saved.worksheet_range("Sheet1").unwrap();
        // Row 5 (0-based index 4): AD = col 29, K = col 10, I = col 8
        assert_eq!(sws.get((4, 29)).map(cell_to_string).unwrap_or_default(), "Không xác định");
        assert_eq!(sws.get((4, 10)).map(cell_to_string).unwrap_or_default(), "Nam");
        assert_eq!(sws.get((4, 8)).map(cell_to_string).unwrap_or_default(), "031080001234");
        assert_eq!(fs::read(&src).unwrap(), original_bytes);
    }

    #[test]
    fn test_cross_household_parity_and_five_members_ten_parcels_product() {
        let dir = tempfile::tempdir().unwrap();
        // 1. Cross-household parcel parity with TBXN (commit 8152701 + a6cbd02)
        let src = dir.path().join("le-vu.xlsx");
        let mut wb = Workbook::new();
        let ws = wb.add_worksheet();
        let _ = ws.set_name("Nguồn");
        for (c, h) in ["STT", "Tên hộ", "CCCD", "Ngày sinh", "Tờ", "Thửa", "Diện tích", "Xứ đồng"].iter().enumerate() {
            ws.write_string(0, c as u16, *h).unwrap();
        }
        ws.write_number(1, 0, 1).unwrap();
        ws.write_string(1, 1, "Nguyễn Văn A").unwrap();
        ws.write_string(1, 2, "030063000001").unwrap();
        ws.write_number(1, 4, 53).unwrap();
        ws.write_number(1, 5, 100).unwrap();
        ws.write_number(1, 6, 400).unwrap();
        ws.write_string(1, 7, "Đồng Chằm").unwrap();

        ws.write_number(2, 4, 53).unwrap();
        ws.write_number(2, 5, 228).unwrap();
        ws.write_number(2, 6, 495).unwrap();
        ws.write_string(2, 7, "Mả Dà").unwrap();

        ws.write_number(3, 0, 2).unwrap();
        ws.write_string(3, 1, "Trần Văn B").unwrap();
        ws.write_string(3, 2, "030063000002").unwrap();
        ws.write_number(3, 4, 57).unwrap();
        ws.write_number(3, 5, 235).unwrap();
        ws.write_number(3, 6, 759).unwrap();
        ws.write_string(3, 7, "Ngo Lô 4").unwrap();

        ws.write_number(4, 0, 3).unwrap();
        ws.write_string(4, 1, "Lê Thị C").unwrap();
        ws.write_string(4, 2, "030163000003").unwrap();
        ws.write_number(4, 4, 53).unwrap();
        ws.write_number(4, 5, 228).unwrap();
        ws.write_number(4, 6, 495).unwrap();
        ws.write_string(4, 7, "Đồng Dộc").unwrap();

        ws.write_number(5, 0, 4).unwrap();
        ws.write_string(5, 1, "Trần Văn B").unwrap();
        ws.write_string(5, 2, "030063000002").unwrap();
        ws.write_number(5, 4, 57).unwrap();
        ws.write_number(5, 5, 235).unwrap();
        ws.write_number(5, 6, 759).unwrap();
        ws.write_string(5, 7, "Ngo Lô 4").unwrap();

        // Same thửa 100 on different tờ 56 -> NOT duplicate
        ws.write_number(6, 0, 5).unwrap();
        ws.write_string(6, 1, "Phạm Văn D").unwrap();
        ws.write_string(6, 2, "030063000004").unwrap();
        ws.write_number(6, 4, 56).unwrap();
        ws.write_number(6, 5, 100).unwrap();
        ws.write_number(6, 6, 300).unwrap();
        ws.write_string(6, 7, "Gốc Đề").unwrap();
        wb.save(&src).unwrap();

        let mut profile = ExcelMappingProfile::default();
        profile.commune_code = "10750".to_string();
        profile.address = "Lê Vũ".to_string();
        profile.source_mapping.insert("household_stt".into(), "A".into());
        profile.source_mapping.insert("person_name".into(), "B".into());
        profile.source_mapping.insert("cccd".into(), "C".into());
        profile.source_mapping.insert("birth_date".into(), "D".into());
        profile.source_mapping.insert("sheet_number".into(), "E".into());
        profile.source_mapping.insert("parcel_number".into(), "F".into());
        profile.source_mapping.insert("area".into(), "G".into());
        profile.source_mapping.insert("land_location".into(), "H".into());

        let res = process_vbdlis_excel(&src.display().to_string(), "Nguồn", 1, &profile, None).unwrap();
        assert!(res.can_export);
        assert_eq!(res.stats["cross_household_conflicts"], 1);
        assert_eq!(res.stats["parcels"], 3);
        let codes: HashSet<&str> = res.issues.iter().map(|i| i.code.as_str()).collect();
        assert!(codes.contains("PARCEL_CONFLICT_ACROSS_HOUSEHOLDS"));
        assert!(codes.contains("DUPLICATE_PARCEL_ACROSS_HOUSEHOLDS"));

        // 2. Five members x ten parcels -> exactly 50 output rows (test_end_to_end_lineage.py)
        let prod_src = dir.path().join("members.xlsx");
        let mut wb2 = Workbook::new();
        let ws2 = wb2.add_worksheet();
        let _ = ws2.set_name("Nguồn");
        for (c, h) in ["STT", "Tên hộ", "CCCD", "Số tờ", "Số thửa", "Diện tích"].iter().enumerate() {
            ws2.write_string(0, c as u16, *h).unwrap();
        }
        let mut r = 1u32;
        for parcel in 100..110 {
            for (idx, letter) in ['A', 'B', 'C', 'D', 'E'].iter().enumerate() {
                if parcel == 100 && idx == 0 {
                    ws2.write_number(r, 0, 1).unwrap();
                }
                ws2.write_string(r, 1, format!("NGƯỜI KIỂM THỬ {}", letter)).unwrap();
                ws2.write_string(r, 2, format!("03108{:07}", idx + 1)).unwrap();
                ws2.write_number(r, 3, 10).unwrap();
                ws2.write_number(r, 4, parcel as f64).unwrap();
                ws2.write_number(r, 5, 100).unwrap();
                r += 1;
            }
        }
        wb2.save(&prod_src).unwrap();

        let mut p2 = ExcelMappingProfile::default();
        p2.commune_code = "10930".into();
        p2.address = "Xã kiểm thử".into();
        p2.source_mapping.insert("household_stt".into(), "A".into());
        p2.source_mapping.insert("person_name".into(), "B".into());
        p2.source_mapping.insert("cccd".into(), "C".into());
        p2.source_mapping.insert("sheet_number".into(), "D".into());
        p2.source_mapping.insert("parcel_number".into(), "E".into());
        p2.source_mapping.insert("area".into(), "F".into());

        let res2 = process_vbdlis_excel(&prod_src.display().to_string(), "Nguồn", 1, &p2, None).unwrap();
        assert_eq!(res2.stats["people"], 5);
        assert_eq!(res2.stats["parcels"], 10);
        assert_eq!(res2.stats["output_rows"], 50);

        // 3. Strict mode (skip_invalid_data=false) blocks export on cross-household conflict
        let mut strict = profile.clone();
        strict.skip_invalid_data = false;
        let strict_res = process_vbdlis_excel(&src.display().to_string(), "Nguồn", 1, &strict, None).unwrap();
        assert!(!strict_res.can_export);
        assert!(strict_res
            .issues
            .iter()
            .any(|i| i.code == "PARCEL_CONFLICT_ACROSS_HOUSEHOLDS" && i.severity == "ERROR"));

        // 4. keep_reference_sheets=true preserves extra template sheets vs false strips them
        let mut keep_profile = p2.clone();
        keep_profile.keep_reference_sheets = true;
        let exp_keep = export_vbdlis_excel(&res2, &keep_profile, &dir.path().display().to_string(), "keep_refs.xlsx", None).unwrap();
        let wb_keep = open_workbook_auto(&exp_keep.output_path).unwrap();
        assert!(wb_keep.sheet_names().len() > 1, "Expected reference sheets preserved");
        // Verify Mục 2 (C) & Mục 49 (AX) golden values in exported output
        let row0 = &res2.rows[0];
        assert_eq!(row0.get("B").map(|s| s.as_str()), Some("10930"));
        assert_eq!(row0.get("C").map(|s| s.as_str()), Some("CHUACOGIAY_10930_10_100"));
        assert_eq!(
            row0.get("AX").map(|s| s.as_str()),
            Some("CHUACOGIAY_10930_10_100-TBXN.pdf, CHUACOGIAY_10930_10_100-DDK.pdf")
        );
    }
}
