use calamine::{open_workbook_auto, Data, Range, Reader};
use regex::Regex;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::path::Path;
use std::sync::OnceLock;
use unicode_normalization::UnicodeNormalization;

/// Convert Excel column letter (e.g. "A", "AZ", up to "XFD") to 1-based column index safely without overflow.
pub fn col_letter_to_index(col: &str) -> Result<usize, String> {
    let trimmed = col.trim().to_ascii_uppercase();
    if trimmed.is_empty() || trimmed.len() > 3 || !trimmed.bytes().all(|b| b.is_ascii_uppercase()) {
        return Err(format!("Tên cột Excel không hợp lệ: {}", col));
    }
    let mut acc: usize = 0;
    for b in trimmed.bytes() {
        acc = acc
            .checked_mul(26)
            .and_then(|v| v.checked_add((b - b'A') as usize + 1))
            .ok_or_else(|| format!("Tên cột Excel vượt giới hạn: {}", col))?;
    }
    if acc == 0 || acc > 16384 {
        return Err(format!("Tên cột Excel vượt quá cột tối đa XFD (16384): {}", col));
    }
    Ok(acc)
}

/// Convert 1-based column index to Excel column letter ("A", "Z", "AA", ...).
pub fn index_to_col_letter(mut idx: usize) -> String {
    let mut chars = Vec::new();
    while idx > 0 {
        let rem = (idx - 1) % 26;
        chars.push((b'A' + rem as u8) as char);
        idx = (idx - 1) / 26;
    }
    chars.into_iter().rev().collect()
}

pub fn normalize_whitespace(s: &str) -> String {
    s.replace('\u{00a0}', " ")
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
}

pub fn is_blank_str(s: &str) -> bool {
    let t = s.trim();
    if t.is_empty() {
        return true;
    }
    matches!(t.to_ascii_lowercase().as_str(), "nan" | "null" | "none")
}

pub fn cell_to_string(cell: &Data) -> String {
    match cell {
        Data::Empty => String::new(),
        Data::String(s) => s.clone(),
        Data::Int(i) => i.to_string(),
        Data::Float(f) => {
            if f.fract() == 0.0 && f.abs() < 1e15 {
                format!("{}", *f as i64)
            } else {
                f.to_string()
            }
        }
        Data::Bool(b) => b.to_string(),
        Data::DateTime(dt) => {
            let serial = dt.as_f64();
            if serial.is_finite() && serial >= 1.0 && serial < 2_958_466.0 {
                let days = serial.floor() as u64;
                let base = if days >= 60 {
                    chrono::NaiveDate::from_ymd_opt(1899, 12, 30)
                } else {
                    chrono::NaiveDate::from_ymd_opt(1899, 12, 31)
                };
                if let Some(d) = base.and_then(|b| b.checked_add_days(chrono::Days::new(days))) {
                    use chrono::Datelike;
                    return format!("{:02}/{:02}/{:04}", d.day(), d.month(), d.year());
                }
            }
            serial.to_string()
        }
        Data::DateTimeIso(s) | Data::DurationIso(s) => s.clone(),
        Data::Error(e) => format!("{:?}", e),
    }
}

/// Fold Vietnamese text to lowercase ASCII for fuzzy matching and normalization.
pub fn fold_vietnamese(input: &str) -> String {
    let nfc: String = input.nfc().collect();
    let replaced = nfc.replace('đ', "d").replace('Đ', "d");
    let decomp: String = replaced
        .nfd()
        .filter(|c| !unicode_normalization::char::is_combining_mark(*c))
        .collect();
    normalize_whitespace(&decomp).to_lowercase()
}

