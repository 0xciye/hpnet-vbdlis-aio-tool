use crate::security::{move_to_trash, safe_existing_path, safe_output_path};
use lopdf::Document;
use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};
use walkdir::WalkDir;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PdfCleanScanConfig {
    pub folder_path: String,
    pub recursive: bool,
    pub validate_signatures: bool,
    pub delete_suffix: String,
    pub signed_suffix: String,
    pub target_mode: String, // "all" | "pairs" | "orphan_signed"
    pub use_recycle_bin: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PdfActionPlan {
    pub id: usize,
    pub signed_path: Option<String>,
    pub unsigned_path: Option<String>,
    pub target_path: String,
    pub action: String, // "DELETE_AND_RENAME" | "RENAME_SIGNED" | "SKIP"
    pub status: String, // "READY" | "WARNING" | "SKIPPED" | "COMPLETED" | "ERROR"
    pub message: String,
    pub selected: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PdfCleanScanResult {
    pub plans: Vec<PdfActionPlan>,
    pub ready_count: usize,
    pub warning_count: usize,
    pub skipped_count: usize,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PdfCleanExecResult {
    pub completed: usize,
    pub skipped: usize,
    pub errors: Vec<String>,
}

pub fn parse_pdf_suffixes(raw: &str, default_val: &str) -> Result<Vec<String>, String> {
    let source = if raw.trim().is_empty() { default_val } else { raw };
    let mut out = Vec::new();
    let mut seen = HashSet::new();
    for item in source.replace(';', ",").split(',') {
        let mut suf = item.trim().to_ascii_lowercase();
        if suf.is_empty() {
            continue;
        }
        if !suf.starts_with('.') {
            suf = format!(".{}", suf);
        }
        let canonical = if suf == "." || suf == ".pdf" {
            ".pdf".to_string()
        } else if suf.ends_with(".pdf") {
            suf
        } else {
            format!("{}.pdf", suf)
        };
        if canonical.chars().any(|c| "\\/:*?\"<>|".contains(c)) || canonical.ends_with('.') {
            return Err(format!("Hậu tố không hợp lệ: {}", item));
        }
        if seen.insert(canonical.clone()) {
            out.push(canonical);
        }
    }
    if out.is_empty() {
        return Err(format!("Hãy nhập ít nhất một hậu tố (ví dụ: {})", default_val));
    }
    Ok(out)
}

/// Check if PDF truly contains an embedded signature dictionary with `/FT /Sig` and `/V` + `/ByteRange`.
pub fn has_embedded_pdf_signature(path: &Path) -> bool {
    let Ok(doc) = Document::load(path) else {
        return false;
    };
    for (_id, obj) in &doc.objects {
        if let Ok(dict) = obj.as_dict() {
            let is_sig_type = dict
                .get(b"Type")
                .and_then(|v| v.as_name())
                .map(|n| n == b"Sig")
                .unwrap_or(false);
            let is_sig_field = dict
                .get(b"FT")
                .and_then(|v| v.as_name())
                .map(|n| n == b"Sig")
                .unwrap_or(false)
                && dict.has(b"V");
            if (is_sig_type && dict.has(b"ByteRange") && dict.has(b"Contents")) || is_sig_field {
                return true;
            }
        }
    }
    false
}

fn delete_suffix_for_signed(signed_suf: &str, signed_idx: usize, delete_sufs: &[String]) -> String {
    let signed_stem = signed_suf.strip_suffix(".pdf").unwrap_or(signed_suf);
    let mut sorted = delete_sufs.to_vec();
    sorted.sort_by_key(|s| std::cmp::Reverse(s.len()));
    for ds in sorted {
        let d_stem = ds.strip_suffix(".pdf").unwrap_or(&ds);
        if signed_stem.ends_with(&format!("{}.signed", d_stem)) {
            return ds;
        }
    }
    delete_sufs
        .get(signed_idx)
        .cloned()
        .unwrap_or_else(|| delete_sufs[0].clone())
}

pub fn scan_pdf_cleaner(cfg: &PdfCleanScanConfig) -> Result<PdfCleanScanResult, String> {
    let base = safe_existing_path(&cfg.folder_path).map_err(|e| e.to_string())?;
    let del_sufs = parse_pdf_suffixes(&cfg.delete_suffix, ".pdf")?;
    let sig_sufs = parse_pdf_suffixes(&cfg.signed_suffix, ".signed.pdf")?;
    if sig_sufs.iter().any(|s| s == ".pdf") {
        return Err("Hậu tố file ký phải có phần đứng trước .pdf, ví dụ: .signed.pdf".to_string());
    }
    if !matches!(cfg.target_mode.as_str(), "all" | "pairs" | "orphan_signed") {
        return Err(format!("Mục tiêu xử lý không hợp lệ: {}", cfg.target_mode));
    }

    let mut dirs = vec![base.clone()];
    if cfg.recursive {
        for entry in WalkDir::new(&base).min_depth(1).into_iter().filter_map(|e| e.ok()) {
            if entry.file_type().is_dir() {
                dirs.push(entry.path().to_path_buf());
            }
        }
    }

    let mut ordered_sig: Vec<(usize, String)> = sig_sufs.iter().cloned().enumerate().collect();
    ordered_sig.sort_by_key(|(_, s)| std::cmp::Reverse(s.len()));

    let mut plans = Vec::new();
    let mut id_counter = 0usize;

    for dir in dirs {
        let Ok(rd) = fs::read_dir(&dir) else {
            continue;
        };
        let mut pdfs: Vec<PathBuf> = rd
            .filter_map(|e| e.ok())
            .map(|e| e.path())
            .filter(|p| {
                if !p.is_file() {
                    return false;
                }
                let name = p.file_name().and_then(|s| s.to_str()).unwrap_or("");
                let lower = name.to_ascii_lowercase();
                !name.starts_with("~$")
                    && !lower.ends_with(".tmp")
                    && !lower.ends_with(".crdownload")
                    && !lower.ends_with(".part")
                    && lower.ends_with(".pdf")
            })
            .collect();
        pdfs.sort();

        let all_map: HashMap<String, PathBuf> = pdfs
            .iter()
            .filter_map(|p| {
                p.file_name()
                    .and_then(|s| s.to_str())
                    .map(|n| (n.to_ascii_lowercase(), p.clone()))
            })
            .collect();

        let mut signed_set = HashSet::new();
        let mut matched_unsigned = HashSet::new();

        for pdf in &pdfs {
            let name = pdf.file_name().and_then(|s| s.to_str()).unwrap_or("");
            let lower = name.to_ascii_lowercase();
            let Some((s_idx, matched_suf)) = ordered_sig.iter().find(|(_, s)| lower.ends_with(s.as_str())) else {
                continue;
            };
            signed_set.insert(pdf.clone());
            let base_name = &name[..name.len() - matched_suf.len()];
            let target_name = format!("{}.pdf", base_name);
            let target_path = dir.join(&target_name);
            let del_suf = delete_suffix_for_signed(matched_suf, *s_idx, &del_sufs);
            let delete_name = format!("{}{}", base_name, del_suf);

            if sig_sufs.iter().any(|s| target_name.to_ascii_lowercase().ends_with(s.as_str())) {
                id_counter += 1;
                plans.push(PdfActionPlan {
                    id: id_counter,
                    signed_path: Some(pdf.display().to_string()),
                    unsigned_path: None,
                    target_path: target_path.display().to_string(),
                    action: "SKIP".to_string(),
                    status: "WARNING".to_string(),
                    message: "Tên file có nhiều hậu tố đã cấu hình, cần kiểm tra lại.".to_string(),
                    selected: false,
                });
                continue;
            }

            if cfg.validate_signatures && !has_embedded_pdf_signature(pdf) {
                id_counter += 1;
                plans.push(PdfActionPlan {
                    id: id_counter,
                    signed_path: Some(pdf.display().to_string()),
                    unsigned_path: None,
                    target_path: target_path.display().to_string(),
                    action: "SKIP".to_string(),
                    status: "WARNING".to_string(),
                    message: "File có hậu tố đã ký nhưng không tìm thấy cấu trúc chữ ký số trong PDF.".to_string(),
                    selected: false,
                });
                continue;
            }

            let unsigned = all_map.get(&delete_name.to_ascii_lowercase()).cloned();
            if cfg.target_mode == "pairs" && unsigned.is_none() {
                continue;
            }
            if cfg.target_mode == "orphan_signed" && unsigned.is_some() {
                continue;
            }

            id_counter += 1;
            if let Some(uns) = unsigned {
                matched_unsigned.insert(uns.clone());
                plans.push(PdfActionPlan {
                    id: id_counter,
                    signed_path: Some(pdf.display().to_string()),
                    unsigned_path: Some(uns.display().to_string()),
                    target_path: target_path.display().to_string(),
                    action: "DELETE_AND_RENAME".to_string(),
                    status: "READY".to_string(),
                    message: format!("Thay bản cũ {} bằng bản đã ký.", uns.file_name().unwrap_or_default().to_string_lossy()),
                    selected: true,
                });
            } else {
                plans.push(PdfActionPlan {
                    id: id_counter,
                    signed_path: Some(pdf.display().to_string()),
                    unsigned_path: None,
                    target_path: target_path.display().to_string(),
                    action: "RENAME_SIGNED".to_string(),
                    status: "READY".to_string(),
                    message: "Chuẩn hóa tên file đã ký.".to_string(),
                    selected: true,
                });
            }
        }

        if cfg.target_mode != "orphan_signed" {
            for pdf in &pdfs {
                if signed_set.contains(pdf) || matched_unsigned.contains(pdf) {
                    continue;
                }
                id_counter += 1;
                plans.push(PdfActionPlan {
                    id: id_counter,
                    signed_path: None,
                    unsigned_path: Some(pdf.display().to_string()),
                    target_path: pdf.display().to_string(),
                    action: "SKIP".to_string(),
                    status: "SKIPPED".to_string(),
                    message: "Bỏ qua — không có bản đã ký tương ứng.".to_string(),
                    selected: false,
                });
            }
        }
    }

    let ready_count = plans.iter().filter(|p| p.status == "READY").count();
    let warning_count = plans.iter().filter(|p| p.status == "WARNING").count();
    let skipped_count = plans.iter().filter(|p| p.status == "SKIPPED").count();

    Ok(PdfCleanScanResult {
        plans,
        ready_count,
        warning_count,
        skipped_count,
    })
}

fn ensure_pdf_extension(p: &Path, label: &str) -> Result<(), String> {
    let is_pdf = p
        .extension()
        .and_then(|s| s.to_str())
        .map(|s| s.eq_ignore_ascii_case("pdf"))
        .unwrap_or(false);
    if !is_pdf {
        return Err(format!("{} bắt buộc phải là tệp .pdf: {}", label, p.display()));
    }
    Ok(())
}

fn reject_symlink(p: &Path, label: &str) -> Result<(), String> {
    if let Ok(meta) = fs::symlink_metadata(p) {
        if meta.file_type().is_symlink() {
            return Err(format!("Không cho phép thao tác trên symlink ({}): {}", label, p.display()));
        }
    }
    Ok(())
}

pub fn execute_pdf_cleaner(plans: Vec<PdfActionPlan>, use_recycle_bin: bool) -> PdfCleanExecResult {
    let mut completed = 0usize;
    let mut skipped = 0usize;
    let mut errors = Vec::new();

    for plan in plans {
        if !plan.selected || plan.status != "READY" || plan.action == "SKIP" {
            skipped += 1;
            continue;
        }
        let res: Result<(), String> = (|| {
            let signed_raw = plan.signed_path.as_deref().ok_or("Thiếu đường dẫn file đã ký")?;
            reject_symlink(Path::new(signed_raw), "file đã ký")?;
            let signed = safe_existing_path(signed_raw).map_err(|e| e.to_string())?;
            ensure_pdf_extension(&signed, "File đã ký")?;

            let target = safe_output_path(&plan.target_path).map_err(|e| e.to_string())?;
            ensure_pdf_extension(&target, "File đích")?;
            if signed.parent() != target.parent() {
                return Err("File đích phải nằm cùng thư mục với file đã ký.".to_string());
            }

            if plan.action == "DELETE_AND_RENAME" {
                let unsigned_raw = plan.unsigned_path.as_deref().ok_or("Thiếu file chưa ký")?;
                reject_symlink(Path::new(unsigned_raw), "file chưa ký")?;
                let unsigned = safe_existing_path(unsigned_raw).map_err(|e| e.to_string())?;
                ensure_pdf_extension(&unsigned, "File chưa ký")?;
                if unsigned.parent() != signed.parent() {
                    return Err("File chưa ký phải nằm cùng thư mục với file đã ký.".to_string());
                }
                if unsigned == signed {
                    return Err("File chưa ký và file đã ký không thể trùng nhau.".to_string());
                }

                let staging = target.with_file_name(format!(
                    "{}.signed_replacement",
                    target.file_name().unwrap_or_default().to_string_lossy()
                ));
                if staging.exists() {
                    return Err(format!("File tạm đã tồn tại: {}", staging.display()));
                }
                fs::rename(&signed, &staging).map_err(|e| e.to_string())?;
                let del_res = if use_recycle_bin {
                    move_to_trash(&unsigned)
                } else {
                    fs::remove_file(&unsigned).map_err(|e| e.to_string())
                };
                if let Err(e) = del_res {
                    let _ = fs::rename(&staging, &signed);
                    return Err(e);
                }
                if target.exists() {
                    let _ = fs::rename(&staging, &signed);
                    return Err(format!("File đích đã tồn tại: {}", target.display()));
                }
                fs::rename(&staging, &target).map_err(|e| e.to_string())?;
            } else if plan.action == "RENAME_SIGNED" {
                if target.exists() {
                    return Err(format!("File đích đã tồn tại: {}", target.display()));
                }
                fs::rename(&signed, &target).map_err(|e| e.to_string())?;
            } else {
                return Err(format!("Thao tác không được hỗ trợ: {}", plan.action));
            }
            Ok(())
        })();
        match res {
            Ok(()) => completed += 1,
            Err(e) => errors.push(e),
        }
    }

    PdfCleanExecResult {
        completed,
        skipped,
        errors,
    }
}

fn csv_escape_cell(raw: &str) -> String {
    let safe = crate::security::sanitize_excel_cell(raw);
    if safe.contains([',', '"', '\n', '\r']) {
        format!("\"{}\"", safe.replace('"', "\"\""))
    } else {
        safe
    }
}

pub fn export_pdf_cleaner_csv(plans: &[PdfActionPlan], output_path: &str) -> Result<String, String> {
    let out = safe_output_path(output_path).map_err(|e| e.to_string())?;
    let mut lines = Vec::with_capacity(plans.len() + 1);
    lines.push("Thư mục,File đã ký,File chưa ký,Hành động,Tên sau xử lý,Trạng thái,Chi tiết,Đã chọn".to_string());
    for p in plans {
        let target = Path::new(&p.target_path);
        let folder = target.parent().map(|d| d.display().to_string()).unwrap_or_default();
        let target_name = target.file_name().and_then(|s| s.to_str()).unwrap_or("").to_string();
        let signed_name = p
            .signed_path
            .as_deref()
            .and_then(|s| Path::new(s).file_name().and_then(|n| n.to_str()))
            .unwrap_or("")
            .to_string();
        let unsigned_name = p
            .unsigned_path
            .as_deref()
            .and_then(|s| Path::new(s).file_name().and_then(|n| n.to_str()))
            .unwrap_or("")
            .to_string();
        let cols = [
            folder,
            signed_name,
            unsigned_name,
            p.action.clone(),
            target_name,
            p.status.clone(),
            p.message.clone(),
            if p.selected { "Có" } else { "Không" }.to_string(),
        ];
        lines.push(cols.iter().map(|c| csv_escape_cell(c)).collect::<Vec<_>>().join(","));
    }
    let content = format!("\u{feff}{}\r\n", lines.join("\r\n"));
    crate::security::atomic_write(&out, content.as_bytes()).map_err(|e| e.to_string())?;
    Ok(out.display().to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_fake_signed_pdf_is_blocked() {
        let dir = tempfile::tempdir().unwrap();
        let fake = dir.path().join("sample.signed.pdf");
        fs::write(&fake, b"%PDF-offline-synthetic-test").unwrap();

        let scan = scan_pdf_cleaner(&PdfCleanScanConfig {
            folder_path: dir.path().display().to_string(),
            recursive: false,
            validate_signatures: true,
            delete_suffix: ".pdf".to_string(),
            signed_suffix: ".signed.pdf".to_string(),
            target_mode: "all".to_string(),
            use_recycle_bin: true,
        })
        .unwrap();

        assert_eq!(scan.plans.len(), 1);
        assert_eq!(scan.plans[0].action, "SKIP");
        assert_eq!(scan.plans[0].status, "WARNING");
        let exec = execute_pdf_cleaner(scan.plans, true);
        assert_eq!(exec.completed, 0);
        assert_eq!(exec.skipped, 1);
        assert!(!dir.path().join("sample.pdf").exists());
    }

    #[test]
    fn test_execute_pdf_cleaner_blocks_arbitrary_non_pdf_and_cross_dir_delete() {
        let dir1 = tempfile::tempdir().unwrap();
        let dir2 = tempfile::tempdir().unwrap();
        let secret = dir2.path().join("important.txt");
        let signed = dir1.path().join("a.signed.pdf");
        fs::write(&secret, b"keep-me").unwrap();
        fs::write(&signed, b"%PDF-1.4").unwrap();

        let malicious_plan = PdfActionPlan {
            id: 1,
            signed_path: Some(signed.display().to_string()),
            unsigned_path: Some(secret.display().to_string()),
            target_path: dir1.path().join("a.pdf").display().to_string(),
            action: "DELETE_AND_RENAME".to_string(),
            status: "READY".to_string(),
            message: String::new(),
            selected: true,
        };
        let res = execute_pdf_cleaner(vec![malicious_plan], false);
        assert_eq!(res.completed, 0);
        assert_eq!(res.errors.len(), 1);
        assert!(secret.exists());
    }

    #[test]
    fn test_target_modes_multi_suffixes_and_complex_names() {
        // Suffix parsing validation (mirrors signed_pdf_cleaner/tests/test_core.py)
        assert_eq!(
            parse_pdf_suffixes("signed, .SIGNED.pdf, .ldsigned", ".signed").unwrap(),
            vec![".signed.pdf".to_string(), ".ldsigned.pdf".to_string()]
        );
        assert!(parse_pdf_suffixes("*.signed", ".signed").is_err());

        // Reject plain .pdf as signed suffix
        let dir0 = tempfile::tempdir().unwrap();
        assert!(scan_pdf_cleaner(&PdfCleanScanConfig {
            folder_path: dir0.path().display().to_string(),
            recursive: false,
            validate_signatures: false,
            delete_suffix: ".pdf".into(),
            signed_suffix: ".pdf".into(),
            target_mode: "all".into(),
            use_recycle_bin: false,
        })
        .is_err());

        // target_mode = pairs vs orphan_signed
        let dir1 = tempfile::tempdir().unwrap();
        fs::write(dir1.path().join("A.signed.pdf"), b"SIGNED_ORPHAN").unwrap();
        fs::write(dir1.path().join("B.pdf"), b"UNSIGNED").unwrap();
        fs::write(dir1.path().join("B.signed.pdf"), b"SIGNED_PAIR").unwrap();

        let orphan_scan = scan_pdf_cleaner(&PdfCleanScanConfig {
            folder_path: dir1.path().display().to_string(),
            recursive: false,
            validate_signatures: false,
            delete_suffix: ".pdf".into(),
            signed_suffix: ".signed.pdf".into(),
            target_mode: "orphan_signed".into(),
            use_recycle_bin: false,
        })
        .unwrap();
        assert_eq!(orphan_scan.plans.len(), 1);
        assert_eq!(orphan_scan.plans[0].action, "RENAME_SIGNED");
        assert!(orphan_scan.plans[0].signed_path.as_deref().unwrap().ends_with("A.signed.pdf"));

        let pairs_scan = scan_pdf_cleaner(&PdfCleanScanConfig {
            folder_path: dir1.path().display().to_string(),
            recursive: false,
            validate_signatures: false,
            delete_suffix: ".pdf".into(),
            signed_suffix: ".signed.pdf".into(),
            target_mode: "pairs".into(),
            use_recycle_bin: false,
        })
        .unwrap();
        assert_eq!(pairs_scan.plans.len(), 1);
        assert_eq!(pairs_scan.plans[0].action, "DELETE_AND_RENAME");
        assert!(pairs_scan.plans[0].signed_path.as_deref().unwrap().ends_with("B.signed.pdf"));

        // Multiple compound suffixes (.signed.signed, .ldsigned.signed) + CHUACOGIAY_* names
        let dir2 = tempfile::tempdir().unwrap();
        fs::write(dir2.path().join("A.signed.pdf"), b"OLD_SIGNED").unwrap();
        fs::write(dir2.path().join("A.signed.signed.pdf"), b"NEW_SIGNED").unwrap();
        fs::write(dir2.path().join("B.ldsigned.pdf"), b"OLD_LD").unwrap();
        fs::write(dir2.path().join("B.ldsigned.signed.pdf"), b"NEW_LD").unwrap();
        let multi = scan_pdf_cleaner(&PdfCleanScanConfig {
            folder_path: dir2.path().display().to_string(),
            recursive: false,
            validate_signatures: false,
            delete_suffix: ".signed, .ldsigned".into(),
            signed_suffix: ".signed.signed, .ldsigned.signed".into(),
            target_mode: "all".into(),
            use_recycle_bin: false,
        })
        .unwrap();
        assert_eq!(multi.ready_count, 2);
        let exec = execute_pdf_cleaner(multi.plans, false);
        assert_eq!(exec.completed, 2);
        assert_eq!(fs::read(dir2.path().join("A.pdf")).unwrap(), b"NEW_SIGNED");
        assert_eq!(fs::read(dir2.path().join("B.pdf")).unwrap(), b"NEW_LD");
        assert!(!dir2.path().join("A.signed.signed.pdf").exists());
        assert!(!dir2.path().join("B.ldsigned.signed.pdf").exists());

        // Complex parcel filenames CHUACOGIAY_10930_10_300-TBXN / DDK
        let dir3 = tempfile::tempdir().unwrap();
        let n1 = "CHUACOGIAY_10930_10_300-TBXN";
        let n2 = "CHUACOGIAY_10930_10_300-DDK";
        fs::write(dir3.path().join(format!("{}.pdf", n1)), b"1_UNSIGNED").unwrap();
        fs::write(dir3.path().join(format!("{}.signed.pdf", n1)), b"1_SIGNED").unwrap();
        fs::write(dir3.path().join(format!("{}.pdf", n2)), b"2_UNSIGNED").unwrap();
        fs::write(dir3.path().join(format!("{}.signed.pdf", n2)), b"2_SIGNED").unwrap();
        let complex = scan_pdf_cleaner(&PdfCleanScanConfig {
            folder_path: dir3.path().display().to_string(),
            recursive: false,
            validate_signatures: false,
            delete_suffix: ".pdf".into(),
            signed_suffix: ".signed.pdf".into(),
            target_mode: "all".into(),
            use_recycle_bin: false,
        })
        .unwrap();
        assert_eq!(complex.ready_count, 2);
        let exec3 = execute_pdf_cleaner(complex.plans, false);
        assert_eq!(exec3.completed, 2);
        assert_eq!(fs::read(dir3.path().join(format!("{}.pdf", n1))).unwrap(), b"1_SIGNED");
        assert_eq!(fs::read(dir3.path().join(format!("{}.pdf", n2))).unwrap(), b"2_SIGNED");
    }
}
