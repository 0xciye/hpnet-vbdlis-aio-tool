use crate::security::{atomic_write, ensure_within_base, safe_existing_path, safe_output_path, sanitize_excel_cell};
use crate::tools::docx_engine::WordTemplate;
use crate::tools::land_id::{
    col_letter_to_index, fold_vietnamese, is_summary_label, normalize_land_identifier, normalize_whitespace,
    read_excel_rows, read_xlsx_merged_ranges, sanitize_windows_filename,
};
use rust_xlsxwriter::{Format, Workbook};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use uuid::Uuid;

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
#[serde(default)]
pub struct NoticeColumnMapping {
    pub owner: String,
    pub sheet: String,
    pub parcel: String,
    pub area: String,
    pub location: String,
    pub identity: String,
    pub household_index: String,
    pub birth_date: String,
    pub parcel_fallback_1: String,
    pub parcel_fallback_2: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
#[serde(default)]
pub struct NumberDateRule {
    pub numbers: String,
    pub date: String, // YYYY-MM-DD or dd/MM/yyyy
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
#[serde(default)]
pub struct NoticeBatchConfig {
    pub commune_code: String,
    pub owner_address: String,
    pub village: String,
    pub administrative_address: String,
    pub location_fallback: String,
    pub day: u32,
    pub month: u32,
    pub year: i32,
    pub include_notice_number: bool,
    pub start_number: u32,
    pub number_mode: String, // "start" | "list"
    pub number_list: String,
    pub continue_after_list: bool,
    pub continue_number: Option<u32>,
    pub number_date_rules: Vec<NumberDateRule>,
    pub prefix: String,
    pub suffix: String,
    pub template_id: String, // "MAO_DIEN" | "CAM_GIANG"
    pub template_path: String,
    pub optional_empty: String, // "blank" | "dots"
    pub empty_location: String, // "village" | "blank"
    pub template_fields: HashMap<String, String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
#[serde(default)]
pub struct NoticeInspectParams {
    pub excel_path: String,
    pub sheet_name: String,
    pub header_row: usize,
    pub header_row_2: Option<usize>,
    pub start_row: usize,
    pub end_row: Option<usize>,
    pub mapping: NoticeColumnMapping,
    pub require_identity: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct NoticePerson {
    pub name: String,
    pub birth_date: String,
    pub cccd: String,
    pub is_head: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct NoticeRecord {
    pub index: usize,
    pub row: usize,
    pub household_id: String,
    pub owner: String,
    pub identity: String,
    pub sheet: String,
    pub parcel: String,
    pub area: String,
    pub location: String,
    pub people: Vec<NoticePerson>,
    pub valid: bool,
    pub error: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct NoticeInspection {
    pub source_path: String,
    pub source_hash: String,
    pub records: Vec<NoticeRecord>,
    pub valid_count: usize,
    pub invalid_count: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct NoticePreviewResult {
    pub preview_path: String,
    pub preview_token: String,
    pub signature: String,
    pub preview_digest: String,
    pub assigned_number: Option<u32>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct NoticeGenerateResult {
    pub success: usize,
    pub failed: usize,
    pub output_dir: String,
    pub txt_log: String,
    pub xlsx_log: String,
    pub entries: Vec<(u32, String, String)>, // (number, owner, filename)
    pub errors: Vec<String>,
}

fn config_dir(resource_dir: Option<&Path>) -> PathBuf {
    if let Some(r) = resource_dir {
        let p = r.join("config");
        if p.is_dir() {
            return p;
        }
    }
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("resources").join("config")
}

pub fn templates_dir(resource_dir: Option<&Path>) -> PathBuf {
    if let Some(r) = resource_dir {
        let p = r.join("templates");
        if p.is_dir() {
            return p;
        }
    }
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("resources").join("templates")
}

pub fn load_legal_defaults(resource_dir: Option<&Path>) -> HashMap<String, String> {
    let p = config_dir(resource_dir).join("legal_defaults.json");
    fs::read_to_string(p)
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_default()
}

pub fn parse_notice_numbers(text: &str) -> Result<Vec<u32>, String> {
    if text.trim().is_empty() {
        return Err("Danh sách số thông báo đang trống.".to_string());
    }
    let mut numbers = Vec::new();
    let mut seen = std::collections::HashSet::new();
    for segment in text.split([',', ';']) {
        let seg = segment.trim();
        if seg.is_empty() {
            continue;
        }
        let parts: Vec<&str> = seg.split('-').map(|s| s.trim()).collect();
        let (start, end) = match parts.as_slice() {
            [a] => {
                let n = a
                    .parse::<u32>()
                    .map_err(|_| format!("Danh sách số không hợp lệ tại «{}». Ví dụ đúng: 1,3,5-13.", seg))?;
                (n, n)
            }
            [a, b] => {
                let s = a
                    .parse::<u32>()
                    .map_err(|_| format!("Danh sách số không hợp lệ tại «{}». Ví dụ đúng: 1,3,5-13.", seg))?;
                let e = b
                    .parse::<u32>()
                    .map_err(|_| format!("Danh sách số không hợp lệ tại «{}». Ví dụ đúng: 1,3,5-13.", seg))?;
                (s, e)
            }
            _ => return Err(format!("Danh sách số không hợp lệ tại «{}». Ví dụ đúng: 1,3,5-13.", seg)),
        };
        if start == 0 || end < start || (end - start) > 100_000 {
            return Err("Số thông báo phải dương và khoảng số phải tăng dần hợp lệ.".to_string());
        }
        for n in start..=end {
            if !seen.insert(n) {
                return Err(format!("Số {} bị lặp trong danh sách số.", n));
            }
            numbers.push(n);
        }
    }
    if numbers.is_empty() {
        return Err("Danh sách số thông báo đang trống.".to_string());
    }
    Ok(numbers)
}

fn parse_rule_date(raw: &str) -> Result<(u32, u32, i32), String> {
    let t = raw.trim();
    if let Ok(d) = chrono::NaiveDate::parse_from_str(t, "%Y-%m-%d") {
        use chrono::Datelike;
        return Ok((d.day(), d.month(), d.year()));
    }
    if let Ok(d) = chrono::NaiveDate::parse_from_str(t, "%d/%m/%Y") {
        use chrono::Datelike;
        return Ok((d.day(), d.month(), d.year()));
    }
    Err(format!("Ngày không hợp lệ: '{}'. Dùng YYYY-MM-DD hoặc dd/MM/yyyy.", t))
}

fn build_number_plan(cfg: &NoticeBatchConfig, count: usize) -> Result<Vec<(Option<u32>, (u32, u32, i32))>, String> {
    let default_date = (cfg.day.max(1), cfg.month.max(1), cfg.year);
    if !cfg.include_notice_number {
        return Ok(vec![(None, default_date); count]);
    }
    if cfg.number_mode == "list" {
        let mut date_map: HashMap<u32, (u32, u32, i32)> = HashMap::new();
        let mut from_rules = Vec::new();
        for (idx, r) in cfg.number_date_rules.iter().enumerate() {
            if r.numbers.trim().is_empty() && r.date.trim().is_empty() {
                continue;
            }
            let nums = parse_notice_numbers(&r.numbers)
                .map_err(|e| format!("Nhóm ngày {}: {}", idx + 1, e))?;
            let dt = parse_rule_date(&r.date)
                .map_err(|e| format!("Nhóm ngày {}: {}", idx + 1, e))?;
            for n in nums {
                if date_map.insert(n, dt).is_some() {
                    return Err(format!("Số {} đang thuộc nhiều nhóm ngày.", n));
                }
                from_rules.push(n);
            }
        }
        let explicit = if !cfg.number_list.trim().is_empty() {
            parse_notice_numbers(&cfg.number_list)?
        } else if !from_rules.is_empty() {
            from_rules
        } else {
            return Err("Hãy nhập Danh sách số hoặc ít nhất một nhóm số và ngày.".to_string());
        };
        let tail_start = if cfg.continue_after_list {
            let max_explicit = *explicit.iter().max().unwrap_or(&0);
            let cont = match cfg.continue_number {
                Some(number) => number,
                None => max_explicit.checked_add(1).ok_or("Số thông báo tiếp nối vượt giới hạn.")?,
            };
            if cont <= max_explicit {
                return Err("Số tiếp nối phải lớn hơn mọi số trong danh sách để không cấp trùng.".to_string());
            }
            Some(cont)
        } else {
            None
        };
        let mut out = Vec::with_capacity(count);
        for i in 0..count {
            let num = if i < explicit.len() {
                explicit[i]
            } else if let Some(t) = tail_start {
                t.checked_add(u32::try_from(i - explicit.len()).map_err(|_| "Số lượng thông báo vượt giới hạn.")?)
                    .ok_or("Số thông báo tiếp nối vượt giới hạn.")?
            } else {
                return Err(format!(
                    "Danh sách chỉ có {} số nhưng cần cấp cho {} thửa. Hãy bật «Tiếp nối sau danh sách» hoặc bổ sung số.",
                    explicit.len(),
                    count
                ));
            };
            let dt = date_map.get(&num).copied().unwrap_or(default_date);
            out.push((Some(num), dt));
        }
        return Ok(out);
    }
    if cfg.start_number == 0 { return Err("Số thông báo bắt đầu phải lớn hơn 0.".into()); }
    let mut plan = Vec::with_capacity(count);
    for index in 0..count {
        let number = cfg.start_number.checked_add(u32::try_from(index).map_err(|_| "Số lượng thông báo vượt giới hạn.")?)
            .ok_or("Số thông báo vượt giới hạn.")?;
        plan.push((Some(number), default_date));
    }
    Ok(plan)
}

pub fn inspect_notice_workbook(
    excel_path: &str,
    sheet_name: &str,
    header_row: usize,
    start_row: usize,
    mapping: NoticeColumnMapping,
    require_identity: bool,
) -> Result<NoticeInspection, String> {
    inspect_notice_workbook_ex(&NoticeInspectParams {
        excel_path: excel_path.to_string(),
        sheet_name: sheet_name.to_string(),
        header_row,
        header_row_2: None,
        start_row,
        end_row: None,
        mapping,
        require_identity,
    })
}

pub fn inspect_notice_workbook_ex(params: &NoticeInspectParams) -> Result<NoticeInspection, String> {
    let mut used = std::collections::HashSet::new();
    for col in [&params.mapping.owner, &params.mapping.sheet, &params.mapping.parcel, &params.mapping.area, &params.mapping.household_index] {
        col_letter_to_index(col)?;
    }
    for col in [&params.mapping.owner, &params.mapping.sheet, &params.mapping.parcel,
        &params.mapping.area, &params.mapping.location, &params.mapping.identity,
        &params.mapping.household_index, &params.mapping.birth_date,
        &params.mapping.parcel_fallback_1, &params.mapping.parcel_fallback_2] {
        if col.trim().is_empty() { continue; }
        let index = col_letter_to_index(col)?;
        if !used.insert(index) {
            return Err(format!("Cột {} đang được chọn cho nhiều trường. Hãy đối chiếu lại cột.", col));
        }
    }
    if params.end_row.is_some_and(|end| end > 0 && end < params.start_row) {
        return Err("Dòng kết thúc phải lớn hơn hoặc bằng dòng bắt đầu.".into());
    }
    let path = safe_existing_path(&params.excel_path).map_err(|e| e.to_string())?;
    let source_hash = WordTemplate::file_digest(&path)?;
    let eff_header = params.header_row_2.unwrap_or(params.header_row).max(1);
    let eff_start = params.start_row.max(eff_header + 1);
    let rows = read_excel_rows(&path, &params.sheet_name, eff_start)?;
    if let Some((_, first_row)) = rows.first() {
        if used.iter().any(|&col| col > first_row.len()) {
            return Err("Cột đã chọn không có trong trang tính. Hãy đối chiếu lại cột.".into());
        }
    }

    let mapping = &params.mapping;
    let owner_col = mapping.owner.to_ascii_uppercase();
    let sheet_col = mapping.sheet.to_ascii_uppercase();
    let parcel_col = mapping.parcel.to_ascii_uppercase();
    let area_col = mapping.area.to_ascii_uppercase();
    let loc_col = mapping.location.to_ascii_uppercase();
    let id_col = mapping.identity.to_ascii_uppercase();
    let hh_col = mapping.household_index.to_ascii_uppercase();
    let birth_col = mapping.birth_date.to_ascii_uppercase();
    let fb1_col = mapping.parcel_fallback_1.to_ascii_uppercase();
    let fb2_col = mapping.parcel_fallback_2.to_ascii_uppercase();

    let mut records = Vec::new();
    let mut cur_hh = String::new();
    let mut cur_owner = String::new();
    let mut cur_identity = String::new();
    let mut cur_people: Vec<NoticePerson> = Vec::new();
    let mut hh_counter = 0usize;

    // Vertically merged STT cells define explicit household boundaries (commit 3018e0a).
    let stt_merge_end: HashMap<usize, usize> = if !hh_col.is_empty() {
        if let Ok(stt_col_idx) = col_letter_to_index(&hh_col) {
            read_xlsx_merged_ranges(&path, &params.sheet_name)
                .unwrap_or_default()
                .into_iter()
                .filter(|m| m.min_col == stt_col_idx && m.max_col == stt_col_idx && m.max_row > m.min_row)
                .map(|m| (m.min_row, m.max_row))
                .collect()
        } else {
            HashMap::new()
        }
    } else {
        HashMap::new()
    };
    let mut hh_merge_start: Option<usize> = None;
    let mut hh_merge_end: Option<usize> = None;
    let mut hh_problem = String::new();

    for (row_num, map) in rows {
        if let Some(end_r) = params.end_row {
            if end_r > 0 && row_num > end_r {
                break;
            }
        }
        let name_val = normalize_whitespace(map.get(&owner_col).map(|s| s.as_str()).unwrap_or(""));
        if is_summary_label(&name_val) {
            continue;
        }
        let hh_val = normalize_whitespace(map.get(&hh_col).map(|s| s.as_str()).unwrap_or(""));
        let id_val = normalize_whitespace(map.get(&id_col).map(|s| s.as_str()).unwrap_or(""));
        let birth_val = normalize_whitespace(map.get(&birth_col).map(|s| s.as_str()).unwrap_or(""));

        if !hh_val.is_empty() {
            hh_merge_start = Some(row_num);
            hh_merge_end = stt_merge_end.get(&row_num).copied();
            hh_problem.clear();
            {
                cur_hh = hh_val.clone();
                cur_owner = name_val.clone();
                cur_identity = id_val.clone();
                cur_people.clear();
                if !name_val.is_empty() {
                    cur_people.push(NoticePerson {
                        name: name_val.clone(),
                        birth_date: birth_val.clone(),
                        cccd: id_val.clone(),
                        is_head: true,
                    });
                }
            }
        } else if let Some(end_r) = hh_merge_end {
            if row_num > end_r {
                hh_problem = format!(
                    "Dòng {} nằm ngoài ô STT gộp {}{}:{}{} của hộ STT {} và không có STT riêng.",
                    row_num,
                    hh_col,
                    hh_merge_start.unwrap_or(row_num),
                    hh_col,
                    end_r,
                    cur_hh
                );
                cur_hh.clear();
                cur_owner.clear();
                cur_identity.clear();
                cur_people.clear();
                hh_merge_start = None;
                hh_merge_end = None;
            }
        }

        if hh_val.is_empty() && !name_val.is_empty() && hh_problem.is_empty() {
            if cur_hh.is_empty() {
                hh_counter += 1;
                cur_hh = hh_counter.to_string();
                cur_owner = name_val.clone();
                cur_identity = id_val.clone();
                cur_people = vec![NoticePerson {
                    name: name_val.clone(),
                    birth_date: birth_val.clone(),
                    cccd: id_val.clone(),
                    is_head: true,
                }];
            } else if cur_people.is_empty() {
                cur_owner = name_val.clone();
                cur_identity = id_val.clone();
                cur_people.push(NoticePerson {
                    name: name_val.clone(),
                    birth_date: birth_val.clone(),
                    cccd: id_val.clone(),
                    is_head: true,
                });
            } else {
                cur_people.push(NoticePerson {
                    name: name_val.clone(),
                    birth_date: birth_val.clone(),
                    cccd: id_val.clone(),
                    is_head: false,
                });
            }
        }

        let sheet_raw = map.get(&sheet_col).map(|s| s.as_str()).unwrap_or("");
        let mut parcel_raw = map.get(&parcel_col).map(|s| s.as_str()).unwrap_or("");
        if parcel_raw.trim().is_empty() && !fb1_col.is_empty() {
            parcel_raw = map.get(&fb1_col).map(|s| s.as_str()).unwrap_or("");
        }
        if parcel_raw.trim().is_empty() && !fb2_col.is_empty() {
            parcel_raw = map.get(&fb2_col).map(|s| s.as_str()).unwrap_or("");
        }
        let sheet_norm = normalize_land_identifier(sheet_raw);
        let parcel_norm = normalize_land_identifier(parcel_raw);
        let area_val = normalize_whitespace(map.get(&area_col).map(|s| s.as_str()).unwrap_or(""));
        let loc_val = normalize_whitespace(map.get(&loc_col).map(|s| s.as_str()).unwrap_or(""));

        if sheet_raw.trim().is_empty() && parcel_raw.trim().is_empty() {
            continue;
        }

        let mut errs: Vec<String> = Vec::new();
        for col in [&owner_col, &sheet_col, &parcel_col, &area_col, &loc_col, &id_col, &hh_col, &birth_col] {
            if map.get(col).is_some_and(|v| v.trim().starts_with('#')) {
                errs.push(format!("Ô {}{} báo lỗi hoặc công thức chưa có kết quả. Mở Excel, tính lại và lưu file.", col, row_num));
            }
        }
        if !hh_problem.is_empty() {
            errs.push(hh_problem.clone());
        }
        if !cur_hh.is_empty() && normalize_land_identifier(&cur_hh).is_empty() {
            errs.push(format!("STT hộ không hợp lệ tại {}{}: phải là số nguyên dương.", hh_col, row_num));
        }
        if cur_owner.is_empty() {
            errs.push("Thiếu họ tên chủ sử dụng.".to_string());
        }
        if sheet_norm.is_empty() {
            errs.push("Số tờ không hợp lệ.".to_string());
        }
        if parcel_norm.is_empty() {
            errs.push("Số thửa không hợp lệ.".to_string());
        }
        if area_val.is_empty() {
            errs.push("Thiếu diện tích.".to_string());
        } else if !area_val.replace(',', ".").parse::<f64>().is_ok_and(|area| area.is_finite() && area > 0.0) {
            errs.push("Diện tích phải là số dương, không chứa đơn vị hoặc lỗi công thức.".into());
        }
        if params.require_identity && cur_identity.is_empty() {
            errs.push("Thiếu giấy tờ nhân thân.".to_string());
        }

        let idx = records.len();
        records.push(NoticeRecord {
            index: idx,
            row: row_num,
            household_id: cur_hh.clone(),
            owner: cur_owner.clone(),
            identity: cur_identity.clone(),
            sheet: if sheet_norm.is_empty() { sheet_raw.trim().to_string() } else { sheet_norm },
            parcel: if parcel_norm.is_empty() { parcel_raw.trim().to_string() } else { parcel_norm },
            area: area_val,
            location: loc_val,
            people: cur_people.clone(),
            valid: errs.is_empty(),
            error: errs.join(" "),
        });
    }

    // Cross-household / repeated-member parcel reconciliation (commit 8152701):
    // - Same household OR same owner (name + identity) with identical (area, location) -> keep first row only.
    // - Different owners or conflicting parcel data for the same (sheet, parcel) -> block all rows in that group.
    let mut by_parcel: HashMap<(String, String), Vec<usize>> = HashMap::new();
    for (idx, rec) in records.iter().enumerate() {
        if !normalize_land_identifier(&rec.sheet).is_empty() && !normalize_land_identifier(&rec.parcel).is_empty() {
            by_parcel
                .entry((rec.sheet.clone(), rec.parcel.clone()))
                .or_default()
                .push(idx);
        }
    }
    let mut drop_indices: std::collections::HashSet<usize> = std::collections::HashSet::new();
    let mut conflict_groups: Vec<((String, String), Vec<usize>)> = Vec::new();
    for (key, group) in by_parcel {
        if group.len() < 2 {
            continue;
        }
        let first = &records[group[0]];
        let same_parcel_data = group
            .iter()
            .all(|&i| records[i].area == first.area && records[i].location == first.location);
        let same_household = !first.household_id.is_empty()
            && group.iter().all(|&i| records[i].household_id == first.household_id);
        let first_owner_key = (fold_vietnamese(&first.owner), first.identity.replace(' ', ""));
        let same_owner = !first.owner.is_empty()
            && group
                .iter()
                .all(|&i| (fold_vietnamese(&records[i].owner), records[i].identity.replace(' ', "")) == first_owner_key);
        if same_parcel_data && (same_household || same_owner) {
            for &i in &group[1..] {
                drop_indices.insert(i);
            }
        } else {
            conflict_groups.push((key, group));
        }
    }
    for ((sheet, parcel), group) in conflict_groups {
        let row_list = group
            .iter()
            .map(|&i| records[i].row.to_string())
            .collect::<Vec<_>>()
            .join(", ");
        let msg = format!(
            "Trùng tờ/thửa {}/{} giữa các hộ khác nhau (dòng {}).",
            sheet, parcel, row_list
        );
        for &i in &group {
            records[i].valid = false;
            if !records[i].error.is_empty() {
                records[i].error.push(' ');
            }
            records[i].error.push_str(&msg);
        }
    }
    if !drop_indices.is_empty() {
        let mut filtered = Vec::with_capacity(records.len() - drop_indices.len());
        for (idx, mut rec) in records.into_iter().enumerate() {
            if !drop_indices.contains(&idx) {
                rec.index = filtered.len();
                filtered.push(rec);
            }
        }
        records = filtered;
    }

    let valid_count = records.iter().filter(|r| r.valid).count();
    let invalid_count = records.len() - valid_count;
    Ok(NoticeInspection {
        source_path: path.display().to_string(),
        source_hash,
        records,
        valid_count,
        invalid_count,
    })
}

fn build_notice_values(
    rec: &NoticeRecord,
    cfg: &NoticeBatchConfig,
    number: Option<u32>,
    notice_date: (u32, u32, i32),
    legal: &HashMap<String, String>,
    tokens: &std::collections::BTreeSet<String>,
) -> (HashMap<String, String>, Option<Vec<HashMap<String, String>>>) {
    let mut vals = legal.clone();
    for (k, v) in &cfg.template_fields {
        vals.insert(k.clone(), v.trim().to_string());
    }
    if cfg.optional_empty == "dots" {
        for opt_key in [
            "SU_DUNG_RIENG",
            "THUA_LIEN_KE",
            "TO_LIEN_KE",
            "CHU_SU_HUU_LIEN_KE",
            "NOI_DUNG_QUYEN_LIEN_KE",
        ] {
            if vals.get(opt_key).map(|s| s.trim().is_empty()).unwrap_or(true) {
                vals.insert(opt_key.to_string(), "........".to_string());
            }
        }
    }
    vals.insert("SO_TB".to_string(), number.map(|n| n.to_string()).unwrap_or_default());
    vals.insert("NGAY".to_string(), format!("{:02}", notice_date.0));
    vals.insert("THANG".to_string(), format!("{:02}", notice_date.1));
    vals.insert("NAM".to_string(), notice_date.2.to_string());
    vals.insert("HO_TEN".to_string(), rec.owner.clone());
    vals.insert("GIAY_TO_NHAN_THAN".to_string(), rec.identity.clone());
    vals.insert("DIA_CHI_NGUOI_SU_DUNG_DAT".to_string(), cfg.owner_address.trim().to_string());
    vals.insert("SO_TO".to_string(), rec.sheet.clone());
    vals.insert("SO_THUA".to_string(), rec.parcel.clone());
    vals.insert("DIEN_TICH".to_string(), rec.area.clone());
    vals.insert("SU_DUNG_CHUNG".to_string(), rec.area.clone());
    let xu_dong = if !rec.location.trim().is_empty() {
        rec.location.clone()
    } else if !cfg.location_fallback.trim().is_empty() {
        cfg.location_fallback.trim().to_string()
    } else if cfg.empty_location == "blank" {
        String::new()
    } else {
        cfg.village.trim().to_string()
    };
    vals.insert("XU_DONG".to_string(), xu_dong);
    vals.insert("TEN_THON".to_string(), cfg.village.trim().to_string());
    vals.insert("DIA_CHI_HANH_CHINH".to_string(), cfg.administrative_address.trim().to_string());
    if tokens.contains("NGAY_SINH") {
        let birth = rec.people.iter().find(|p| p.is_head).map(|p| p.birth_date.clone()).unwrap_or_default();
        vals.insert("NGAY_SINH".to_string(), birth);
    }

    if cfg.template_id == "CAM_GIANG" {
        vals.entry("TEN_XA".to_string()).or_insert_with(|| "CẨM GIANG".to_string());
        vals.entry("DIA_DIEM".to_string()).or_insert_with(|| "Cẩm Giang".to_string());
        vals.entry("CHI_NHANH_VP_DKDD".to_string()).or_insert_with(|| "Cẩm Giàng".to_string());
        vals.entry("DON_VI_LUU".to_string()).or_insert_with(|| "KT. (1)".to_string());
        vals.entry("NGUOI_KY".to_string()).or_insert_with(|| "Lê Văn Định".to_string());
        let mems: Vec<HashMap<String, String>> = rec
            .people
            .iter()
            .filter(|p| !p.is_head)
            .map(|p| {
                let mut m = HashMap::new();
                m.insert("name".to_string(), p.name.clone());
                m.insert("birth_date".to_string(), p.birth_date.clone());
                m.insert("identity".to_string(), p.cccd.clone());
                m.insert("address".to_string(), cfg.owner_address.trim().to_string());
                m
            })
            .collect();
        return (vals, Some(mems));
    } else {
        vals.entry("TEN_XA".to_string()).or_insert_with(|| "MAO ĐIỀN".to_string());
        vals.entry("DIA_DIEM".to_string()).or_insert_with(|| "Mao Điền".to_string());
    }

    (vals, None)
}

pub fn verify_notice_preview(path: &str, digest: &str) -> Result<(), String> {
    let path = safe_existing_path(path).map_err(|e| e.to_string())?;
    if digest.is_empty() || WordTemplate::file_digest(&path)? != digest {
        return Err("File xem trước đã thay đổi. Hãy tạo và xem lại bản mới.".into());
    }
    Ok(())
}

fn compute_notice_signature(inspection: &NoticeInspection, cfg: &NoticeBatchConfig, output_dir: &str, tpl_digest: &str, legal: &HashMap<String, String>) -> String {
    let payload = serde_json::json!({
        "inspection": inspection,
        "config": cfg,
        "legal": legal,
        "output_dir": output_dir,
        "tpl_digest": tpl_digest,
    });
    hex::encode(Sha256::digest(payload.to_string().as_bytes()))
}

fn notice_template_config(cfg: &NoticeBatchConfig, resource_dir: Option<&Path>) -> Result<serde_json::Value, String> {
    let data = fs::read_to_string(config_dir(resource_dir).join("template_configs.json")).map_err(|e| e.to_string())?;
    let config: serde_json::Value = serde_json::from_str(&data).map_err(|e| e.to_string())?;
    config["templates"].as_array().and_then(|items| items.iter().find(|item| item["id"].as_str() == Some(cfg.template_id.as_str())))
        .cloned().ok_or_else(|| "Mẫu thông báo không có cấu hình hợp lệ.".into())
}

fn load_notice_template(cfg: &NoticeBatchConfig, resource_dir: Option<&Path>) -> Result<(WordTemplate, HashMap<String, String>), String> {
    let config = notice_template_config(cfg, resource_dir)?;
    let required: Vec<&str> = config["required_fields"].as_array().ok_or("Thiếu cấu hình trường bắt buộc của mẫu.")?
        .iter().filter_map(|value| value.as_str()).collect();
    let template = WordTemplate::load(&resolve_template_path(cfg, resource_dir)?, &required)?;
    let mut legal = load_legal_defaults(resource_dir);
    if let Some(values) = config["static_values"].as_object() {
        for (key, value) in values {
            if let Some(text) = value.as_str() { legal.insert(key.clone(), text.to_string()); }
        }
    }
    Ok((template, legal))
}

fn validate_notice_config(cfg: &NoticeBatchConfig) -> Result<(), String> {
    let code = cfg.commune_code.trim();
    if code.len() != 5 || !code.bytes().all(|c| c.is_ascii_digit()) {
        return Err("Mã đơn vị hành chính phải có đúng 5 chữ số (ví dụ 10930).".into());
    }
    if chrono::NaiveDate::from_ymd_opt(cfg.year, cfg.month, cfg.day).is_none() {
        return Err("Ngày, tháng, năm thông báo không hợp lệ.".into());
    }
    for (label, value) in [("Địa chỉ người sử dụng đất", &cfg.owner_address), ("Tên thôn", &cfg.village)] {
        if !has_content(value) { return Err(format!("Cần nhập: {}.", label)); }
    }
    for (label, value) in [("Tiền tố", &cfg.prefix), ("Hậu tố", &cfg.suffix)] {
        if value.trim().is_empty() || !value.trim().chars().all(|c| c.is_alphanumeric() || c == '_' || c == '-') {
            return Err(format!("{} tên file chỉ được gồm chữ, số, dấu gạch ngang hoặc gạch dưới.", label));
        }
    }
    Ok(())
}

fn has_content(value: &str) -> bool {
    let value = value.trim();
    !value.contains("{{") && !value.starts_with('#') && value.chars().any(char::is_alphanumeric)
}

fn validate_notice_values(values: &HashMap<String, String>, tokens: &std::collections::BTreeSet<String>) -> Result<(), String> {
    for (key, label) in [
        ("HO_TEN", "Họ tên"), ("GIAY_TO_NHAN_THAN", "Giấy tờ nhân thân"),
        ("NGAY_SINH", "Ngày sinh chủ hộ"), ("TEN_XA", "Tên xã"), ("DIA_DIEM", "Địa danh ký"),
        ("SO_TO", "Số tờ"), ("SO_THUA", "Số thửa"), ("DIEN_TICH", "Diện tích"),
        ("DIA_CHI_NGUOI_SU_DUNG_DAT", "Địa chỉ người sử dụng đất"), ("TEN_THON", "Tên thôn"),
        ("NGUON_GOC_SU_DUNG_DAT", "Nguồn gốc sử dụng đất"), ("TAI_SAN_DANG_KY", "Tài sản đăng ký"),
        ("GIAY_TO_DA_NOP", "Giấy tờ đã nộp"), ("NGUOI_KY", "Người ký"),
        ("CHI_NHANH_VP_DKDD", "Chi nhánh Văn phòng đăng ký đất đai"),
        ("CO_QUAN_THUE", "Cơ quan thuế"), ("DON_VI_LUU", "Đơn vị lưu"),
    ] {
        if tokens.contains(key) && !values.get(key).is_some_and(|v| has_content(v)) {
            return Err(format!("Cần nhập: {}.", label));
        }
    }
    Ok(())
}

fn resolve_template_path(cfg: &NoticeBatchConfig, resource_dir: Option<&Path>) -> Result<PathBuf, String> {
    if !cfg.template_path.trim().is_empty() {
        return safe_existing_path(&cfg.template_path).map_err(|e| e.to_string());
    }
    let dir = templates_dir(resource_dir);
    let fname = if cfg.template_id == "CAM_GIANG" {
        "CAM_GIANG_THONG_BAO_XAC_NHAN_KET_QUA_DANG_KY_DAT_DAI_NGAY_SINH.docx"
    } else {
        "MAU_22_THONG_BAO_XAC_NHAN_KET_QUA_DANG_KY_DAT_DAI.docx"
    };
    let p = dir.join(fname);
    if !p.is_file() {
        return Err(format!("Không tìm thấy mẫu Word: {}", p.display()));
    }
    Ok(p)
}

pub fn preview_notice(
    inspection: &NoticeInspection,
    cfg: &NoticeBatchConfig,
    output_dir: &str,
    record_index: usize,
    preview_dir: &Path,
    resource_dir: Option<&Path>,
) -> Result<NoticePreviewResult, String> {
    validate_notice_config(cfg)?;
    if WordTemplate::file_digest(Path::new(&inspection.source_path))? != inspection.source_hash {
        return Err("Excel nguồn đã thay đổi. Hãy kiểm tra lại dữ liệu.".into());
    }
    let valid_recs: Vec<&NoticeRecord> = inspection.records.iter().filter(|r| r.valid).collect();
    let rec = valid_recs
        .get(record_index)
        .ok_or_else(|| "Hãy chọn một thửa hợp lệ để xem trước.".to_string())?;
    let (tpl, legal) = load_notice_template(cfg, resource_dir)?;
    let plan = build_number_plan(cfg, valid_recs.len())?;
    let (number, notice_date) = plan
        .get(record_index)
        .copied()
        .unwrap_or((None, (cfg.day.max(1), cfg.month.max(1), cfg.year)));
    let (vals, mems) = build_notice_values(rec, cfg, number, notice_date, &legal, &tpl.tokens);
    validate_notice_values(&vals, &tpl.tokens)?;
    let bytes = tpl.render(&vals, mems.as_deref(), cfg.template_id == "MAO_DIEN")?;

    fs::create_dir_all(preview_dir).map_err(|e| e.to_string())?;
    let preview_path = preview_dir.join(format!("XEM_TRUOC_{}.docx", &Uuid::new_v4().simple().to_string()[..10]));
    atomic_write(&preview_path, &bytes).map_err(|e| e.to_string())?;
    let preview_digest = hex::encode(Sha256::digest(&bytes));
    let signature = compute_notice_signature(inspection, cfg, output_dir, &tpl.digest, &legal);

    Ok(NoticePreviewResult {
        preview_path: preview_path.display().to_string(),
        preview_token: Uuid::new_v4().simple().to_string(),
        signature,
        preview_digest,
        assigned_number: number,
    })
}

pub fn generate_notices(
    inspection: &NoticeInspection,
    cfg: &NoticeBatchConfig,
    output_dir: &str,
    approval_signature: &str,
    resource_dir: Option<&Path>,
) -> Result<NoticeGenerateResult, String> {
    validate_notice_config(cfg)?;
    let out_dir = safe_output_path(output_dir).map_err(|e| e.to_string())?;
    let (tpl, legal) = load_notice_template(cfg, resource_dir)?;
    let expected_sig = compute_notice_signature(inspection, cfg, output_dir, &tpl.digest, &legal);
    if approval_signature != expected_sig {
        return Err("Chưa xác nhận bản xem trước cho cấu hình hiện tại. Hãy xem trước và xác nhận lại.".to_string());
    }
    let src = Path::new(&inspection.source_path);
    if WordTemplate::file_digest(src)? != inspection.source_hash {
        return Err("Excel nguồn đã thay đổi. Hãy kiểm tra và xem trước lại trước khi tạo hàng loạt.".to_string());
    }

    fs::create_dir_all(&out_dir).map_err(|e| e.to_string())?;
    let valid_recs: Vec<&NoticeRecord> = inspection.records.iter().filter(|r| r.valid).collect();
    let prefix = if cfg.prefix.trim().is_empty() { "CHUACOGIAY" } else { cfg.prefix.trim() };
    let suffix = if cfg.suffix.trim().is_empty() { "TBXN" } else { cfg.suffix.trim() };

    let mut success = 0usize;
    let mut failed = 0usize;
    let mut entries = Vec::new();
    let mut errors = Vec::new();
    let mut txt_lines = Vec::new();

    let plan = build_number_plan(cfg, valid_recs.len())?;
    for (idx, rec) in valid_recs.iter().enumerate() {
        let (num, notice_date) = plan[idx];
        let code_seg = cfg.commune_code.trim();
        let raw_name = if code_seg.is_empty() {
            format!("{}_{}_{}-{}.docx", prefix, rec.sheet, rec.parcel, suffix)
        } else {
            format!("{}_{}_{}_{}-{}.docx", prefix, code_seg, rec.sheet, rec.parcel, suffix)
        };
        let safe_name = sanitize_windows_filename(&raw_name);
        let target = match ensure_within_base(&out_dir, &out_dir.join(&safe_name)) {
            Ok(p) => p,
            Err(e) => {
                failed += 1;
                errors.push(format!("{}: {}", safe_name, e));
                continue;
            }
        };
        let (vals, mems) = build_notice_values(rec, cfg, num, notice_date, &legal, &tpl.tokens);
        if let Err(error) = validate_notice_values(&vals, &tpl.tokens) {
            failed += 1;
            errors.push(format!("Dòng {} ({}): {}", rec.row, safe_name, error));
            continue;
        }
        if target.exists() {
            failed += 1;
            errors.push(format!("{} đã tồn tại. Chọn thư mục khác để tránh ghi đè hồ sơ.", safe_name));
            continue;
        }
        match tpl.render(&vals, mems.as_deref(), cfg.template_id == "MAO_DIEN") {
            Ok(bytes) => {
                let publish = (|| -> Result<(), String> {
                    let mut staging = tempfile::NamedTempFile::new_in(&out_dir).map_err(|e| e.to_string())?;
                    staging.write_all(&bytes).map_err(|e| e.to_string())?;
                    staging.as_file().sync_all().map_err(|e| e.to_string())?;
                    staging.persist_noclobber(&target).map_err(|e| e.to_string())?;
                    Ok(())
                })();
                if let Err(e) = publish {
                    failed += 1;
                    errors.push(format!("{}: {}", safe_name, e));
                    continue;
                }
                let n_val = num.unwrap_or(0);
                success += 1;
                entries.push((n_val, rec.owner.clone(), safe_name.clone()));
                txt_lines.push(format!(
                    "So {} | Ho: {} | To {} Thua {} | {}",
                    n_val, rec.owner, rec.sheet, rec.parcel, safe_name
                ));
            }
            Err(e) => {
                failed += 1;
                errors.push(format!("{}: {}", safe_name, e));
            }
        }
    }

    let log_stem = if out_dir.join("NhatKy_ThongBao.txt").exists() {
        format!("NhatKy_ThongBao_{}", Uuid::new_v4().simple())
    } else { "NhatKy_ThongBao".to_string() };
    let txt_path = out_dir.join(format!("{}.txt", log_stem));
    atomic_write(&txt_path, txt_lines.join("\n").as_bytes()).map_err(|e| e.to_string())?;

    let xlsx_path = out_dir.join(format!("{}.xlsx", log_stem));
    let mut wb = Workbook::new();
    let ws = wb.add_worksheet();
    let _ = ws.set_name("NhatKy");
    let bold = Format::new().set_bold();
    for (c, h) in ["Số TB", "Chủ sử dụng", "Tên file Word"].iter().enumerate() {
        ws.write_string_with_format(0, c as u16, *h, &bold).map_err(|e| e.to_string())?;
    }
    for (i, (n, owner, fname)) in entries.iter().enumerate() {
        let r = (i + 1) as u32;
        ws.write_number(r, 0, *n as f64).map_err(|e| e.to_string())?;
        ws.write_string(r, 1, sanitize_excel_cell(owner)).map_err(|e| e.to_string())?;
        ws.write_string(r, 2, sanitize_excel_cell(fname)).map_err(|e| e.to_string())?;
    }
    let xbuf = wb.save_to_buffer().map_err(|e| e.to_string())?;
    atomic_write(&xlsx_path, &xbuf).map_err(|e| e.to_string())?;

    Ok(NoticeGenerateResult {
        success,
        failed,
        output_dir: out_dir.display().to_string(),
        txt_log: txt_path.display().to_string(),
        xlsx_log: xlsx_path.display().to_string(),
        entries,
        errors,
    })
}

pub fn export_notice_inspection_report(inspection: &NoticeInspection, output_path: &str) -> Result<String, String> {
    let out = safe_output_path(output_path).map_err(|e| e.to_string())?;
    let mut wb = Workbook::new();
    let ws = wb.add_worksheet();
    let _ = ws.set_name("KiemTraThua");
    let bold = Format::new().set_bold();
    let headers = ["Dòng", "Hộ", "Chủ sử dụng", "Giấy tờ NT", "Số tờ", "Số thửa", "Diện tích", "Xứ đồng", "Trạng thái", "Chi tiết lỗi"];
    for (c, h) in headers.iter().enumerate() {
        ws.write_string_with_format(0, c as u16, *h, &bold).map_err(|e| e.to_string())?;
    }
    for (i, r) in inspection.records.iter().enumerate() {
        let row = (i + 1) as u32;
        ws.write_number(row, 0, r.row as f64).map_err(|e| e.to_string())?;
        ws.write_string(row, 1, sanitize_excel_cell(&r.household_id)).map_err(|e| e.to_string())?;
        ws.write_string(row, 2, sanitize_excel_cell(&r.owner)).map_err(|e| e.to_string())?;
        ws.write_string(row, 3, sanitize_excel_cell(&r.identity)).map_err(|e| e.to_string())?;
        ws.write_string(row, 4, sanitize_excel_cell(&r.sheet)).map_err(|e| e.to_string())?;
        ws.write_string(row, 5, sanitize_excel_cell(&r.parcel)).map_err(|e| e.to_string())?;
        ws.write_string(row, 6, sanitize_excel_cell(&r.area)).map_err(|e| e.to_string())?;
        ws.write_string(row, 7, sanitize_excel_cell(&r.location)).map_err(|e| e.to_string())?;
        ws.write_string(row, 8, if r.valid { "Hợp lệ" } else { "Thiếu/Lỗi" }).map_err(|e| e.to_string())?;
        ws.write_string(row, 9, sanitize_excel_cell(&r.error)).map_err(|e| e.to_string())?;
    }
    let buf = wb.save_to_buffer().map_err(|e| e.to_string())?;
    atomic_write(&out, &buf).map_err(|e| e.to_string())?;
    Ok(out.display().to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn notice_validation_signature_preview_integrity_and_no_overwrite() {
        let dir = tempfile::tempdir().unwrap();
        let source = dir.path().join("source.xlsx");
        let mut book = Workbook::new();
        let sheet = book.add_worksheet();
        for (column, text) in ["STT", "Tên", "CCCD", "Tờ", "Thửa", "Diện tích"].iter().enumerate() {
            sheet.write_string(0, column as u16, *text).unwrap();
        }
        for (column, text) in ["1", "Nguyễn Văn A", "030065008662", "61", "24", "118"].iter().enumerate() {
            sheet.write_string(1, column as u16, *text).unwrap();
        }
        book.save(&source).unwrap();
        let inspection = inspect_notice_workbook(&source.display().to_string(), "Sheet1", 1, 2,
            NoticeColumnMapping { household_index: "A".into(), owner: "B".into(), identity: "C".into(),
                sheet: "D".into(), parcel: "E".into(), area: "F".into(), ..Default::default() }, true).unwrap();
        let cfg = NoticeBatchConfig { commune_code: "10930".into(), owner_address: "thôn Mậu Tài".into(),
            village: "Mậu Tài".into(), administrative_address: "xã Mao Điền, Thành phố Hải Phòng".into(),
            day: 30, month: 11, year: 2026, prefix: "CHUACOGIAY".into(), suffix: "TBXN".into(),
            template_id: "MAO_DIEN".into(), empty_location: "village".into(),
            template_fields: HashMap::from([("NGUOI_KY".into(), "Người ký kiểm thử".into())]), ..Default::default() };
        for code in ["", "1093", "109300", "10x30"] {
            let mut bad = cfg.clone(); bad.commune_code = code.into();
            assert!(validate_notice_config(&bad).is_err());
        }
        let mut bad_date = cfg.clone(); bad_date.day = 31;
        assert!(validate_notice_config(&bad_date).is_err());
        let legal = load_legal_defaults(None);
        let signature = compute_notice_signature(&inspection, &cfg, "out", "template", &legal);
        for field in ["owner_address", "village", "administrative_address", "location_fallback", "prefix", "suffix", "empty_location", "optional_empty"] {
            let mut json = serde_json::to_value(&cfg).unwrap(); json[field] = "changed".into();
            let changed: NoticeBatchConfig = serde_json::from_value(json).unwrap();
            assert_ne!(signature, compute_notice_signature(&inspection, &changed, "out", "template", &legal), "{}", field);
        }
        let mut changed = inspection.clone(); changed.records[0].owner = "Người khác".into();
        assert_ne!(signature, compute_notice_signature(&changed, &cfg, "out", "template", &legal));
        let output = dir.path().join("out").display().to_string();
        let preview = preview_notice(&inspection, &cfg, &output, 0, &dir.path().join("preview"), None).unwrap();
        verify_notice_preview(&preview.preview_path, &preview.preview_digest).unwrap();
        let generated = generate_notices(&inspection, &cfg, &output, &preview.signature, None).unwrap();
        assert_eq!(generated.success, 1);
        assert_eq!(generated.entries[0].2, "CHUACOGIAY_10930_61_24-TBXN.docx");
        let target = Path::new(&output).join(&generated.entries[0].2);
        let original = fs::read(&target).unwrap();
        let second = generate_notices(&inspection, &cfg, &output, &preview.signature, None).unwrap();
        assert_eq!((second.success, second.failed), (0, 1));
        assert_ne!(generated.txt_log, second.txt_log);
        assert_eq!(original, fs::read(target).unwrap());
        fs::write(&preview.preview_path, b"modified preview").unwrap();
        assert!(verify_notice_preview(&preview.preview_path, &preview.preview_digest).is_err());
        let tpl = WordTemplate::load(&resolve_template_path(&cfg, None).unwrap(), &[]).unwrap();
        let (mut values, _) = build_notice_values(&inspection.records[0], &cfg, None, (30, 11, 2026), &load_legal_defaults(None), &tpl.tokens);
        assert_eq!(values["XU_DONG"], "Mậu Tài");
        values.insert("GIAY_TO_NHAN_THAN".into(), "....".into());
        assert!(validate_notice_values(&values, &tpl.tokens).is_err());
    }

    #[test]
    fn test_notice_builder_smoke_equivalent() {
        let dir = tempfile::tempdir().unwrap();
        let src_xlsx = dir.path().join("synthetic.xlsx");
        let mut wb = Workbook::new();
        let ws = wb.add_worksheet();
        let _ = ws.set_name("Thử");
        for (c, h) in ["Tên hộ", "Tờ BĐ mới", "Thửa BĐ mới", "Diện tích bản đồ", "Giấy tờ nhân thân", "STT hộ"].iter().enumerate() {
            ws.write_string(0, c as u16, *h).unwrap();
        }
        ws.write_string(1, 0, "HỘ KIỂM THỬ").unwrap();
        ws.write_number(1, 1, 72).unwrap();
        ws.write_number(1, 2, 175).unwrap();
        ws.write_number(1, 3, 357).unwrap();
        ws.write_string(1, 4, "GIẤY TỜ KIỂM THỬ").unwrap();
        ws.write_number(1, 5, 1).unwrap();

        ws.write_number(2, 1, 72).unwrap();
        ws.write_number(2, 2, 176).unwrap();
        ws.write_number(2, 3, 200).unwrap();
        wb.save(&src_xlsx).unwrap();

        let insp = inspect_notice_workbook(
            &src_xlsx.display().to_string(),
            "Thử",
            1,
            2,
            NoticeColumnMapping {
                owner: "A".into(),
                sheet: "B".into(),
                parcel: "C".into(),
                area: "D".into(),
                location: "".into(),
                identity: "E".into(),
                household_index: "F".into(),
                birth_date: "".into(),
                ..Default::default()
            },
            true,
        )
        .unwrap();
        assert_eq!(insp.valid_count, 2);

        let mut fields = HashMap::new();
        fields.insert("NGUOI_KY".into(), "NGƯỜI KÝ KIỂM THỬ".into());
        fields.insert("NGUON_GOC_SU_DUNG_DAT".into(), "Nhà nước giao đất".into());
        fields.insert("TAI_SAN_DANG_KY".into(), "Không".into());
        fields.insert("GIAY_TO_DA_NOP".into(), "Đơn đăng ký đất đai".into());

        let cfg = NoticeBatchConfig {
            commune_code: "12345".into(),
            owner_address: "Địa chỉ thử".into(),
            village: "Thôn thử".into(),
            administrative_address: "Xã thử".into(),
            location_fallback: "Địa chỉ thửa thử".into(),
            day: 31,
            month: 8,
            year: 2026,
            include_notice_number: true,
            start_number: 100,
            prefix: "CHUACOGIAY".into(),
            suffix: "TBXN".into(),
            template_id: "MAO_DIEN".into(),
            template_path: String::new(),
            template_fields: fields,
            ..Default::default()
        };

        let out_dir = dir.path().join("output");
        let prev = preview_notice(&insp, &cfg, &out_dir.display().to_string(), 0, &dir.path().join("preview"), None).unwrap();
        assert!(!out_dir.exists());

        let gen = generate_notices(&insp, &cfg, &out_dir.display().to_string(), &prev.signature, None).unwrap();
        assert_eq!(gen.success, 2);
        assert_eq!(gen.entries[0].0, 100);
        assert_eq!(gen.entries[1].0, 101);
        assert!(Path::new(&gen.txt_log).is_file());
        assert!(Path::new(&gen.xlsx_log).is_file());
    }

    #[test]
    fn test_merged_stt_keeps_second_member_under_head_and_rejects_overflow_rows() {
        let dir = tempfile::tempdir().unwrap();

        // Case 1 (commit 3018e0a): STT 70 merged over head row, second named member row, parcel row, and summary row
        let merged_path = dir.path().join("merged-stt-two-names.xlsx");
        let mut book = umya_spreadsheet::new_file();
        let ws = book.get_sheet_mut(&0).unwrap();
        ws.set_name("Nguồn");
        for (i, h) in ["STT hộ", "Tên hộ", "Tờ", "Thửa", "Diện tích", "Giấy tờ"].iter().enumerate() {
            ws.get_cell_mut(((i + 1) as u32, 1u32)).set_value(*h);
        }
        ws.get_cell_mut((1u32, 2u32)).set_value("70");
        ws.get_cell_mut((2u32, 2u32)).set_value("NGUYỄN THỊ VỜI");
        ws.get_cell_mut((3u32, 2u32)).set_value("53");
        ws.get_cell_mut((4u32, 2u32)).set_value("291");
        ws.get_cell_mut((5u32, 2u32)).set_value("458");
        ws.get_cell_mut((6u32, 2u32)).set_value_string("030146000342");

        ws.get_cell_mut((2u32, 3u32)).set_value("ĐÀO ĐÌNH HẢI");
        ws.get_cell_mut((3u32, 3u32)).set_value("50");
        ws.get_cell_mut((4u32, 3u32)).set_value("66");
        ws.get_cell_mut((5u32, 3u32)).set_value("272");
        ws.get_cell_mut((6u32, 3u32)).set_value_string("030079002222");

        ws.get_cell_mut((3u32, 4u32)).set_value("50");
        ws.get_cell_mut((4u32, 4u32)).set_value("67");
        ws.get_cell_mut((5u32, 4u32)).set_value("152");

        ws.get_cell_mut((2u32, 5u32)).set_value("Tổng");
        ws.get_cell_mut((5u32, 5u32)).set_value("882");
        ws.add_merge_cells("A2:A5");

        ws.get_cell_mut((1u32, 6u32)).set_value("71");
        ws.get_cell_mut((2u32, 6u32)).set_value("HỘ SAU");
        ws.get_cell_mut((3u32, 6u32)).set_value("50");
        ws.get_cell_mut((4u32, 6u32)).set_value("68");
        ws.get_cell_mut((5u32, 6u32)).set_value("100");
        ws.get_cell_mut((6u32, 6u32)).set_value_string("030100000001");
        umya_spreadsheet::writer::xlsx::write(&book, &merged_path).unwrap();

        let mapping = NoticeColumnMapping {
            owner: "B".into(),
            sheet: "C".into(),
            parcel: "D".into(),
            area: "E".into(),
            location: "".into(),
            identity: "F".into(),
            household_index: "A".into(),
            birth_date: "".into(),
            ..Default::default()
        };
        let insp = inspect_notice_workbook(&merged_path.display().to_string(), "Nguồn", 1, 2, mapping.clone(), true).unwrap();
        assert_eq!(insp.valid_count, 4);
        let head_rows: Vec<(&str, &str, &str, &str)> = insp.records[..3]
            .iter()
            .map(|r| (r.parcel.as_str(), r.owner.as_str(), r.identity.as_str(), r.household_id.as_str()))
            .collect();
        assert_eq!(
            head_rows,
            vec![
                ("291", "NGUYỄN THỊ VỜI", "030146000342", "70"),
                ("66", "NGUYỄN THỊ VỜI", "030146000342", "70"),
                ("67", "NGUYỄN THỊ VỜI", "030146000342", "70"),
            ]
        );
        let people_names: Vec<&str> = insp.records[2].people.iter().map(|p| p.name.as_str()).collect();
        assert_eq!(people_names, vec!["NGUYỄN THỊ VỜI", "ĐÀO ĐÌNH HẢI"]);
        assert_eq!((insp.records[3].owner.as_str(), insp.records[3].household_id.as_str()), ("HỘ SAU", "71"));

        // Case 2 (commit 3018e0a): rows outside merged STT A2:A3 without STT must not inherit household 1
        let overflow_path = dir.path().join("merged-stt-overflow.xlsx");
        let mut book2 = umya_spreadsheet::new_file();
        let ws2 = book2.get_sheet_mut(&0).unwrap();
        ws2.set_name("Nguồn");
        for (i, h) in ["STT hộ", "Tên hộ", "Tờ", "Thửa", "Diện tích", "Giấy tờ"].iter().enumerate() {
            ws2.get_cell_mut(((i + 1) as u32, 1u32)).set_value(*h);
        }
        ws2.get_cell_mut((1u32, 2u32)).set_value("1");
        ws2.get_cell_mut((2u32, 2u32)).set_value("CHỦ HỘ");
        ws2.get_cell_mut((3u32, 2u32)).set_value("10");
        ws2.get_cell_mut((4u32, 2u32)).set_value("100");
        ws2.get_cell_mut((5u32, 2u32)).set_value("200");
        ws2.get_cell_mut((6u32, 2u32)).set_value("030064013684");

        ws2.get_cell_mut((3u32, 3u32)).set_value("10");
        ws2.get_cell_mut((4u32, 3u32)).set_value("101");
        ws2.get_cell_mut((5u32, 3u32)).set_value("300");
        ws2.add_merge_cells("A2:A3");

        ws2.get_cell_mut((2u32, 4u32)).set_value("NGƯỜI KHÁC");
        ws2.get_cell_mut((3u32, 4u32)).set_value("10");
        ws2.get_cell_mut((4u32, 4u32)).set_value("102");
        ws2.get_cell_mut((5u32, 4u32)).set_value("150");
        ws2.get_cell_mut((6u32, 4u32)).set_value("030064013685");

        ws2.get_cell_mut((3u32, 5u32)).set_value("10");
        ws2.get_cell_mut((4u32, 5u32)).set_value("103");
        ws2.get_cell_mut((5u32, 5u32)).set_value("120");
        umya_spreadsheet::writer::xlsx::write(&book2, &overflow_path).unwrap();

        let insp2 = inspect_notice_workbook(&overflow_path.display().to_string(), "Nguồn", 1, 2, mapping, true).unwrap();
        let valid_rows: Vec<usize> = insp2.records.iter().filter(|r| r.valid).map(|r| r.row).collect();
        assert_eq!(valid_rows, vec![2, 3]);
        let outside: Vec<&NoticeRecord> = insp2.records.iter().filter(|r| r.row == 4 || r.row == 5).collect();
        assert_eq!(outside.len(), 2);
        assert!(outside.iter().all(|r| !r.valid && r.owner.is_empty() && r.error.contains("ngoài ô STT gộp A2:A3")));
    }

    #[test]
    fn test_cross_household_duplicate_rule_and_distinct_sheet_rule() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("le-vu.xlsx");
        let mut wb = Workbook::new();
        let ws = wb.add_worksheet();
        let _ = ws.set_name("Nguồn");
        for (c, h) in ["STT", "Tên hộ", "CCCD", "Ngày sinh", "Tờ", "Thửa", "Diện tích", "Xứ đồng"].iter().enumerate() {
            ws.write_string(0, c as u16, *h).unwrap();
        }
        // Row 2: STT 1, 53/100 (unique)
        ws.write_number(1, 0, 1).unwrap();
        ws.write_string(1, 1, "Nguyễn Văn A").unwrap();
        ws.write_string(1, 2, "030063000001").unwrap();
        ws.write_number(1, 4, 53).unwrap();
        ws.write_number(1, 5, 100).unwrap();
        ws.write_number(1, 6, 400).unwrap();
        ws.write_string(1, 7, "Đồng Chằm").unwrap();
        // Row 3: STT 1, 53/228 (conflicts with row 5)
        ws.write_number(2, 4, 53).unwrap();
        ws.write_number(2, 5, 228).unwrap();
        ws.write_number(2, 6, 495).unwrap();
        ws.write_string(2, 7, "Mả Dà").unwrap();
        // Row 4: STT 2, 57/235 (same owner repeated on row 6 -> keep one)
        ws.write_number(3, 0, 2).unwrap();
        ws.write_string(3, 1, "Trần Văn B").unwrap();
        ws.write_string(3, 2, "030063000002").unwrap();
        ws.write_number(3, 4, 57).unwrap();
        ws.write_number(3, 5, 235).unwrap();
        ws.write_number(3, 6, 759).unwrap();
        ws.write_string(3, 7, "Ngo Lô 4").unwrap();
        // Row 5: STT 3, 53/228 (different owner -> conflict)
        ws.write_number(4, 0, 3).unwrap();
        ws.write_string(4, 1, "Lê Thị C").unwrap();
        ws.write_string(4, 2, "030163000003").unwrap();
        ws.write_number(4, 4, 53).unwrap();
        ws.write_number(4, 5, 228).unwrap();
        ws.write_number(4, 6, 495).unwrap();
        ws.write_string(4, 7, "Đồng Dộc").unwrap();
        // Row 6: STT 4, Trần Văn B repeating identical 57/235 -> deduplicated
        ws.write_number(5, 0, 4).unwrap();
        ws.write_string(5, 1, "Trần Văn B").unwrap();
        ws.write_string(5, 2, "030063000002").unwrap();
        ws.write_number(5, 4, 57).unwrap();
        ws.write_number(5, 5, 235).unwrap();
        ws.write_number(5, 6, 759).unwrap();
        ws.write_string(5, 7, "Ngo Lô 4").unwrap();
        // Row 7: STT 5, 56/100 (same thửa 100 on DIFFERENT tờ 56 -> NOT duplicate!)
        ws.write_number(6, 0, 5).unwrap();
        ws.write_string(6, 1, "Phạm Văn D").unwrap();
        ws.write_string(6, 2, "030063000004").unwrap();
        ws.write_number(6, 4, 56).unwrap();
        ws.write_number(6, 5, 100).unwrap();
        ws.write_number(6, 6, 300).unwrap();
        ws.write_string(6, 7, "Gốc Đề").unwrap();
        wb.save(&path).unwrap();

        let insp = inspect_notice_workbook(
            &path.display().to_string(),
            "Nguồn",
            1,
            2,
            NoticeColumnMapping {
                owner: "B".into(),
                sheet: "E".into(),
                parcel: "F".into(),
                area: "G".into(),
                location: "H".into(),
                identity: "C".into(),
                household_index: "A".into(),
                birth_date: "D".into(),
                ..Default::default()
            },
            true,
        )
        .unwrap();
        let valid_pairs: std::collections::HashSet<(String, String)> = insp
            .records
            .iter()
            .filter(|r| r.valid)
            .map(|r| (r.sheet.clone(), r.parcel.clone()))
            .collect();
        let expected: std::collections::HashSet<(String, String)> = [
            ("53".to_string(), "100".to_string()),
            ("57".to_string(), "235".to_string()),
            ("56".to_string(), "100".to_string()),
        ]
        .into_iter()
        .collect();
        assert_eq!(valid_pairs, expected);
        assert_eq!(insp.valid_count, 3);
        assert_eq!(insp.invalid_count, 2);
    }

    #[test]
    fn test_notice_list_numbering_date_rules_fallback_dots_and_cam_giang() {
        let dir = tempfile::tempdir().unwrap();
        let src = dir.path().join("list_and_fallback.xlsx");
        let mut wb = Workbook::new();
        let ws = wb.add_worksheet();
        let _ = ws.set_name("Data");
        for (c, h) in ["STT", "Họ tên", "CCCD", "Ngày sinh", "Tờ", "Thửa chính", "Thửa phụ 1", "Thửa phụ 2", "DT", "Xứ đồng"]
            .iter()
            .enumerate()
        {
            ws.write_string(0, c as u16, *h).unwrap();
        }
        // Row 2: uses primary parcel 100
        ws.write_number(1, 0, 1).unwrap();
        ws.write_string(1, 1, "NGUYỄN VĂN A").unwrap();
        ws.write_string(1, 2, "030063000001").unwrap();
        ws.write_string(1, 3, "1963").unwrap();
        ws.write_number(1, 4, 12).unwrap();
        ws.write_number(1, 5, 100).unwrap();
        ws.write_number(1, 8, 250).unwrap();
        ws.write_string(1, 9, "Đồng A").unwrap();
        // Row 3: member + uses fallback 1 (parcel 101)
        ws.write_string(2, 1, "TRẦN THỊ B").unwrap();
        ws.write_string(2, 2, "030165000002").unwrap();
        ws.write_string(2, 3, "1965").unwrap();
        ws.write_number(2, 4, 12).unwrap();
        ws.write_number(2, 6, 101).unwrap();
        ws.write_number(2, 8, 300).unwrap();
        // Row 4: uses fallback 2 (parcel 102)
        ws.write_number(3, 4, 12).unwrap();
        ws.write_number(3, 7, 102).unwrap();
        ws.write_number(3, 8, 150).unwrap();
        wb.save(&src).unwrap();

        let insp = inspect_notice_workbook_ex(&NoticeInspectParams {
            excel_path: src.display().to_string(),
            sheet_name: "Data".into(),
            header_row: 1,
            header_row_2: None,
            start_row: 2,
            end_row: None,
            mapping: NoticeColumnMapping {
                household_index: "A".into(),
                owner: "B".into(),
                identity: "C".into(),
                birth_date: "D".into(),
                sheet: "E".into(),
                parcel: "F".into(),
                parcel_fallback_1: "G".into(),
                parcel_fallback_2: "H".into(),
                area: "I".into(),
                location: "J".into(),
            },
            require_identity: true,
        })
        .unwrap();
        assert_eq!(insp.valid_count, 3);
        let parcels: Vec<&str> = insp.records.iter().map(|r| r.parcel.as_str()).collect();
        assert_eq!(parcels, vec!["100", "101", "102"]);

        let mut fields = HashMap::new();
        fields.insert("NGUOI_KY".into(), "LÊ VĂN ĐỊNH".into());
        let cfg = NoticeBatchConfig {
            commune_code: "10930".into(),
            owner_address: "Thôn 1".into(),
            village: "Thôn 1".into(),
            administrative_address: "Xã Tân Hòa".into(),
            location_fallback: "Thôn 1".into(),
            day: 1,
            month: 9,
            year: 2026,
            include_notice_number: true,
            number_mode: "list".into(),
            number_list: "397-398".into(),
            continue_after_list: true,
            continue_number: Some(410),
            number_date_rules: vec![NumberDateRule {
                numbers: "398".into(),
                date: "15/09/2026".into(),
            }],
            optional_empty: "dots".into(),
            prefix: "CHUACOGIAY".into(),
            suffix: "TBXN".into(),
            template_id: "CAM_GIANG".into(),
            template_path: String::new(),
            template_fields: fields,
            ..Default::default()
        };

        let plan = build_number_plan(&cfg, 3).unwrap();
        assert_eq!(plan[0], (Some(397), (1, 9, 2026)));
        assert_eq!(plan[1], (Some(398), (15, 9, 2026)));
        assert_eq!(plan[2], (Some(410), (1, 9, 2026)));

        let out_dir = dir.path().join("cam_giang_out");
        let prev = preview_notice(&insp, &cfg, &out_dir.display().to_string(), 1, &dir.path().join("prev"), None).unwrap();
        let gen = generate_notices(&insp, &cfg, &out_dir.display().to_string(), &prev.signature, None).unwrap();
        assert_eq!(gen.success, 3);
        assert_eq!(gen.entries[0].0, 397);
        assert_eq!(gen.entries[1].0, 398);
        assert_eq!(gen.entries[2].0, 410);
    }
}
