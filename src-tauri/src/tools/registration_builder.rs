use crate::security::{atomic_write, ensure_within_base, safe_existing_path, safe_output_path, sanitize_excel_cell};
use crate::tools::docx_engine::{merge_docx_payloads, publish_docx_unique, WordTemplate};
use crate::tools::land_id::{
    fold_vietnamese, is_summary_label, normalize_land_identifier, normalize_whitespace, read_excel_headers,
    read_excel_rows, sanitize_windows_filename,
};
use crate::tools::notice_builder::templates_dir;
use rust_xlsxwriter::{Format, Workbook};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RegistrationTemplateInfo {
    pub template_path: String,
    pub placeholders: Vec<String>,
    pub suggested_mapping: HashMap<String, String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RegistrationColumnMapping {
    pub household_id: String,
    pub full_name: String,
    pub birth_date: String,
    pub identity_number: String,
    pub map_sheet_number: String,
    pub parcel_number_primary: String,
    pub parcel_number_fallback: String,
    pub area: String,
    pub field_name: String,
}

fn default_true() -> bool {
    true
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct RegistrationConfig {
    pub excel_path: String,
    pub sheet_name: String,
    pub header_row: usize,
    pub header_row_2: Option<usize>,
    pub start_row: usize,
    pub end_row: Option<usize>,
    pub template_path: String,
    pub output_dir: String,
    pub filename_pattern: String,
    #[serde(default = "default_true")]
    pub generate_separate: bool,
    pub generate_merged: bool,
    pub merged_filename: String,
    pub columns: RegistrationColumnMapping,
    pub system_to_placeholder: HashMap<String, String>,
    pub custom_values: HashMap<String, String>,
}

impl Default for RegistrationColumnMapping {
    fn default() -> Self {
        Self {
            household_id: String::new(),
            full_name: String::new(),
            birth_date: String::new(),
            identity_number: String::new(),
            map_sheet_number: String::new(),
            parcel_number_primary: String::new(),
            parcel_number_fallback: String::new(),
            area: String::new(),
            field_name: String::new(),
        }
    }
}

impl Default for RegistrationConfig {
    fn default() -> Self {
        Self {
            excel_path: String::new(),
            sheet_name: String::new(),
            header_row: 1,
            header_row_2: None,
            start_row: 2,
            end_row: None,
            template_path: String::new(),
            output_dir: String::new(),
            filename_pattern: "{STT}_{HO_TEN}_To_{SO_TO}_Thua_{SO_THUA}".to_string(),
            generate_separate: true,
            generate_merged: false,
            merged_filename: "don_dang_ky_gop.docx".to_string(),
            columns: RegistrationColumnMapping::default(),
            system_to_placeholder: HashMap::new(),
            custom_values: HashMap::new(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RegistrationRecordPreview {
    pub source_row: usize,
    pub household_id: String,
    pub full_name: String,
    pub birth_date: String,
    pub identity_number: String,
    pub sheet: String,
    pub parcel: String,
    pub area: String,
    pub field_name: String,
    pub valid: bool,
    pub message: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RegistrationGenerateResult {
    pub success: usize,
    pub skipped: usize,
    pub output_dir: String,
    pub log_xlsx: String,
    pub merged_file: String,
    pub files: Vec<String>,
    pub errors: Vec<String>,
}

pub fn default_registration_template(resource_dir: Option<&Path>) -> Result<PathBuf, String> {
    let p = templates_dir(resource_dir).join("Mau_so_21.docx");
    if !p.is_file() {
        return Err(format!("Không tìm thấy mẫu DDK: {}", p.display()));
    }
    Ok(p)
}

pub fn inspect_registration_template(
    template_path: Option<&str>,
    resource_dir: Option<&Path>,
) -> Result<RegistrationTemplateInfo, String> {
    let p = match template_path {
        Some(raw) if !raw.trim().is_empty() => safe_existing_path(raw).map_err(|e| e.to_string())?,
        _ => default_registration_template(resource_dir)?,
    };
    let tpl = WordTemplate::load(&p, &[])?;
    let placeholders: Vec<String> = tpl.tokens.into_iter().collect();
    let aliases: [(&str, &[&str]); 8] = [
        ("HOUSEHOLD_ID", &["stt", "ma ho", "ma chu"]),
        ("FULL_NAME", &["ho ten", "ho ten chu ho", "ten chu ho"]),
        ("BIRTH_DATE", &["ngay sinh", "nam sinh"]),
        ("IDENTITY_NUMBER", &["cccd", "so cccd", "cmnd"]),
        ("MAP_SHEET_NUMBER", &["so to", "to ban do", "map sheet"]),
        ("PARCEL_NUMBER_PRIMARY", &["so thua", "thua"]),
        ("AREA", &["dien tich", "dt", "area"]),
        ("FIELD_NAME", &["xu dong", "dia danh", "vi tri"]),
    ];
    let mut suggested = HashMap::new();
    for (field, names) in aliases {
        for tok in &placeholders {
            let folded = fold_vietnamese(&tok.replace('_', " "));
            if names.iter().any(|a| folded == *a || folded.contains(a)) {
                suggested.insert(field.to_string(), tok.clone());
                break;
            }
        }
    }
    Ok(RegistrationTemplateInfo {
        template_path: p.display().to_string(),
        placeholders,
        suggested_mapping: suggested,
    })
}

pub fn auto_recognize_excel_columns(excel_path: &str, sheet_name: &str, header_row: usize) -> Result<RegistrationColumnMapping, String> {
    auto_recognize_excel_columns_ex(excel_path, sheet_name, header_row, None)
}

pub fn auto_recognize_excel_columns_ex(excel_path: &str, sheet_name: &str, header_row: usize, header_row_2: Option<usize>) -> Result<RegistrationColumnMapping, String> {
    let path = safe_existing_path(excel_path).map_err(|e| e.to_string())?;
    let headers = read_excel_headers(&path, sheet_name, header_row, header_row_2)?;
    let find = |patterns: &[&str], negatives: &[&str], preferred: &[&str]| -> String {
        let mut best = (0, String::new());
        for h in &headers {
            let f = fold_vietnamese(&h.label);
            let mut score = patterns.iter().map(|p| if f == *p { 110 } else if f.contains(p) { 80 } else { 0 }).max().unwrap_or(0);
            if score == 0 { continue; }
            if negatives.iter().any(|word| f.contains(word)) { score -= 100; }
            if preferred.iter().any(|word| f.contains(word)) { score += 30; }
            if score > best.0 {
                best = (score, h.letter.clone());
            }
        }
        best.1
    };
    Ok(RegistrationColumnMapping {
        household_id: find(&["stt", "ma ho", "ma chu"], &[], &[]),
        full_name: find(&["ho ten", "ho va ten", "ten chu ho", "chu su dung"], &["dia chi"], &[]),
        birth_date: find(&["ngay sinh", "nam sinh", "date of birth"], &["ngay cap"], &[]),
        identity_number: find(&["cccd", "cmnd", "so dinh danh", "can cuoc"], &["ngay cap", "noi cap"], &[]),
        map_sheet_number: find(&["to bd", "so to", "to ban do", "map sheet"], &["cu", "thua", "cccd"], &["moi"]),
        parcel_number_primary: find(&["thua bd", "so thua", "parcel"], &["cu"], &["moi"]),
        parcel_number_fallback: find(&["so thua cu", "thua cu", "old parcel"], &[], &[]),
        area: find(&["dien tich", "dt ban do", "area"], &[], &["theo ban do", "dien tich ban do", "moi"]),
        field_name: find(&["xu dong", "dia chi thua", "vi tri", "dia danh", "ten dong"], &[], &[]),
    })
}

pub fn preview_registration_records(cfg: &RegistrationConfig) -> Result<Vec<RegistrationRecordPreview>, String> {
    for col in [&cfg.columns.household_id, &cfg.columns.full_name, &cfg.columns.birth_date,
        &cfg.columns.identity_number, &cfg.columns.map_sheet_number, &cfg.columns.area] {
        crate::tools::land_id::col_letter_to_index(col)?;
    }
    if cfg.columns.parcel_number_primary.is_empty() && cfg.columns.parcel_number_fallback.is_empty() {
        return Err("Chưa chọn cột số thửa chính hoặc dự phòng.".into());
    }
    if cfg.end_row.is_some_and(|end| end > 0 && end < cfg.start_row) {
        return Err("Dòng kết thúc phải lớn hơn hoặc bằng dòng bắt đầu.".into());
    }
    let path = safe_existing_path(&cfg.excel_path).map_err(|e| e.to_string())?;
    let eff_header = cfg.header_row_2.unwrap_or(cfg.header_row).max(1);
    let rows = read_excel_rows(&path, &cfg.sheet_name, cfg.start_row.max(eff_header + 1))?;
    let hh_col = cfg.columns.household_id.to_ascii_uppercase();
    let name_col = cfg.columns.full_name.to_ascii_uppercase();
    let birth_col = cfg.columns.birth_date.to_ascii_uppercase();
    let id_col = cfg.columns.identity_number.to_ascii_uppercase();
    let sheet_col = cfg.columns.map_sheet_number.to_ascii_uppercase();
    let p1_col = cfg.columns.parcel_number_primary.to_ascii_uppercase();
    let p2_col = cfg.columns.parcel_number_fallback.to_ascii_uppercase();
    let area_col = cfg.columns.area.to_ascii_uppercase();
    let field_col = cfg.columns.field_name.to_ascii_uppercase();

    let mut cur_hh = String::new();
    let mut cur_name = String::new();
    let mut cur_birth = String::new();
    let mut cur_id = String::new();
    let mut out = Vec::new();

    for (rnum, map) in rows {
        if cfg.end_row.is_some_and(|end| end > 0 && rnum > end) { break; }
        let name_val = normalize_whitespace(map.get(&name_col).map(|s| s.as_str()).unwrap_or(""));
        if is_summary_label(&name_val) {
            continue;
        }
        let hh_val = normalize_whitespace(map.get(&hh_col).map(|s| s.as_str()).unwrap_or(""));
        if !hh_val.is_empty() {
            cur_hh = hh_val;
            cur_name.clear();
            cur_birth.clear();
            cur_id.clear();
        }
        if !name_val.is_empty() {
            cur_name = name_val;
            cur_birth = normalize_whitespace(map.get(&birth_col).map(|s| s.as_str()).unwrap_or(""));
            cur_id = normalize_whitespace(map.get(&id_col).map(|s| s.as_str()).unwrap_or(""));
        }

        let s_raw = map.get(&sheet_col).map(|s| s.as_str()).unwrap_or("");
        let p_raw = map
            .get(&p1_col)
            .filter(|v| !v.trim().is_empty())
            .or_else(|| map.get(&p2_col))
            .map(|s| s.as_str())
            .unwrap_or("");
        if s_raw.trim().is_empty() && p_raw.trim().is_empty() {
            continue;
        }
        let sheet = normalize_land_identifier(s_raw);
        let parcel = normalize_land_identifier(p_raw);
        let area = normalize_whitespace(map.get(&area_col).map(|s| s.as_str()).unwrap_or(""));
        let field_name = {
            let v = normalize_whitespace(map.get(&field_col).map(|s| s.as_str()).unwrap_or(""));
            if v.is_empty() { ".....".to_string() } else { v }
        };

        let mut errs = Vec::new();
        if cur_hh.is_empty() { errs.push("Không xác định được hộ/STT."); }
        if cur_name.is_empty() {
            errs.push("Thiếu họ tên.");
        }
        if cur_birth.is_empty() { errs.push("Thiếu ngày sinh của chủ hộ."); }
        if cur_id.is_empty() { errs.push("Thiếu số CCCD của chủ hộ."); }
        if !area.replace(',', ".").parse::<f64>().is_ok_and(|a| a.is_finite() && a > 0.0) {
            errs.push("Diện tích phải là số dương.");
        }
        if [&cur_name, &cur_birth, &cur_id, &area, &field_name].iter().any(|v| v.starts_with('#')) {
            errs.push("Ô Excel báo lỗi hoặc công thức chưa có kết quả. Tính lại và lưu file Excel.");
        }
        if sheet.is_empty() {
            errs.push("Số tờ không hợp lệ.");
        }
        if parcel.is_empty() {
            errs.push("Số thửa không hợp lệ.");
        }
        out.push(RegistrationRecordPreview {
            source_row: rnum,
            household_id: cur_hh.clone(),
            full_name: cur_name.clone(),
            birth_date: cur_birth.clone(),
            identity_number: cur_id.clone(),
            sheet: if sheet.is_empty() { s_raw.trim().to_string() } else { sheet },
            parcel: if parcel.is_empty() { p_raw.trim().to_string() } else { parcel },
            area,
            field_name,
            valid: errs.is_empty(),
            message: errs.join(" "),
        });
    }
    Ok(out)
}

pub fn generate_registrations(
    cfg: &RegistrationConfig,
    resource_dir: Option<&Path>,
) -> Result<RegistrationGenerateResult, String> {
    let tpl_path = if cfg.template_path.trim().is_empty() {
        default_registration_template(resource_dir)?
    } else {
        safe_existing_path(&cfg.template_path).map_err(|e| e.to_string())?
    };
    let tpl = WordTemplate::load(&tpl_path, &[])?;
    let out_dir = safe_output_path(&cfg.output_dir).map_err(|e| e.to_string())?;
    fs::create_dir_all(&out_dir).map_err(|e| e.to_string())?;

    let records = preview_registration_records(cfg)?;
    let pattern = if cfg.filename_pattern.trim().is_empty() {
        "{STT}_{HO_TEN}_To_{SO_TO}_Thua_{SO_THUA}"
    } else {
        cfg.filename_pattern.as_str()
    };

    let mut success = 0usize;
    let mut skipped = 0usize;
    let mut files = Vec::new();
    let mut errors = Vec::new();
    let mut log_rows = Vec::new();
    let mut merged_payloads: Vec<Vec<u8>> = Vec::new();
    let do_separate = cfg.generate_separate || !cfg.generate_merged;

    for rec in records {
        if !rec.valid {
            skipped += 1;
            log_rows.push((rec.source_row, rec.full_name, rec.sheet, rec.parcel, String::new(), rec.message));
            continue;
        }
        let mut sys_vals = HashMap::new();
        sys_vals.insert("HOUSEHOLD_ID", rec.household_id.clone());
        sys_vals.insert("FULL_NAME", rec.full_name.clone());
        sys_vals.insert("BIRTH_DATE", rec.birth_date.clone());
        sys_vals.insert("IDENTITY_NUMBER", rec.identity_number.clone());
        sys_vals.insert("MAP_SHEET_NUMBER", rec.sheet.clone());
        sys_vals.insert("PARCEL_NUMBER_PRIMARY", rec.parcel.clone());
        sys_vals.insert("PARCEL_NUMBER_FALLBACK", rec.parcel.clone());
        sys_vals.insert("AREA", rec.area.clone());
        sys_vals.insert("FIELD_NAME", rec.field_name.clone());

        let mut tpl_vals = cfg.custom_values.clone();
        for (sys_key, ph_key) in &cfg.system_to_placeholder {
            if !ph_key.trim().is_empty() {
                if let Some(v) = sys_vals.get(sys_key.as_str()) {
                    tpl_vals.insert(ph_key.clone(), v.clone());
                }
            }
        }
        // Also populate direct Vietnamese aliases if placeholders match them directly
        for (k, v) in [
            ("STT", &rec.household_id),
            ("HO_TEN", &rec.full_name),
            ("NGAY_SINH", &rec.birth_date),
            ("SO_CCCD", &rec.identity_number),
            ("CCCD", &rec.identity_number),
            ("SO_TO", &rec.sheet),
            ("SO_THUA", &rec.parcel),
            ("DIEN_TICH", &rec.area),
            ("XU_DONG", &rec.field_name),
        ] {
            if tpl.tokens.contains(k) && !tpl_vals.contains_key(k) {
                tpl_vals.insert(k.to_string(), v.clone());
            }
        }

        let fname_raw = pattern
            .replace("{STT}", &rec.household_id)
            .replace("{HO_TEN}", &rec.full_name)
            .replace("{SO_TO}", &rec.sheet)
            .replace("{SO_THUA}", &rec.parcel);
        let fname = format!("{}.docx", sanitize_windows_filename(&fname_raw));
        let target = match ensure_within_base(&out_dir, &out_dir.join(&fname)) {
            Ok(p) => p,
            Err(e) => {
                errors.push(format!("{}: {}", fname, e));
                continue;
            }
        };

        match tpl.render(&tpl_vals, None, false) {
            Ok(bytes) => {
                if cfg.generate_merged {
                    merged_payloads.push(bytes.clone());
                }
                if do_separate {
                    match publish_docx_unique(&target, &bytes) {
                        Ok(actual) => files.push(actual.display().to_string()),
                        Err(e) => { errors.push(format!("{}: {}", fname, e)); continue; }
                    }
                }
                success += 1;
                log_rows.push((
                    rec.source_row,
                    rec.full_name,
                    rec.sheet,
                    rec.parcel,
                    if do_separate { Path::new(files.last().unwrap()).file_name().unwrap().to_string_lossy().to_string() } else { "(Trong file gộp)".to_string() },
                    "Thành công".to_string(),
                ));
            }
            Err(e) => {
                errors.push(format!("{}: {}", fname, e));
            }
        }
    }

    let mut merged_file = String::new();
    if cfg.generate_merged && !merged_payloads.is_empty() {
        let raw_merged = if cfg.merged_filename.trim().is_empty() {
            "don_dang_ky_gop.docx"
        } else {
            cfg.merged_filename.trim()
        };
        let mut clean_merged = sanitize_windows_filename(raw_merged);
        if !clean_merged.to_ascii_lowercase().ends_with(".docx") {
            clean_merged.push_str(".docx");
        }
        let merged_target = ensure_within_base(&out_dir, &out_dir.join(&clean_merged))
            .map_err(|e| e.to_string())?;
        let merged_bytes = merge_docx_payloads(&merged_payloads)?;
        merged_file = publish_docx_unique(&merged_target, &merged_bytes)?.display().to_string();
    }

    let log_xlsx = out_dir.join("NhatKy_TaoDDK.xlsx");
    let mut wb = Workbook::new();
    let ws = wb.add_worksheet();
    let _ = ws.set_name("BaoCaoDDK");
    let bold = Format::new().set_bold();
    for (c, h) in ["Dòng", "Họ tên", "Số tờ", "Số thửa", "Tên file", "Kết quả"].iter().enumerate() {
        ws.write_string_with_format(0, c as u16, *h, &bold).map_err(|e| e.to_string())?;
    }
    for (i, (rnum, name, s, p, fnm, msg)) in log_rows.iter().enumerate() {
        let r = (i + 1) as u32;
        ws.write_number(r, 0, *rnum as f64).map_err(|e| e.to_string())?;
        ws.write_string(r, 1, sanitize_excel_cell(name)).map_err(|e| e.to_string())?;
        ws.write_string(r, 2, sanitize_excel_cell(s)).map_err(|e| e.to_string())?;
        ws.write_string(r, 3, sanitize_excel_cell(p)).map_err(|e| e.to_string())?;
        ws.write_string(r, 4, sanitize_excel_cell(fnm)).map_err(|e| e.to_string())?;
        ws.write_string(r, 5, sanitize_excel_cell(msg)).map_err(|e| e.to_string())?;
    }
    let buf = wb.save_to_buffer().map_err(|e| e.to_string())?;
    atomic_write(&log_xlsx, &buf).map_err(|e| e.to_string())?;

    Ok(RegistrationGenerateResult {
        success,
        skipped,
        output_dir: out_dir.display().to_string(),
        log_xlsx: log_xlsx.display().to_string(),
        merged_file,
        files,
        errors,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn new_household_does_not_inherit_previous_identity_and_row_range_is_honored() {
        let dir = tempfile::tempdir().unwrap();
        let source = dir.path().join("source.xlsx");
        let mut book = Workbook::new();
        let sheet = book.add_worksheet();
        for (column, value) in ["1", "Nguyễn Văn A", "01/01/1990", "030065008662", "61", "24", "118"].iter().enumerate() {
            sheet.write_string(1, column as u16, *value).unwrap();
        }
        for (column, value) in [(0, "2"), (1, "Nguyễn Văn B"), (4, "61"), (5, "25"), (6, "100")] {
            sheet.write_string(2, column, value).unwrap();
        }
        book.save(&source).unwrap();
        let mut config = RegistrationConfig { excel_path: source.display().to_string(), sheet_name: "Sheet1".into(),
            columns: RegistrationColumnMapping { household_id: "A".into(), full_name: "B".into(), birth_date: "C".into(),
                identity_number: "D".into(), map_sheet_number: "E".into(), parcel_number_primary: "F".into(), area: "G".into(),
                ..Default::default() }, ..Default::default() };
        let records = preview_registration_records(&config).unwrap();
        assert!(records[0].valid);
        assert!(!records[1].valid);
        assert!(records[1].birth_date.is_empty() && records[1].identity_number.is_empty());
        config.end_row = Some(2);
        assert_eq!(preview_registration_records(&config).unwrap().len(), 1);
        let template = WordTemplate::load(&default_registration_template(None).unwrap(), &[]).unwrap();
        let payload = template.render(&HashMap::new(), None, false).unwrap();
        let target = dir.path().join("one.docx");
        let first = publish_docx_unique(&target, &payload).unwrap();
        let second = publish_docx_unique(&target, &payload).unwrap();
        assert_ne!(first, second);
        assert!(first.is_file() && second.is_file());
    }

    #[test]
    fn test_mau_so_21_placeholders() {
        let info = inspect_registration_template(None, None).unwrap();
        assert!(info.template_path.ends_with("Mau_so_21.docx"));
        assert_eq!(info.placeholders.len(), 11);

        let tpl = WordTemplate::load(Path::new(&info.template_path), &[]).unwrap();
        let mut v1 = HashMap::new();
        v1.insert("HO_TEN".into(), "NGUYỄN VĂN A".into());
        let mut v2 = HashMap::new();
        v2.insert("HO_TEN".into(), "TRẦN THỊ B".into());
        let p1 = tpl.render(&v1, None, false).unwrap();
        let p2 = tpl.render(&v2, None, false).unwrap();
        let merged = merge_docx_payloads(&[p1, p2]).unwrap();
        assert!(merged.len() > 1000);
    }

    #[test]
    fn test_registration_separate_and_merged_generation_with_two_level_headers() {
        let dir = tempfile::tempdir().unwrap();
        let src = dir.path().join("ddk_source.xlsx");
        let mut book = umya_spreadsheet::new_file();
        let ws = book.get_sheet_mut(&0).unwrap();
        ws.set_name("Xóm 4");
        ws.add_merge_cells("A1:A2");
        ws.add_merge_cells("B1:B2");
        ws.add_merge_cells("E1:G1");
        ws.get_cell_mut((1u32, 1u32)).set_value("STT");
        ws.get_cell_mut((2u32, 1u32)).set_value("Họ tên");
        ws.get_cell_mut((3u32, 1u32)).set_value("Ngày sinh");
        ws.get_cell_mut((4u32, 1u32)).set_value("Số CCCD");
        ws.get_cell_mut((5u32, 1u32)).set_value("BĐ địa chính");
        ws.get_cell_mut((5u32, 2u32)).set_value("Số tờ");
        ws.get_cell_mut((6u32, 2u32)).set_value("Số thửa");
        ws.get_cell_mut((7u32, 2u32)).set_value("Diện tích");
        ws.get_cell_mut((8u32, 2u32)).set_value("Xứ đồng");

        ws.get_cell_mut((1u32, 3u32)).set_value("1");
        ws.get_cell_mut((2u32, 3u32)).set_value("Nguyễn Văn A");
        ws.get_cell_mut((3u32, 3u32)).set_value("15/08/1985");
        ws.get_cell_mut((4u32, 3u32)).set_value_string("031080001234");
        ws.get_cell_mut((5u32, 3u32)).set_value("10");
        ws.get_cell_mut((6u32, 3u32)).set_value("300");
        ws.get_cell_mut((7u32, 3u32)).set_value("125.5");
        ws.get_cell_mut((8u32, 3u32)).set_value("Đồng Mới");

        ws.get_cell_mut((5u32, 4u32)).set_value("10");
        ws.get_cell_mut((6u32, 4u32)).set_value("301");
        ws.get_cell_mut((7u32, 4u32)).set_value("200");
        ws.get_cell_mut((8u32, 4u32)).set_value("");
        umya_spreadsheet::writer::xlsx::write(&book, &src).unwrap();

        let out_dir = dir.path().join("ddk_out");
        let mut custom = HashMap::new();
        custom.insert("TEN_XA".into(), "XÃ TÂN HÒA".into());
        custom.insert("XA".into(), "Tân Hòa".into());
        custom.insert("DIA_CHI".into(), "Thôn 1, xã Tân Hòa".into());
        custom.insert("NGAY_THANG".into(), "ngày 31 tháng 08 năm 2026".into());

        let res = generate_registrations(
            &RegistrationConfig {
                excel_path: src.display().to_string(),
                sheet_name: "Xóm 4".into(),
                header_row: 1,
                header_row_2: Some(2),
                start_row: 3,
                end_row: None,
                columns: RegistrationColumnMapping {
                    household_id: "A".into(),
                    full_name: "B".into(),
                    birth_date: "C".into(),
                    identity_number: "D".into(),
                    map_sheet_number: "E".into(),
                    parcel_number_primary: "F".into(),
                    parcel_number_fallback: "".into(),
                    area: "G".into(),
                    field_name: "H".into(),
                },
                template_path: String::new(),
                output_dir: out_dir.display().to_string(),
                filename_pattern: "{STT}_{HO_TEN}_To_{SO_TO}_Thua_{SO_THUA}".into(),
                generate_separate: true,
                generate_merged: true,
                merged_filename: "don_dang_ky_gop.docx".into(),
                custom_values: custom,
                system_to_placeholder: HashMap::new(),
            },
            None,
        )
        .unwrap();

        assert_eq!(res.success, 2);
        assert_eq!(res.skipped, 0);
        assert_eq!(res.files.len(), 2);
        assert!(res.files.iter().all(|f| Path::new(f).is_file()));
        assert!(!res.merged_file.is_empty(), "merged docx should be created");
        assert!(Path::new(&res.merged_file).is_file());
        assert!(Path::new(&res.log_xlsx).is_file());
    }
}