/// Normalize a positive integer land sheet/parcel identifier (matches `tools/land_identifier.py`).
pub fn normalize_land_identifier(value: &str) -> String {
    let text = normalize_whitespace(value);
    if text.is_empty() {
        return String::new();
    }
    static RE_POS_INT: OnceLock<Regex> = OnceLock::new();
    let re = RE_POS_INT.get_or_init(|| Regex::new(r"^[0-9]+(?:\.0+)?$").unwrap());
    if re.is_match(&text) {
        let int_part = text.split('.').next().unwrap_or("");
        if let Ok(num) = int_part.parse::<u64>() {
            if num > 0 && num <= i32::MAX as u64 {
                return num.to_string();
            }
        }
    }
    String::new()
}

pub fn excel_identifier(value: &str) -> String {
    let text = normalize_whitespace(value);
    if is_blank_str(&text) {
        return String::new();
    }
    static RE_DOT_ZERO: OnceLock<Regex> = OnceLock::new();
    let re = RE_DOT_ZERO.get_or_init(|| Regex::new(r"^[+-]?\d+\.0+$").unwrap());
    if re.is_match(&text) {
        return text.split('.').next().unwrap_or("").to_string();
    }
    text
}

pub fn normalize_cccd(value: &str) -> (String, bool) {
    let text = excel_identifier(value).replace(' ', "");
    if text.is_empty() {
        return (String::new(), false);
    }
    let valid = (text.len() == 9 || text.len() == 12) && text.bytes().all(|b| b.is_ascii_digit());
    (text, valid)
}

pub fn infer_gender_from_cccd(cccd: &str) -> &'static str {
    if cccd.len() == 12 && cccd.bytes().all(|b| b.is_ascii_digit()) {
        match cccd.as_bytes()[3] {
            b'0' | b'2' | b'4' | b'6' | b'8' => "Nam",
            b'1' | b'3' | b'5' | b'7' | b'9' => "Nữ",
            _ => "",
        }
    } else {
        ""
    }
}

pub fn is_summary_label(value: &str) -> bool {
    let text = normalize_whitespace(value).nfc().collect::<String>().to_lowercase();
    let re_unit = Regex::new(r"\s*\(\s*m[2²]\s*\)\s*$").unwrap();
    let no_unit = re_unit.replace(&text, "");
    let re_punct = Regex::new(r"[.:;,\-–—_=]+").unwrap();
    let cleaned = normalize_whitespace(&re_punct.replace_all(&no_unit, " "));
    matches!(
        cleaned.as_str(),
        "tổng"
            | "tổng cộng"
            | "tổng diện tích"
            | "tổng dt"
            | "tổng d t"
            | "cộng diện tích"
            | "cộng dt"
            | "tong"
            | "tong cong"
            | "tong dien tich"
            | "tong dt"
            | "tong d t"
            | "cong dien tich"
            | "cong dt"
    )
}

pub fn sanitize_windows_filename(name: &str) -> String {
    let invalid = ['\\', '/', ':', '*', '?', '"', '<', '>', '|'];
    let mut cleaned: String = name
        .chars()
        .map(|c| if invalid.contains(&c) || c.is_control() { '_' } else { c })
        .collect();
    cleaned = cleaned.trim_matches(&[' ', '.'][..]).to_string();
    if cleaned.is_empty() || cleaned == "." || cleaned == ".." {
        return "file".to_string();
    }
    let upper = cleaned.to_ascii_uppercase();
    let stem_upper = upper.split('.').next().unwrap_or("");
    const RESERVED: &[&str] = &[
        "CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
        "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
    ];
    if RESERVED.contains(&stem_upper) {
        cleaned = format!("_{}", cleaned);
    }
    if cleaned.chars().count() > 200 {
        cleaned = cleaned.chars().take(200).collect();
        cleaned = cleaned.trim_end_matches(&[' ', '.'][..]).to_string();
    }
    if cleaned.is_empty() {
        "file".to_string()
    } else {
        cleaned
    }
}

