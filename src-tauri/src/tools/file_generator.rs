use crate::security::{atomic_write, ensure_within_base, safe_existing_path, safe_output_path};
use crate::tools::land_id::{
    excel_identifier, fold_vietnamese, is_summary_label, normalize_land_identifier, normalize_whitespace,
    read_excel_rows, sanitize_windows_filename,
};
use rayon::prelude::*;
use regex::Regex;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::fs;
use std::path::Path;
use walkdir::WalkDir;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FileGeneratorConfig {
    pub excel_path: String,
    pub sheet_name: String,
    pub header_row: usize,
    #[serde(default)]
    pub header_row_2: Option<usize>,
    pub stt_column: String,
    pub name_column: String,
    pub sheet_column: String,
    pub parcel_column: String,
    pub source_dir: String,
    pub output_dir: String,
    pub recursive: bool,
    pub prefix: String,
    pub ma_dvhc: String,
    pub suffix: String,
    pub filename_template: String,
    pub overwrite: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PlannedFileAction {
    pub id: usize,
    pub source_path: String,
    pub source_name: String,
    pub matched_person: String,
    pub stt: String,
    pub sheet: String,
    pub parcel: String,
    pub target_name: String,
    pub target_path: String,
    pub status: String,
    pub issue: String,
    pub selected: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FilePlanPreview {
    pub actions: Vec<PlannedFileAction>,
    pub ready_count: usize,
    pub conflict_count: usize,
    pub unmatched_count: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FileExecutionSummary {
    pub total: usize,
    pub success: usize,
    pub skipped: usize,
    pub errors: Vec<String>,
    pub output_dir: String,
}

#[derive(Debug, Clone)]
struct PersonParcel {
    stt: String,
    ho_ten: String,
    normalized_name: String,
    parcels: Vec<(String, String)>,
    data_issues: Vec<String>,
}

fn normalize_stt_key(stt: &str) -> String {
    let trimmed = stt.trim();
    if trimmed.is_empty() {
        return String::new();
    }
    if trimmed.bytes().all(|b| b.is_ascii_digit()) {
        let stripped = trimmed.trim_start_matches('0');
        return if stripped.is_empty() { "0".to_string() } else { stripped.to_string() };
    }
    trimmed.to_ascii_lowercase()
}

fn parse_filename_person_and_stt(stem: &str) -> (String, String) {
    let re_leading = Regex::new(r"^(\d+)[\s._-]+(.+)$").unwrap();
    let re_trailing_scan = Regex::new(r"(?:[\s._-]+\d{2,})+$").unwrap();
    let re_parens = Regex::new(r"\s*\([^)]*\)\s*").unwrap();
    let mut cleaned = stem.to_string();
    for suf in [".signed", ".ldsigned", ".lsigned"] {
        if let Some(s) = cleaned.strip_suffix(suf) {
            cleaned = s.to_string();
        }
    }
    let (stt, raw_name) = if let Some(caps) = re_leading.captures(cleaned.trim()) {
        (
            caps.get(1).map(|m| m.as_str()).unwrap_or("").to_string(),
            caps.get(2).map(|m| m.as_str()).unwrap_or("").to_string(),
        )
    } else {
        (String::new(), cleaned)
    };
    let no_parens = re_parens.replace_all(&raw_name, " ");
    let no_scan = re_trailing_scan.replace(&no_parens, "");
    (stt, fold_vietnamese(&no_scan))
}

fn jaro_winkler_sim(a: &str, b: &str) -> f64 {
    if a == b {
        return 1.0;
    }
    let a_chars: Vec<char> = a.chars().collect();
    let b_chars: Vec<char> = b.chars().collect();
    if a_chars.is_empty() || b_chars.is_empty() {
        return 0.0;
    }
    let max_dist = (a_chars.len().max(b_chars.len()) / 2).saturating_sub(1);
    let mut a_match = vec![false; a_chars.len()];
    let mut b_match = vec![false; b_chars.len()];
    let mut matches = 0usize;
    for i in 0..a_chars.len() {
        let start = i.saturating_sub(max_dist);
        let end = (i + max_dist + 1).min(b_chars.len());
        for j in start..end {
            if !b_match[j] && a_chars[i] == b_chars[j] {
                a_match[i] = true;
                b_match[j] = true;
                matches += 1;
                break;
            }
        }
    }
    if matches == 0 {
        return 0.0;
    }
    let mut t = 0usize;
    let mut k = 0usize;
    for i in 0..a_chars.len() {
        if !a_match[i] {
            continue;
        }
        while !b_match[k] {
            k += 1;
        }
        if a_chars[i] != b_chars[k] {
            t += 1;
        }
        k += 1;
    }
    let m = matches as f64;
    let jaro = (m / a_chars.len() as f64 + m / b_chars.len() as f64 + (m - (t as f64) / 2.0) / m) / 3.0;
    let prefix = a_chars
        .iter()
        .zip(b_chars.iter())
        .take(4)
        .take_while(|(x, y)| x == y)
        .count() as f64;
    jaro + prefix * 0.1 * (1.0 - jaro)
}

pub fn build_file_plan(cfg: &FileGeneratorConfig) -> Result<FilePlanPreview, String> {
    if (cfg.filename_template.is_empty() || cfg.filename_template.contains("{MA_DVHC}"))
        && (cfg.ma_dvhc.trim().len() != 5 || !cfg.ma_dvhc.trim().bytes().all(|b| b.is_ascii_digit())) {
        return Err("Mã đơn vị hành chính phải có đúng 5 chữ số.".into());
    }
    if cfg.suffix.trim().is_empty() { return Err("Cần nhập ít nhất một hậu tố tên file.".into()); }
    let excel = safe_existing_path(&cfg.excel_path).map_err(|e| e.to_string())?;
    let src_dir = safe_existing_path(&cfg.source_dir).map_err(|e| e.to_string())?;
    let out_dir = safe_output_path(&cfg.output_dir).map_err(|e| e.to_string())?;

    let rows = read_excel_rows(&excel, &cfg.sheet_name, cfg.header_row_2.unwrap_or(cfg.header_row) + 1)?;
    let stt_col = cfg.stt_column.to_ascii_uppercase();
    let name_col = cfg.name_column.to_ascii_uppercase();
    let sheet_col = cfg.sheet_column.to_ascii_uppercase();
    let parcel_col = cfg.parcel_column.to_ascii_uppercase();

    let mut people_map: HashMap<(String, String), PersonParcel> = HashMap::new();
    let mut current_stt = String::new();
    let mut current_name = String::new();

    for (rnum, map) in rows {
        let name_raw = map.get(&name_col).map(|s| s.as_str()).unwrap_or("");
        let label = fold_vietnamese(name_raw);
        if ["thieu hs", "thieu ho so", "sai dien tich", "khong khop dien tich", "dien tich dat khong khop voi to khai"].contains(&label.as_str()) {
            continue;
        }
        if is_summary_label(name_raw) {
            continue;
        }
        let stt_raw = excel_identifier(map.get(&stt_col).map(|s| s.as_str()).unwrap_or(""));
        if !stt_raw.is_empty() {
            current_stt = stt_raw;
        }
        let name_clean = normalize_whitespace(name_raw);
        if !name_clean.is_empty() {
            current_name = name_clean;
        }
        if current_name.is_empty() {
            continue;
        }
        let sheet = normalize_land_identifier(map.get(&sheet_col).map(|s| s.as_str()).unwrap_or(""));
        let parcel = normalize_land_identifier(map.get(&parcel_col).map(|s| s.as_str()).unwrap_or(""));
        let norm_name = fold_vietnamese(&current_name);
        let key = (norm_name.clone(), current_stt.clone());
        let entry = people_map.entry(key).or_insert_with(|| PersonParcel {
            stt: current_stt.clone(),
            ho_ten: current_name.clone(),
            normalized_name: norm_name,
            parcels: Vec::new(),
            data_issues: Vec::new(),
        });
        if (sheet.is_empty() || parcel.is_empty()) &&
            [map.get(&sheet_col), map.get(&parcel_col)].iter().any(|value| value.is_some_and(|v| !v.trim().is_empty())) {
            entry.data_issues.push(format!("Dòng {}: số tờ/thửa thiếu hoặc không phải số nguyên dương.", rnum));
        }
        if !sheet.is_empty() && !parcel.is_empty() && !entry.parcels.contains(&(sheet.clone(), parcel.clone())) {
            entry.parcels.push((sheet, parcel));
        }
    }

    let mut by_name: HashMap<String, Vec<PersonParcel>> = HashMap::new();
    for p in people_map.into_values() {
        by_name.entry(p.normalized_name.clone()).or_default().push(p);
    }

    let walker = if cfg.recursive {
        WalkDir::new(&src_dir)
    } else {
        WalkDir::new(&src_dir).max_depth(1)
    };

    let mut actions = Vec::new();
    let mut id_counter = 0usize;
    let mut seen_targets: HashMap<String, usize> = HashMap::new();

    for entry in walker.into_iter().filter_map(|e| e.ok()) {
        if !entry.file_type().is_file() {
            continue;
        }
        let fpath = entry.path();
        let fname = fpath.file_name().and_then(|s| s.to_str()).unwrap_or("");
        if fname.starts_with("~$") || fname.starts_with('.') {
            continue;
        }
        let ext = fpath.extension().and_then(|s| s.to_str()).unwrap_or("").to_ascii_lowercase();
        if !matches!(ext.as_str(), "pdf" | "docx" | "doc") {
            continue;
        }
        let stem = fpath.file_stem().and_then(|s| s.to_str()).unwrap_or("");
        let (file_stt, file_norm_name) = parse_filename_person_and_stt(stem);

        let matched = by_name.get(&file_norm_name);
        let person = match matched {
            None => {
                // Fuzzy suggestion
                let mut best: Option<(&str, f64)> = None;
                for cand in by_name.keys() {
                    let sim = jaro_winkler_sim(&file_norm_name, cand);
                    if sim >= 0.85 && best.map(|b| sim > b.1).unwrap_or(true) {
                        best = Some((cand.as_str(), sim));
                    }
                }
                let hint = best
                    .and_then(|(k, _)| by_name.get(k))
                    .and_then(|v| v.first())
                    .map(|p| format!(" Gợi ý gần giống: {} (STT: {}).", p.ho_ten, p.stt))
                    .unwrap_or_default();
                id_counter += 1;
                actions.push(PlannedFileAction {
                    id: id_counter,
                    source_path: fpath.display().to_string(),
                    source_name: fname.to_string(),
                    matched_person: String::new(),
                    stt: file_stt,
                    sheet: String::new(),
                    parcel: String::new(),
                    target_name: String::new(),
                    target_path: String::new(),
                    status: "UNMATCHED".to_string(),
                    issue: format!("Không tìm thấy tên trong Excel.{}", hint),
                    selected: false,
                });
                continue;
            }
            Some(cands) if cands.len() == 1 => &cands[0],
            Some(cands) => {
                let norm_file_stt = normalize_stt_key(&file_stt);
                if let Some(found) = cands
                    .iter()
                    .find(|p| !norm_file_stt.is_empty() && normalize_stt_key(&p.stt) == norm_file_stt)
                {
                    found
                } else {
                    id_counter += 1;
                    actions.push(PlannedFileAction {
                        id: id_counter,
                        source_path: fpath.display().to_string(),
                        source_name: fname.to_string(),
                        matched_person: cands[0].ho_ten.clone(),
                        stt: file_stt,
                        sheet: String::new(),
                        parcel: String::new(),
                        target_name: String::new(),
                        target_path: String::new(),
                        status: "AMBIGUOUS".to_string(),
                        issue: "Tên bị lặp trong Excel và STT không phân biệt được.".to_string(),
                        selected: false,
                    });
                    continue;
                }
            }
        };

        for issue in &person.data_issues {
            id_counter += 1;
            actions.push(PlannedFileAction { id: id_counter, source_path: fpath.display().to_string(),
                source_name: fname.to_string(), matched_person: person.ho_ten.clone(), stt: person.stt.clone(),
                sheet: String::new(), parcel: String::new(), target_name: String::new(), target_path: String::new(),
                status: "INVALID_DATA".into(), issue: issue.clone(), selected: false });
        }
        for (sheet, parcel) in &person.parcels {
          for suffix in cfg.suffix.split([',', ';', '\n']).map(str::trim).filter(|s| !s.is_empty()) {
            id_counter += 1;
            let tpl = if cfg.filename_template.trim().is_empty() {
                "{PREFIX}_{MA_DVHC}_{SO_TO}_{SO_THUA}-{HAU_TO}"
            } else {
                cfg.filename_template.as_str()
            };
            let rendered = tpl
                .replace("{PREFIX}", &cfg.prefix)
                .replace("{MA_DVHC}", &cfg.ma_dvhc)
                .replace("{SO_TO}", sheet)
                .replace("{SO_THUA}", parcel)
                .replace("{HAU_TO}", suffix)
                .replace("{HO_TEN}", &person.ho_ten)
                .replace("{STT}", &person.stt)
                .replace("{SOURCE_NAME}", stem);
            let target_name = format!("{}.{}", sanitize_windows_filename(&rendered), ext);
            let target_path = out_dir.join(&target_name);
            let target_key = target_path.to_string_lossy().to_ascii_lowercase();

            let mut status = "READY".to_string();
            let mut issue = String::new();
            let mut selected = true;

            if let Some(&first_idx) = seen_targets.get(&target_key) {
                status = "CONFLICT".to_string();
                issue = format!("Trùng tên tệp đích với tác vụ trước: {}", target_name);
                selected = false;
                if let Some(prev) = actions.get_mut(first_idx) {
                    prev.status = "CONFLICT".to_string();
                    prev.issue = format!("Trùng tên tệp đích giữa nhiều nguồn: {}", target_name);
                    prev.selected = false;
                }
            } else if target_path.exists() && !cfg.overwrite {
                status = "EXISTS".to_string();
                issue = "File đích đã tồn tại (chưa bật ghi đè).".to_string();
                selected = false;
            } else {
                seen_targets.insert(target_key, actions.len());
            }

            actions.push(PlannedFileAction {
                id: id_counter,
                source_path: fpath.display().to_string(),
                source_name: fname.to_string(),
                matched_person: person.ho_ten.clone(),
                stt: person.stt.clone(),
                sheet: sheet.clone(),
                parcel: parcel.clone(),
                target_name,
                target_path: target_path.display().to_string(),
                status,
                issue,
                selected,
            });
          }
        }
    }

    for action in &mut actions {
        if action.status == "CONFLICT" {
            let conflict_name = format!("{}_{}", action.id, action.target_name);
            action.target_path = out_dir.join("CONFLICT").join(conflict_name).display().to_string();
            action.issue.push_str(" Có thể chọn để sao chép riêng vào thư mục CONFLICT.");
        }
    }
    let ready_count = actions.iter().filter(|a| a.status == "READY").count();
    let conflict_count = actions.iter().filter(|a| matches!(a.status.as_str(), "CONFLICT" | "EXISTS" | "AMBIGUOUS")).count();
    let unmatched_count = actions.iter().filter(|a| a.status == "UNMATCHED").count();

    Ok(FilePlanPreview {
        actions,
        ready_count,
        conflict_count,
        unmatched_count,
    })
}

const MAX_COPY_FILE_BYTES: u64 = 104_857_600; // 100 MB

pub fn execute_file_plan(actions: Vec<PlannedFileAction>, output_dir: &str) -> Result<FileExecutionSummary, String> {
    let out = safe_output_path(output_dir).map_err(|e| e.to_string())?;
    fs::create_dir_all(&out).map_err(|e| e.to_string())?;
    let canon_out = fs::canonicalize(&out).map_err(|e| e.to_string())?;

    let selected: Vec<PlannedFileAction> = actions.into_iter().filter(|a| a.selected && matches!(a.status.as_str(), "READY" | "CONFLICT")).collect();
    let total = selected.len();

    let results: Vec<Result<(), String>> = selected
        .par_iter()
        .map(|act| {
            let src_raw = Path::new(&act.source_path);
            if let Ok(meta) = fs::symlink_metadata(src_raw) {
                if meta.file_type().is_symlink() {
                    return Err(format!("{}: Không cho phép sao chép symlink.", act.source_name));
                }
                if meta.len() > MAX_COPY_FILE_BYTES {
                    return Err(format!("{}: Tệp vượt quá giới hạn 100 MB.", act.source_name));
                }
            }
            let src = safe_existing_path(&act.source_path)
                .map_err(|e| format!("{}: {}", act.source_name, e))?;
            let src_ext = src
                .extension()
                .and_then(|s| s.to_str())
                .unwrap_or("")
                .to_ascii_lowercase();
            if !matches!(src_ext.as_str(), "pdf" | "docx" | "doc") {
                return Err(format!("{}: Chỉ cho phép tệp .pdf, .docx hoặc .doc.", act.source_name));
            }

            let dst_cand = safe_output_path(&act.target_path)
                .map_err(|e| format!("{}: {}", act.target_name, e))?;
            let dst = ensure_within_base(&canon_out, &dst_cand)
                .map_err(|e| format!("{}: {}", act.target_name, e))?;
            let dst_ext = dst
                .extension()
                .and_then(|s| s.to_str())
                .unwrap_or("")
                .to_ascii_lowercase();
            if dst_ext != src_ext {
                return Err(format!("{}: Đuôi tệp đích không khớp tệp nguồn.", act.target_name));
            }

            let bytes = fs::read(&src).map_err(|e| format!("{}: {}", act.source_name, e))?;
            atomic_write(&dst, &bytes).map_err(|e| format!("{}: {}", act.target_name, e))?;
            Ok(())
        })
        .collect();

    let mut success = 0usize;
    let mut errors = Vec::new();
    for res in results {
        match res {
            Ok(()) => success += 1,
            Err(e) => errors.push(e),
        }
    }

    Ok(FileExecutionSummary {
        total,
        success,
        skipped: total.saturating_sub(success + errors.len()),
        errors,
        output_dir: canon_out.display().to_string(),
    })
}

fn csv_escape_field(raw: &str) -> String {
    let safe = crate::security::sanitize_excel_cell(raw);
    if safe.contains([',', '"', '\n', '\r']) {
        format!("\"{}\"", safe.replace('"', "\"\""))
    } else {
        safe
    }
}

pub fn export_file_plan_csv(actions: &[PlannedFileAction], output_path: &str) -> Result<String, String> {
    let out = safe_output_path(output_path).map_err(|e| e.to_string())?;
    let mut lines = Vec::with_capacity(actions.len() + 1);
    lines.push("STT,File nguồn,Chủ hộ khớp,STT hộ,Số tờ,Số thửa,Tên tệp đích,Trạng thái,Chi tiết,Đã chọn".to_string());
    for a in actions {
        let cols = [
            a.id.to_string(),
            a.source_name.clone(),
            a.matched_person.clone(),
            a.stt.clone(),
            a.sheet.clone(),
            a.parcel.clone(),
            a.target_name.clone(),
            a.status.clone(),
            a.issue.clone(),
            if a.selected { "Có" } else { "Không" }.to_string(),
        ];
        lines.push(cols.iter().map(|c| csv_escape_field(c)).collect::<Vec<_>>().join(","));
    }
    let content = format!("\u{feff}{}\r\n", lines.join("\r\n"));
    atomic_write(&out, content.as_bytes()).map_err(|e| e.to_string())?;
    Ok(out.display().to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn two_level_headers_multiple_suffixes_and_conflicts_are_preserved() {
        let dir = tempfile::tempdir().unwrap();
        let source = dir.path().join("source.xlsx");
        let input = dir.path().join("input"); fs::create_dir(&input).unwrap();
        fs::write(input.join("1_Nguyễn Văn A.pdf"), b"first").unwrap();
        fs::write(input.join("1_Nguyễn Văn A (scan).pdf"), b"second").unwrap();
        let mut wb = rust_xlsxwriter::Workbook::new();
        let sheet = wb.add_worksheet();
        for (column, value) in ["STT", "Họ tên", "Số tờ", "Số thửa"].iter().enumerate() {
            sheet.write_string(1, column as u16, *value).unwrap();
        }
        for (column, value) in ["1", "Nguyễn Văn A", "61", "24"].iter().enumerate() {
            sheet.write_string(2, column as u16, *value).unwrap();
        }
        wb.save(&source).unwrap();
        let output = dir.path().join("out");
        let cfg = FileGeneratorConfig { excel_path: source.display().to_string(), sheet_name: "Sheet1".into(),
            header_row: 1, header_row_2: Some(2), stt_column: "A".into(), name_column: "B".into(),
            sheet_column: "C".into(), parcel_column: "D".into(), source_dir: input.display().to_string(),
            output_dir: output.display().to_string(), recursive: false, prefix: "CHUACOGIAY".into(),
            ma_dvhc: "10930".into(), suffix: "DDK,TBXN".into(), filename_template: String::new(), overwrite: false };
        let mut plan = build_file_plan(&cfg).unwrap();
        assert_eq!(plan.conflict_count, 4);
        assert_eq!(plan.ready_count, 0);
        let unique: std::collections::HashSet<_> = plan.actions.iter().map(|a| &a.target_path).collect();
        assert_eq!(unique.len(), 4);
        assert!(plan.actions.iter().all(|a| Path::new(&a.target_path).parent().unwrap().ends_with("CONFLICT")));
        for action in &mut plan.actions { action.selected = true; }
        let result = execute_file_plan(plan.actions, &output.display().to_string()).unwrap();
        assert_eq!(result.success, 4);
        assert_eq!(fs::read_dir(output.join("CONFLICT")).unwrap().count(), 4);
    }

    #[test]
    fn test_copy_smoke() {
        let dir = tempfile::tempdir().unwrap();
        let src = dir.path().join("original.pdf");
        let dst = dir.path().join("copy.pdf");
        let content = b"%PDF-offline-synthetic-test";
        fs::write(&src, content).unwrap();

        let act = PlannedFileAction {
            id: 1,
            source_path: src.display().to_string(),
            source_name: "original.pdf".to_string(),
            matched_person: "Test".to_string(),
            stt: "1".to_string(),
            sheet: "10".to_string(),
            parcel: "300".to_string(),
            target_name: "copy.pdf".to_string(),
            target_path: dst.display().to_string(),
            status: "READY".to_string(),
            issue: String::new(),
            selected: true,
        };
        let summary = execute_file_plan(vec![act], &dir.path().display().to_string()).unwrap();
        assert_eq!(summary.success, 1);
        assert_eq!(fs::read(&dst).unwrap(), content);
    }

    #[test]
    fn test_execute_file_plan_blocks_traversal_and_non_doc_files() {
        let out_dir = tempfile::tempdir().unwrap();
        let outside_dir = tempfile::tempdir().unwrap();
        let src_pdf = out_dir.path().join("ok.pdf");
        let secret_txt = outside_dir.path().join("secret.txt");
        fs::write(&src_pdf, b"%PDF-1.4").unwrap();
        fs::write(&secret_txt, b"secret").unwrap();

        let escape_act = PlannedFileAction {
            id: 1,
            source_path: src_pdf.display().to_string(),
            source_name: "ok.pdf".to_string(),
            matched_person: "Test".to_string(),
            stt: "1".to_string(),
            sheet: "1".to_string(),
            parcel: "1".to_string(),
            target_name: "escaped.pdf".to_string(),
            target_path: outside_dir.path().join("escaped.pdf").display().to_string(),
            status: "READY".to_string(),
            issue: String::new(),
            selected: true,
        };
        let non_doc_act = PlannedFileAction {
            id: 2,
            source_path: secret_txt.display().to_string(),
            source_name: "secret.txt".to_string(),
            matched_person: "Test".to_string(),
            stt: "1".to_string(),
            sheet: "1".to_string(),
            parcel: "1".to_string(),
            target_name: "secret.txt".to_string(),
            target_path: out_dir.path().join("secret.txt").display().to_string(),
            status: "READY".to_string(),
            issue: String::new(),
            selected: true,
        };
        let summary = execute_file_plan(vec![escape_act, non_doc_act], &out_dir.path().display().to_string()).unwrap();
        assert_eq!(summary.success, 0);
        assert_eq!(summary.errors.len(), 2);
        assert!(!outside_dir.path().join("escaped.pdf").exists());
        assert!(!out_dir.path().join("secret.txt").exists());
    }

    #[test]
    fn test_filename_parsing_stt_normalization_ambiguous_and_conflicts() {
        // Scan-filename extraction variants from hpnet_file_generator/tests/test_core.py
        let cases = [
            ("1.Nguyễn Thị Hảo_0001", "1", "nguyen thi hao"),
            ("10. Nguyễn Thị Ngọt_0001", "10", "nguyen thi ngot"),
            ("102 Lê Văn Thuận_0001", "102", "le van thuan"),
            ("110 Lê Văn Thời 0001", "110", "le van thoi"),
            ("Nguyễn Văn A", "", "nguyen van a"),
            ("Nguyễn Văn A_0001_002", "", "nguyen van a"),
            ("Nguyễn Văn A (Người đại diện)", "", "nguyen van a"),
            ("001 - Trần B", "001", "tran b"),
        ];
        for (stem, exp_stt, exp_name) in cases {
            let (stt, name) = parse_filename_person_and_stt(stem);
            assert_eq!(stt, exp_stt, "stt mismatch for {}", stem);
            assert_eq!(name, exp_name, "name mismatch for {}", stem);
        }

        // End-to-end plan: unique name ignores STT drift, duplicate name uses normalized STT (001 == 1),
        // duplicate name without STT is AMBIGUOUS, colliding target marks all colliding actions as CONFLICT
        let dir = tempfile::tempdir().unwrap();
        let xlsx = dir.path().join("people.xlsx");
        let mut wb = rust_xlsxwriter::Workbook::new();
        let ws = wb.add_worksheet();
        let _ = ws.set_name("Data");
        for (c, h) in ["STT", "Họ tên", "Số tờ", "Số thửa"].iter().enumerate() {
            ws.write_string(0, c as u16, *h).unwrap();
        }
        // Unique name with STT 2 in Excel, file has STT 1 (drift allowed)
        ws.write_number(1, 0, 2).unwrap();
        ws.write_string(1, 1, "Nguyễn Thị Hảo").unwrap();
        ws.write_number(1, 2, 70).unwrap();
        ws.write_number(1, 3, 300).unwrap();
        // Duplicate name "Trần B" with STT 1 and STT 2
        ws.write_number(2, 0, 1).unwrap();
        ws.write_string(2, 1, "Trần B").unwrap();
        ws.write_number(2, 2, 70).unwrap();
        ws.write_number(2, 3, 301).unwrap();
        ws.write_number(3, 0, 2).unwrap();
        ws.write_string(3, 1, "Trần B").unwrap();
        ws.write_number(3, 2, 70).unwrap();
        ws.write_number(3, 3, 302).unwrap();
        // Two different owners claiming identical parcel 80/400 -> CONFLICT on both
        ws.write_number(4, 0, 10).unwrap();
        ws.write_string(4, 1, "Lê C").unwrap();
        ws.write_number(4, 2, 80).unwrap();
        ws.write_number(4, 3, 400).unwrap();
        ws.write_number(5, 0, 11).unwrap();
        ws.write_string(5, 1, "Phạm D").unwrap();
        ws.write_number(5, 2, 80).unwrap();
        ws.write_number(5, 3, 400).unwrap();
        wb.save(&xlsx).unwrap();

        let src_dir = dir.path().join("src");
        let out_dir = dir.path().join("out");
        fs::create_dir_all(&src_dir).unwrap();
        for f in [
            "1.Nguyễn Thị Hảo_0001.pdf",
            "001 - Trần B.pdf",
            "Trần B.pdf",
            "Lê C.pdf",
            "Phạm D.pdf",
        ] {
            fs::write(src_dir.join(f), b"%PDF-1.4").unwrap();
        }

        let plan = build_file_plan(&FileGeneratorConfig {
            excel_path: xlsx.display().to_string(),
            sheet_name: "Data".into(),
            header_row: 1,
            header_row_2: None,
            stt_column: "A".into(),
            name_column: "B".into(),
            sheet_column: "C".into(),
            parcel_column: "D".into(),
            source_dir: src_dir.display().to_string(),
            output_dir: out_dir.display().to_string(),
            recursive: false,
            prefix: "CHUACOGIAY".into(),
            ma_dvhc: "10930".into(),
            suffix: "DDK".into(),
            filename_template: "{PREFIX}_{MA_DVHC}_{SO_TO}_{SO_THUA}-{HAU_TO}".into(),
            overwrite: false,
        })
        .unwrap();

        let by_src: HashMap<&str, &PlannedFileAction> = plan.actions.iter().map(|a| (a.source_name.as_str(), a)).collect();
        assert_eq!(by_src["1.Nguyễn Thị Hảo_0001.pdf"].status, "READY");
        assert_eq!(by_src["1.Nguyễn Thị Hảo_0001.pdf"].target_name, "CHUACOGIAY_10930_70_300-DDK.pdf");
        assert_eq!(by_src["001 - Trần B.pdf"].status, "READY");
        assert_eq!(by_src["001 - Trần B.pdf"].target_name, "CHUACOGIAY_10930_70_301-DDK.pdf");
        assert_eq!(by_src["Trần B.pdf"].status, "AMBIGUOUS");
        assert_eq!(by_src["Lê C.pdf"].status, "CONFLICT");
        assert_eq!(by_src["Phạm D.pdf"].status, "CONFLICT");
        assert_eq!(plan.ready_count, 2);
        assert_eq!(plan.conflict_count, 3);
    }
}
