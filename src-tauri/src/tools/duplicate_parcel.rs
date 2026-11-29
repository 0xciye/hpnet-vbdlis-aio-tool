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

    let mut out_buf = std::io::Cursor::new(Vec::new());
    umya_spreadsheet::writer::xlsx::write_writer(&book, &mut out_buf)
        .map_err(|e| format!("Lỗi ghi file Excel đầu ra: {}", e))?;
    atomic_write(&output, &out_buf.into_inner()).map_err(|e| e.to_string())?;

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
    let header_fmt = Format::new()
        .set_bold()
        .set_background_color(rust_xlsxwriter::Color::RGB(0x1F4E78))
        .set_font_color(rust_xlsxwriter::Color::White);
    let cleared_set: HashSet<usize> = cleared.iter().copied().collect();

    // 1. Summary sheet
    let ws_sum = wb.add_worksheet();
    let _ = ws_sum.set_name("Summary");
    ws_sum.write_string_with_format(0, 0, "Trạng thái", &header_fmt).map_err(|e| e.to_string())?;
    ws_sum.write_string_with_format(0, 1, "Số dòng", &header_fmt).map_err(|e| e.to_string())?;
    let mut counts: HashMap<&str, usize> = HashMap::new();
    for r in &scan.records {
        *counts.entry(r.status.as_str()).or_insert(0) += 1;
    }
    let summary_items: [(&str, usize); 6] = [
        ("TOTAL_ROWS_SCANNED", scan.total_rows_scanned),
        ("SUMMARY_ROWS_PROTECTED", scan.summary_rows.len()),
        ("EXACT_DUPLICATE", *counts.get("EXACT_DUPLICATE").unwrap_or(&0)),
        ("PARCEL_CONFLICTS", scan.conflict_rows),
        ("CLEARED_ROWS", cleared_set.len()),
        ("OK", *counts.get("OK").unwrap_or(&0)),
    ];
    for (idx, (label, val)) in summary_items.iter().enumerate() {
        ws_sum.write_string((idx + 1) as u32, 0, *label).map_err(|e| e.to_string())?;
        ws_sum.write_number((idx + 1) as u32, 1, *val as f64).map_err(|e| e.to_string())?;
    }

    let write_detail_sheet = |wb: &mut Workbook, name: &str, rows: Vec<&ParcelDuplicateRecord>| -> Result<(), String> {
        let ws = wb.add_worksheet();
        let _ = ws.set_name(name);
        let headers = ["Dòng", "Hộ", "Chủ hộ", "Số tờ", "Số thửa", "Diện tích", "Xứ đồng", "Trạng thái", "Dòng liên quan", "Đã Clear"];
        for (c, h) in headers.iter().enumerate() {
            ws.write_string_with_format(0, c as u16, *h, &header_fmt).map_err(|e| e.to_string())?;
        }
        for (idx, r) in rows.into_iter().enumerate() {
            let row = (idx + 1) as u32;
            ws.write_number(row, 0, r.row as f64).map_err(|e| e.to_string())?;
            ws.write_number(row, 1, r.household as f64).map_err(|e| e.to_string())?;
            ws.write_string(row, 2, sanitize_excel_cell(&r.owner_name)).map_err(|e| e.to_string())?;
            ws.write_string(row, 3, sanitize_excel_cell(&r.sheet)).map_err(|e| e.to_string())?;
            ws.write_string(row, 4, sanitize_excel_cell(&r.parcel)).map_err(|e| e.to_string())?;
            ws.write_string(row, 5, sanitize_excel_cell(r.area.as_deref().unwrap_or(""))).map_err(|e| e.to_string())?;
            ws.write_string(row, 6, sanitize_excel_cell(&r.location)).map_err(|e| e.to_string())?;
            ws.write_string(row, 7, &r.status).map_err(|e| e.to_string())?;
            let rel = r.related_rows.iter().map(|v| v.to_string()).collect::<Vec<_>>().join(", ");
            ws.write_string(row, 8, &rel).map_err(|e| e.to_string())?;
            ws.write_string(row, 9, if cleared_set.contains(&r.row) { "Đã clear" } else { "Giữ nguyên" })
                .map_err(|e| e.to_string())?;
        }
        Ok(())
    };

    write_detail_sheet(
        &mut wb,
        "Exact Duplicates",
        scan.records.iter().filter(|r| r.status == "EXACT_DUPLICATE").collect(),
    )?;
    write_detail_sheet(
        &mut wb,
        "Parcel Conflicts",
        scan.records
            .iter()
            .filter(|r| r.status.starts_with("SAME_PARCEL_DIFFERENT_"))
            .collect(),
    )?;
    write_detail_sheet(
        &mut wb,
        "Cross Household",
        scan.records
            .iter()
            .filter(|r| r.status == "CROSS_HOUSEHOLD_DUPLICATE")
            .collect(),
    )?;
    write_detail_sheet(
        &mut wb,
        "Incomplete Data",
        scan.records.iter().filter(|r| r.status == "INCOMPLETE_DATA").collect(),
    )?;

    let buf = wb.save_to_buffer().map_err(|e| e.to_string())?;
    atomic_write(report_path, &buf).map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    use calamine::{open_workbook_auto, Reader};
    use crate::tools::land_id::cell_to_string;

    fn make_source(path: &Path) {
        let mut book = umya_spreadsheet::new_file();
        let ws = book.get_sheet_mut(&0).unwrap();
        ws.set_name("Data");
        ws.get_cell_mut((2u32, 1u32)).set_value("Họ tên");
        ws.get_cell_mut((7u32, 1u32)).set_value("Số tờ");
        ws.get_cell_mut((8u32, 1u32)).set_value("Số thửa");
        ws.get_cell_mut((9u32, 1u32)).set_value("Diện tích");
        ws.get_cell_mut((10u32, 1u32)).set_value("Xứ đồng");

        let rows: Vec<(u32, &str, &str, &str, &str, &str)> = vec![
            (4, "Nguyễn Văn A", "39", "19", "500", "Đồng Cầu"),
            (5, "Nguyễn Thị B", "39.0", " 19 ", "500.00", " đồng   cầu "),
            (6, "Nguyễn Văn C", "39", "19", "520", "Đồng Cầu"),
            (7, "", "39", "20", "10", "Khác"),
            (8, " TỔNG   DT ", "protected", "protected", "1030", "protected"),
            (9, "Trần Văn D", "39", "19", "500", "Đồng Cầu"),
            (10, "", "40", "20", "", "Đồng Mới"),
            (11, "", "40", "20", "100", "Đồng Mới"),
            (12, "tổng dt", "protected2", "protected2", "600", "protected2"),
        ];
        for (r, name, s, p, area, loc) in rows {
            if !name.is_empty() {
                ws.get_cell_mut((2u32, r)).set_value_string(name);
            }
            if !s.is_empty() {
                ws.get_cell_mut((7u32, r)).set_value_string(s);
            }
            if !p.is_empty() {
                ws.get_cell_mut((8u32, r)).set_value_string(p);
            }
            if !area.is_empty() {
                ws.get_cell_mut((9u32, r)).set_value_string(area);
            }
            if !loc.is_empty() {
                ws.get_cell_mut((10u32, r)).set_value_string(loc);
            }
        }
        umya_spreadsheet::writer::xlsx::write(&book, path).unwrap();
    }

    #[test]
    fn test_household_boundary_duplicates_and_normalization() {
        assert_eq!(norm_id("39"), norm_id("39.0"));
        let distinct: HashSet<String> = ["39", "39.1", "39/1", "39A"].into_iter().map(norm_id).collect();
        assert_eq!(distinct.len(), 4);
        assert_eq!(norm_area("500"), norm_area("500.00"));

        let dir = tempfile::tempdir().unwrap();
        let src = dir.path().join("input.xlsx");
        make_source(&src);
        let res = scan_duplicates(DuplicateScanConfig {
            source: src.display().to_string(),
            sheet_name: "Data".into(),
            start_row: 4,
            name_column: "B".into(),
            sheet_column: "G".into(),
            parcel_column: "H".into(),
            area_column: "I".into(),
            location_column: "J".into(),
            clear_start_column: "G".into(),
            clear_end_column: "X".into(),
        })
        .unwrap();

        assert_eq!(res.summary_rows, vec![8, 12]);
        let by_row: HashMap<usize, &ParcelDuplicateRecord> = res.records.iter().map(|r| (r.row, r)).collect();
        for row in [4, 5, 6, 9, 10, 11] {
            assert_eq!(by_row[&row].status, "EXACT_DUPLICATE");
            assert!(by_row[&row].selected);
        }
        assert_eq!(by_row[&4].household, 1);
        assert_eq!(by_row[&7].household, 1);
        assert_eq!(by_row[&7].status, "OK");
        assert_eq!(by_row[&9].household, 2);
        let rel4: HashSet<usize> = by_row[&4].related_rows.iter().copied().collect();
        assert_eq!(rel4, HashSet::from([5, 6, 9]));
        let rel10: HashSet<usize> = by_row[&10].related_rows.iter().copied().collect();
        assert_eq!(rel10, HashSet::from([11]));
    }

    #[test]
    fn test_apply_cleanup_preserves_summary_clears_merged_cells_and_writes_5_sheet_report() {
        let dir = tempfile::tempdir().unwrap();
        let src = dir.path().join("merged.xlsx");
        make_source(&src);
        // Add a merged cell W4:X4 inside the clear range G..X
        let mut book = umya_spreadsheet::reader::xlsx::read(&src).unwrap();
        let ws = book.get_sheet_by_name_mut("Data").unwrap();
        ws.add_merge_cells("W4:X4");
        ws.get_cell_mut((23u32, 4u32)).set_value("merged metadata");
        umya_spreadsheet::writer::xlsx::write(&book, &src).unwrap();
        let original = fs::read(&src).unwrap();

        let scan = scan_duplicates(DuplicateScanConfig {
            source: src.display().to_string(),
            sheet_name: "Data".into(),
            start_row: 4,
            name_column: "B".into(),
            sheet_column: "G".into(),
            parcel_column: "H".into(),
            area_column: "I".into(),
            location_column: "J".into(),
            clear_start_column: "G".into(),
            clear_end_column: "X".into(),
        })
        .unwrap();

        let selected: Vec<usize> = scan.records.iter().filter(|r| r.selected).map(|r| r.row).collect();
        let out_path = dir.path().join("cleaned.xlsx");
        let cleanup = apply_duplicate_cleanup(scan.clone(), &out_path.display().to_string(), selected).unwrap();

        // Source untouched & backup exact byte copy
        assert_eq!(fs::read(&src).unwrap(), original);
        assert_eq!(fs::read(&cleanup.backup_path).unwrap(), original);

        // Verify cleaned cells and preserved columns / summary rows
        let mut out_wb = open_workbook_auto(&cleanup.output_path).unwrap();
        let range = out_wb.worksheet_range("Data").unwrap();
        assert_eq!(range.get_value((3, 1)).map(cell_to_string).unwrap_or_default(), "Nguyễn Văn A");
        assert_eq!(range.get_value((4, 1)).map(cell_to_string).unwrap_or_default(), "Nguyễn Thị B");
        for row in [4usize, 5, 6, 9, 10, 11] {
            for col in 7usize..=24 {
                let v = range
                    .get_value(((row - 1) as u32, (col - 1) as u32))
                    .map(cell_to_string)
                    .unwrap_or_default();
                assert!(v.is_empty(), "Expected cell ({},{}) cleared, got '{}'", row, col, v);
            }
        }
        assert_eq!(range.get_value((7, 6)).map(cell_to_string).unwrap_or_default(), "protected");
        assert!(range.get_value((7, 1)).map(cell_to_string).unwrap_or_default().trim().starts_with("TỔNG"));

        // Verify 5-sheet report
        let rep_wb = open_workbook_auto(&cleanup.report_path).unwrap();
        let sheets: HashSet<String> = rep_wb.sheet_names().iter().cloned().collect();
        for expected in ["Summary", "Exact Duplicates", "Parcel Conflicts", "Cross Household", "Incomplete Data"] {
            assert!(sheets.contains(expected), "Missing report sheet {}", expected);
        }

        // Reject attempting to clear a protected/non-duplicate row (e.g. row 8 TỔNG DT)
        assert!(apply_duplicate_cleanup(scan, &dir.path().join("bad.xlsx").display().to_string(), vec![8]).is_err());
    }
}