pub fn list_excel_sheets(path: &Path) -> Result<Vec<String>, String> {
    let wb = open_workbook_auto(path).map_err(|e| format!("Không đọc được file Excel: {}", e))?;
    Ok(wb.sheet_names().to_vec())
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct HeaderColumn {
    pub letter: String,
    pub index: usize,
    pub label: String,
}

/// Extract headers (supporting optional 2-level merged header rows as in `vbdlis_validation/service.py`).
pub fn read_excel_headers(
    path: &Path,
    sheet: &str,
    header_row: usize,
    header_row_2: Option<usize>,
) -> Result<Vec<HeaderColumn>, String> {
    if header_row == 0 {
        return Err("Dòng tiêu đề phải >= 1.".to_string());
    }
    if let Some(r2) = header_row_2 {
        if r2 <= header_row {
            return Err("Dòng tiêu đề tầng 2 phải nằm sau tầng 1.".to_string());
        }
    }

    let mut wb = open_workbook_auto(path).map_err(|e| format!("Không mở được Excel: {}", e))?;
    let range: Range<Data> = wb
        .worksheet_range(sheet)
        .map_err(|e| format!("Không đọc được sheet '{}': {}", sheet, e))?;

    let Some((end_r, end_c)) = range.end() else {
        return Err("Sheet không có dữ liệu.".to_string());
    };
    let row_count = end_r as usize + 1;
    let col_count = end_c as usize + 1;
    if header_row > row_count {
        return Err("Dòng tiêu đề tầng 1 nằm ngoài vùng dữ liệu của sheet.".to_string());
    }
    if let Some(r2) = header_row_2 {
        if r2 > row_count {
            return Err("Dòng tiêu đề tầng 2 nằm ngoài vùng dữ liệu của sheet.".to_string());
        }
    }

    // Attempt to read merged regions from raw XLSX if available so 2-level merged headers match openpyxl
    let merges = read_xlsx_merged_ranges(path, sheet).unwrap_or_default();

    let mut out = Vec::with_capacity(col_count);
    for col_idx in 1..=col_count {
        let mut top = range
            .get_value(((header_row - 1) as u32, (col_idx - 1) as u32))
            .map(cell_to_string)
            .map(|s| normalize_whitespace(&s))
            .unwrap_or_default();
        if top.is_empty() {
            for m in &merges {
                if m.min_row <= header_row && header_row <= m.max_row && m.min_col <= col_idx && col_idx <= m.max_col {
                    top = range
                        .get_value(((m.min_row - 1) as u32, (m.min_col - 1) as u32))
                        .map(cell_to_string)
                        .map(|s| normalize_whitespace(&s))
                        .unwrap_or_default();
                    break;
                }
            }
        }
        let label = if let Some(r2) = header_row_2 {
            let bottom = range
                .get_value(((r2 - 1) as u32, (col_idx - 1) as u32))
                .map(cell_to_string)
                .map(|s| normalize_whitespace(&s))
                .unwrap_or_default();
            [top, bottom]
                .into_iter()
                .filter(|s| !s.is_empty())
                .collect::<Vec<_>>()
                .join(" — ")
        } else {
            top
        };
        out.push(HeaderColumn {
            letter: index_to_col_letter(col_idx),
            index: col_idx,
            label,
        });
    }
    Ok(out)
}

#[derive(Debug, Clone)]
pub struct MergedSpan {
    pub min_row: usize,
    pub max_row: usize,
    pub min_col: usize,
    pub max_col: usize,
}

fn parse_cell_ref(r: &str) -> Option<(usize, usize)> {
    let split_idx = r.find(|c: char| c.is_ascii_digit())?;
    let col = col_letter_to_index(&r[..split_idx]).ok()?;
    let row = r[split_idx..].parse::<usize>().ok()?;
    Some((row, col))
}

pub fn read_xlsx_merged_ranges(path: &Path, sheet_name: &str) -> Option<Vec<MergedSpan>> {
    let book = umya_spreadsheet::reader::xlsx::read(path).ok()?;
    let ws = book.get_sheet_by_name(sheet_name)?;
    let mut spans = Vec::new();
    for m in ws.get_merge_cells() {
        let range_str = m.get_range();
        let parts: Vec<&str> = range_str.split(':').collect();
        if parts.len() == 2 {
            if let (Some((r1, c1)), Some((r2, c2))) = (parse_cell_ref(parts[0]), parse_cell_ref(parts[1])) {
                spans.push(MergedSpan {
                    min_row: r1.min(r2),
                    max_row: r1.max(r2),
                    min_col: c1.min(c2),
                    max_col: c1.max(c2),
                });
            }
        }
    }
    Some(spans)
}

pub fn read_excel_rows(
    path: &Path,
    sheet: &str,
    start_row: usize,
) -> Result<Vec<(usize, HashMap<String, String>)>, String> {
    let mut wb = open_workbook_auto(path).map_err(|e| format!("Không mở được Excel: {}", e))?;
    let range = wb
        .worksheet_range(sheet)
        .map_err(|e| format!("Không đọc được sheet '{}': {}", sheet, e))?;
    let formulas = wb.worksheet_formula(sheet).ok();
    let formatted = if matches!(path.extension().and_then(|s| s.to_str()), Some("xlsx" | "xlsm")) {
        umya_spreadsheet::reader::xlsx::read(path).ok()
    } else { None };
    let formatted_sheet = formatted.as_ref().and_then(|book| book.get_sheet_by_name(sheet));
    let Some((end_r, end_c)) = range.end() else {
        return Ok(Vec::new());
    };
    let row_count = end_r as usize + 1;
    let col_count = end_c as usize + 1;
    let mut rows = Vec::new();
    let mut resolved: HashMap<(usize, usize), String> = HashMap::new();
    let literal = Regex::new(r"^([0-9]+(?:[.,][0-9]+)?)\s*-\s*([0-9]+(?:[.,][0-9]+)?)$").unwrap();
    let quoted = Regex::new(r#"^"(?:[^"]|"")*"$"#).unwrap();
    let running_max = Regex::new(r"(?i)^MAX\(\$?([A-Z]+)\$?([0-9]+):\$?([A-Z]+)\$?([0-9]+)\)\+1$").unwrap();
    for r in 1..=row_count {
        let mut map = HashMap::new();
        let mut nonblank = false;
        for c in 1..=col_count {
            let mut val = range
                .get_value(((r - 1) as u32, (c - 1) as u32))
                .map(cell_to_string)
                .unwrap_or_default();
            if matches!(range.get_value(((r - 1) as u32, (c - 1) as u32)), Some(Data::Int(_) | Data::Float(_))) {
                if let Some(format) = formatted_sheet.and_then(|s| s.get_cell((c as u32, r as u32)))
                    .and_then(|cell| cell.get_style().get_number_format()) {
                    let code = format.get_format_code();
                    if !code.is_empty() && code.bytes().all(|b| b == b'0') && val.bytes().all(|b| b.is_ascii_digit()) && val.len() < code.len() {
                        val = format!("{:0>width$}", val, width = code.len());
                    }
                }
            }
            if val.is_empty() {
                if let Some(formula) = formulas.as_ref().and_then(|f| f.get_value(((r - 1) as u32, (c - 1) as u32))).filter(|f| !f.is_empty()) {
                    let formula = formula.trim().trim_start_matches('=');
                    let compact = formula.split_whitespace().collect::<String>();
                    let evaluated = if quoted.is_match(formula) {
                        Some(formula[1..formula.len() - 1].replace("\"\"", "\""))
                    } else if let Some(parts) = literal.captures(formula) {
                        let left = parts[1].replace(',', ".").parse::<f64>().ok();
                        let right = parts[2].replace(',', ".").parse::<f64>().ok();
                        left.zip(right).map(|(a,b)| (a-b).to_string())
                    } else if let Some(parts) = running_max.captures(&compact) {
                        let first = parts[2].parse::<usize>().unwrap_or(0);
                        let last = parts[4].parse::<usize>().unwrap_or(0);
                        let col = col_letter_to_index(&parts[1]).unwrap_or(0);
                        if parts[1].eq_ignore_ascii_case(&parts[3]) && col == c && first > 0 && last == r - 1 && first <= last {
                            let mut maximum = 0u64;
                            let mut valid = true;
                            for prior in first..=last {
                                if let Some(text) = resolved.get(&(prior, c)).filter(|s| !s.trim().is_empty()) {
                                    if let Ok(n) = text.parse::<u64>() { maximum = maximum.max(n); } else { valid = false; }
                                }
                            }
                            valid.then(|| (maximum + 1).to_string())
                        } else { None }
                    } else { None };
                    val = evaluated.unwrap_or_else(|| format!("#FORMULA_UNCACHED:{}{}", index_to_col_letter(c), r));
                }
            }
            if !val.trim().is_empty() {
                nonblank = true;
            }
            resolved.insert((r, c), val.clone());
            map.insert(index_to_col_letter(c), val);
        }
        if nonblank && r >= start_row.max(1) {
            rows.push((r, map));
        }
    }
    Ok(rows)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn uncached_formulas_are_resolved_only_for_supported_literals_and_running_max() {
        let dir = tempfile::tempdir().unwrap();
        let source = dir.path().join("formulas.xlsx");
        let mut book = umya_spreadsheet::new_file();
        let sheet = book.get_sheet_mut(&0).unwrap();
        sheet.get_cell_mut("A2").set_value_number(1);
        sheet.get_cell_mut("B2").set_value_number(30146001188f64);
        sheet.get_style_mut("B2").get_number_format_mut().set_format_code("000000000000");
        sheet.get_cell_mut("C2").set_formula("100-20");
        sheet.get_cell_mut("A3").set_formula("MAX($A$2:A2)+1");
        sheet.get_cell_mut("B3").set_formula("\"Nguyễn Văn A\"");
        sheet.get_cell_mut("C3").set_formula("SUM(1,2)");
        umya_spreadsheet::writer::xlsx::write(&book, &source).unwrap();
        let rows = read_excel_rows(&source, "Sheet1", 2).unwrap();
        assert_eq!(rows[0].1["B"], "030146001188");
        assert_eq!(rows[0].1["C"], "80");
        assert_eq!(rows[1].1["A"], "2");
        assert_eq!(rows[1].1["B"], "Nguyễn Văn A");
        assert!(rows[1].1["C"].starts_with("#FORMULA_UNCACHED"));
    }

    #[test]
    fn test_land_identifier_and_cccd() {
        assert_eq!(normalize_land_identifier("10.0"), "10");
        assert_eq!(normalize_land_identifier("00300"), "300");
        assert_eq!(normalize_land_identifier("10A"), "");
        assert_eq!(normalize_land_identifier("0"), "");

        assert_eq!(infer_gender_from_cccd("031080001234"), "Nam");
        assert_eq!(infer_gender_from_cccd("031180001234"), "Nữ");
        assert!(is_summary_label("TỔNG DT"));
        assert!(!is_summary_label("Nguyễn Tổng"));
        assert!(col_letter_to_index("XFD").is_ok());
        assert!(col_letter_to_index("XFE").is_err());
        assert!(col_letter_to_index("AAAAAAAAAAAAAAAA").is_err());
        assert_eq!(sanitize_windows_filename("CON"), "_CON");
        assert_eq!(sanitize_windows_filename(".."), "file");
        let dt = calamine::ExcelDateTime::new(45884.0, calamine::ExcelDateTimeType::DateTime, false);
        assert_eq!(cell_to_string(&Data::DateTime(dt)), "15/08/2025");
    }
}
