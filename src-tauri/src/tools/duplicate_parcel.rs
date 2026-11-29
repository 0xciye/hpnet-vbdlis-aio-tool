use crate::security::{atomic_write, safe_existing_path, safe_output_path, sanitize_excel_cell};
use crate::tools::land_id::{
    col_letter_to_index, is_summary_label, normalize_whitespace, read_excel_rows,
};
use rust_xlsxwriter::{Format, Workbook};
use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::Path;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DuplicateScanConfig {
    pub source: String,
    pub sheet_name: String,
    pub start_row: usize,
    pub name_column: String,
    pub sheet_column: String,
    pub parcel_column: String,
    pub area_column: String,
    pub location_column: String,
    pub clear_start_column: String,
    pub clear_end_column: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ParcelDuplicateRecord {
    pub household: usize,
    pub row: usize,
    pub owner_name: String,
    pub sheet: String,
    pub parcel: String,
    pub area: Option<String>,
    pub location: String,
    pub status: String,
    pub action: String,
    pub related_rows: Vec<usize>,
    pub selected: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DuplicateScanResult {
    pub config: DuplicateScanConfig,
    pub records: Vec<ParcelDuplicateRecord>,
    pub summary_rows: Vec<usize>,
    pub total_rows_scanned: usize,
    pub exact_duplicate_rows: usize,
    pub conflict_rows: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CleanupResult {
    pub output_path: String,
    pub backup_path: String,
    pub cleared_rows: Vec<usize>,
    pub report_path: String,
}

fn norm_id(val: &str) -> String {
    let t = val.trim();
    if t.is_empty() {
        return String::new();
    }
    if let Ok(num) = t.parse::<f64>() {
        if num.fract() == 0.0 && num.abs() < 1e15 {
            return format!("{}", num as i64);
        }
        return format!("{}", num);
    }
    t.to_lowercase()
}

fn norm_area(val: &str) -> Option<String> {
    let t = val.trim();
    if t.is_empty() {
        return None;
    }
    if let Ok(num) = t.replace(',', ".").parse::<f64>() {
        if num.fract() == 0.0 {
            return Some(format!("{}", num as i64));
        }
        return Some(format!("{}", num));
    }
    Some(normalize_whitespace(t).to_lowercase())
}

pub fn scan_duplicates(config: DuplicateScanConfig) -> Result<DuplicateScanResult, String> {
    let path = safe_existing_path(&config.source).map_err(|e| e.to_string())?;
    for col in [
        &config.name_column,
        &config.sheet_column,
        &config.parcel_column,
        &config.clear_start_column,
        &config.clear_end_column,
    ] {
        col_letter_to_index(col)?;
    }
    for opt_col in [&config.area_column, &config.location_column] {
        if !opt_col.trim().is_empty() {
            col_letter_to_index(opt_col)?;
        }
    }
    if col_letter_to_index(&config.clear_start_column)? > col_letter_to_index(&config.clear_end_column)? {
        return Err("Cột bắt đầu clear phải đứng trước cột kết thúc.".to_string());
    }

    let rows = read_excel_rows(&path, &config.sheet_name, config.start_row)?;
    let name_col = config.name_column.to_ascii_uppercase();
    let sheet_col = config.sheet_column.to_ascii_uppercase();
    let parcel_col = config.parcel_column.to_ascii_uppercase();
    let area_col = config.area_column.to_ascii_uppercase();
    let loc_col = config.location_column.to_ascii_uppercase();

    let mut household = 1usize;
    let mut summary_rows = Vec::new();
    let mut records = Vec::new();
    let mut total_scanned = 0usize;

    for (row_num, map) in &rows {
        total_scanned += 1;
        let name_val = map.get(&name_col).map(|s| s.as_str()).unwrap_or("");
        if is_summary_label(name_val) {
            summary_rows.push(*row_num);
            household += 1;
            continue;
        }
        let s_num = norm_id(map.get(&sheet_col).map(|s| s.as_str()).unwrap_or(""));
        let p_num = norm_id(map.get(&parcel_col).map(|s| s.as_str()).unwrap_or(""));
        if s_num.is_empty() || p_num.is_empty() {
            continue;
        }
        records.push(ParcelDuplicateRecord {
            household,
            row: *row_num,
            owner_name: normalize_whitespace(name_val),
            sheet: s_num,
            parcel: p_num,
            area: norm_area(map.get(&area_col).map(|s| s.as_str()).unwrap_or("")),
            location: normalize_whitespace(map.get(&loc_col).map(|s| s.as_str()).unwrap_or("")).to_lowercase(),
            status: "OK".to_string(),
            action: String::new(),
            related_rows: Vec::new(),
            selected: false,
        });
    }

    // Classify within (household, sheet, parcel)
    let mut hh_groups: HashMap<(usize, String, String), Vec<usize>> = HashMap::new();
    for (idx, rec) in records.iter().enumerate() {
        hh_groups
            .entry((rec.household, rec.sheet.clone(), rec.parcel.clone()))
            .or_default()
            .push(idx);
    }

    for indices in hh_groups.values() {
        if indices.len() < 2 {
            continue;
        }
        let mut sig_map: HashMap<(Option<String>, String), Vec<usize>> = HashMap::new();
        for &idx in indices {
            let r = &records[idx];
            sig_map
                .entry((r.area.clone(), r.location.clone()))
                .or_default()
                .push(idx);
        }
        let mut reps = Vec::new();
        for same in sig_map.values() {
            reps.push(same[0]);
            if same.len() >= 2 {
                let row_nums: Vec<usize> = same.iter().map(|&i| records[i].row).collect();
                for &idx in same {
                    let cur_row = records[idx].row;
                    records[idx].status = "EXACT_DUPLICATE".to_string();
                    records[idx].action = "Clear".to_string();
                    records[idx].related_rows = row_nums.iter().copied().filter(|&r| r != cur_row).collect();
                    records[idx].selected = true;
                }
            }
        }
        for &idx in &reps {
            if records[idx].status == "EXACT_DUPLICATE" {
                continue;
            }
            let others: Vec<usize> = reps.iter().copied().filter(|&o| o != idx).collect();
            if others.is_empty() {
                continue;
            }
            let diff_area = others.iter().any(|&o| records[o].area != records[idx].area);
            let diff_loc = others.iter().any(|&o| records[o].location != records[idx].location);
            let status = if records[idx].area.is_none() || others.iter().any(|&o| records[o].area.is_none()) {
                "INCOMPLETE_DATA"
            } else if diff_area && diff_loc {
                "SAME_PARCEL_DIFFERENT_AREA_AND_LOCATION"
            } else if diff_area {
                "SAME_PARCEL_DIFFERENT_AREA"
            } else if diff_loc {
                "SAME_PARCEL_DIFFERENT_LOCATION"
            } else {
                continue;
            };
            records[idx].status = status.to_string();
            records[idx].action = "Xem lại".to_string();
            records[idx].related_rows = others.iter().map(|&o| records[o].row).collect();
        }
    }

    // Global (sheet, parcel) duplicate detection across households
    let mut global_groups: HashMap<(String, String), Vec<usize>> = HashMap::new();
    for (idx, rec) in records.iter().enumerate() {
        global_groups
            .entry((rec.sheet.clone(), rec.parcel.clone()))
            .or_default()
            .push(idx);
    }
    for indices in global_groups.values() {
        if indices.len() < 2 {
            continue;
        }
        let row_nums: Vec<usize> = indices.iter().map(|&i| records[i].row).collect();
        for &idx in indices {
            let cur_row = records[idx].row;
            records[idx].status = "EXACT_DUPLICATE".to_string();
            records[idx].action = "Clear".to_string();
            records[idx].related_rows = row_nums.iter().copied().filter(|&r| r != cur_row).collect();
            records[idx].selected = true;
        }
    }

    let exact_duplicate_rows = records.iter().filter(|r| r.status == "EXACT_DUPLICATE").count();
    let conflict_rows = records
        .iter()
        .filter(|r| r.status != "OK" && r.status != "EXACT_DUPLICATE")
        .count();

    Ok(DuplicateScanResult {
        config,
        records,
        summary_rows,
        total_rows_scanned: total_scanned,
        exact_duplicate_rows,
        conflict_rows,
    })
}

pub fn apply_duplicate_cleanup(
    scan: DuplicateScanResult,
    output_path_str: &str,
    selected_rows: Vec<usize>,
) -> Result<CleanupResult, String> {
    let source = safe_existing_path(&scan.config.source).map_err(|e| e.to_string())?;
    let output = safe_output_path(output_path_str).map_err(|e| e.to_string())?;
    let allowed: HashSet<usize> = scan
        .records
        .iter()
        .filter(|r| r.status == "EXACT_DUPLICATE")
        .map(|r| r.row)
        .collect();
    let chosen: HashSet<usize> = selected_rows.into_iter().collect();
    if !chosen.is_subset(&allowed) {
        return Err("Có dòng không thuộc kế hoạch duplicate đã xác nhận.".to_string());
    }
    let summary_set: HashSet<usize> = scan.summary_rows.iter().copied().collect();

    // Backup source atomically before modifying
    let backup_dir = source.parent().unwrap_or_else(|| Path::new(".")).join("backup_before_cleanup");
    fs::create_dir_all(&backup_dir).map_err(|e| e.to_string())?;
    let stem = source.file_stem().and_then(|s| s.to_str()).unwrap_or("source");
    let ext = source.extension().and_then(|s| s.to_str()).unwrap_or("xlsx");
    let backup_path = backup_dir.join(format!("{}_{}.{}", stem, chrono::Local::now().format("%Y%m%d_%H%M%S"), ext));
    fs::copy(&source, &backup_path).map_err(|e| format!("Không tạo được backup: {}", e))?;

    let start_col = col_letter_to_index(&scan.config.clear_start_column)?;
    let end_col = col_letter_to_index(&scan.config.clear_end_column)?;
    let mut book = umya_spreadsheet::reader::xlsx::read(&source)
        .map_err(|e| format!("Không đọc được file Excel bằng umya: {}", e))?;
    let ws = book
        .get_sheet_by_name_mut(&scan.config.sheet_name)
        .ok_or_else(|| "Sheet đã chọn không tồn tại.".to_string())?;

    let mut cleared_sorted: Vec<usize> = chosen.into_iter().collect();
    cleared_sorted.sort_unstable();
    for &row in &cleared_sorted {
        if summary_set.contains(&row) {
            return Err(format!("Dòng Tổng DT {} được bảo vệ, không thể clear.", row));
        }
        for col in start_col..=end_col {
            ws.get_cell_mut((col as u32, row as u32)).set_value("");
        }
    }

    let tmp_out = tempfile::NamedTempFile::new_in(output.parent().unwrap_or_else(|| Path::new(".")))
        .map_err(|e| e.to_string())?;
    umya_spreadsheet::writer::xlsx::write(&book, tmp_out.path())
        .map_err(|e| format!("Lỗi ghi file Excel đầu ra: {}", e))?;
    let bytes = fs::read(tmp_out.path()).map_err(|e| e.to_string())?;
    atomic_write(&output, &bytes).map_err(|e| e.to_string())?;

    // Write audit report
    let report_path = output.with_file_name(format!(
        "{}_duplicate_report.xlsx",
        output.file_stem().and_then(|s| s.to_str()).unwrap_or("output")
    ));
    write_duplicate_report(&report_path, &scan, &cleared_sorted)?;

    Ok(CleanupResult {
        output_path: output.display().to_string(),
        backup_path: backup_path.display().to_string(),
        cleared_rows: cleared_sorted,
        report_path: report_path.display().to_string(),
    })
}

pub fn export_duplicate_report_only(scan: &DuplicateScanResult, output_path: &str) -> Result<String, String> {
    let report = safe_output_path(output_path).map_err(|e| e.to_string())?;
    write_duplicate_report(&report, scan, &[])?;
    Ok(report.display().to_string())
}

fn write_duplicate_report(
    report_path: &Path,
    scan: &DuplicateScanResult,
    cleared: &[usize],
) -> Result<(), String> {
    let mut wb = Workbook::new();
    let ws = wb.add_worksheet();
    let _ = ws.set_name("BaoCaoTrungThua");
    let bold = Format::new().set_bold();
    let headers = ["Dòng", "Hộ", "Chủ hộ", "Số tờ", "Số thửa", "Diện tích", "Trạng thái", "Đã Clear"];
    for (c, h) in headers.iter().enumerate() {
        ws.write_string_with_format(0, c as u16, *h, &bold).map_err(|e| e.to_string())?;
    }
    let cleared_set: HashSet<usize> = cleared.iter().copied().collect();
    for (idx, r) in scan.records.iter().filter(|r| r.status != "OK").enumerate() {
        let row = (idx + 1) as u32;
        ws.write_number(row, 0, r.row as f64).map_err(|e| e.to_string())?;
        ws.write_number(row, 1, r.household as f64).map_err(|e| e.to_string())?;
        ws.write_string(row, 2, sanitize_excel_cell(&r.owner_name)).map_err(|e| e.to_string())?;
        ws.write_string(row, 3, sanitize_excel_cell(&r.sheet)).map_err(|e| e.to_string())?;
        ws.write_string(row, 4, sanitize_excel_cell(&r.parcel)).map_err(|e| e.to_string())?;
        ws.write_string(row, 5, sanitize_excel_cell(r.area.as_deref().unwrap_or(""))).map_err(|e| e.to_string())?;
        ws.write_string(row, 6, &r.status).map_err(|e| e.to_string())?;
        ws.write_string(row, 7, if cleared_set.contains(&r.row) { "Đã clear" } else { "Giữ nguyên" })
            .map_err(|e| e.to_string())?;
    }
    let buf = wb.save_to_buffer().map_err(|e| e.to_string())?;
    atomic_write(report_path, &buf).map_err(|e| e.to_string())
}
