use regex::Regex;
use std::fs::{self, File};
use std::io::{Read, Write};
use std::path::{Component, Path, PathBuf};
use std::sync::OnceLock;
use thiserror::Error;
use zip::ZipArchive;

#[derive(Debug, Error)]
pub enum SecurityError {
    #[error("Đường dẫn không hợp lệ hoặc vượt ngoài phạm vi cho phép: {0}")]
    InvalidPath(String),
    #[error("File ZIP/OOXML chứa đường dẫn nguy hiểm (Zip-Slip): {0}")]
    ZipSlip(String),
    #[error("File ZIP/OOXML vượt quá giới hạn an toàn (Zip-Bomb): {0}")]
    ZipBomb(String),
    #[error("Nội dung XML chứa thực thể bị cấm (XXE/DTD)")]
    ForbiddenXmlEntity,
    #[error("Lỗi truy cập tệp: {0}")]
    Io(#[from] std::io::Error),
    #[error("Lỗi đọc lưu trữ ZIP: {0}")]
    Zip(#[from] zip::result::ZipError),
}

pub type SecResult<T> = Result<T, SecurityError>;

/// Reject UNC/device paths and NTFS Alternate Data Streams (`:` outside drive prefix).
fn reject_dangerous_path_syntax(trimmed: &str) -> SecResult<()> {
    if trimmed.is_empty() || trimmed.contains('\0') {
        return Err(SecurityError::InvalidPath(trimmed.to_string()));
    }
    if trimmed.starts_with(r"\\") || trimmed.starts_with("//") {
        return Err(SecurityError::InvalidPath(format!(
            "Không cho phép đường dẫn mạng UNC/thiết bị: {}",
            trimmed
        )));
    }
    // Check for NTFS Alternate Data Streams (e.g. `file.txt:hidden`) after optional `C:` prefix.
    let after_drive = if trimmed.len() >= 2
        && trimmed.as_bytes()[0].is_ascii_alphabetic()
        && trimmed.as_bytes()[1] == b':'
    {
        &trimmed[2..]
    } else {
        trimmed
    };
    if after_drive.contains(':') {
        return Err(SecurityError::InvalidPath(format!(
            "Không cho phép Alternate Data Stream trong đường dẫn: {}",
            trimmed
        )));
    }
    Ok(())
}

/// Strip Windows `\\?\<Drive>:\` verbatim prefix returned by `fs::canonicalize` while never touching UNC (`\\?\UNC\...`).
fn strip_windows_verbatim(path: PathBuf) -> PathBuf {
    #[cfg(windows)]
    {
        if let Some(s) = path.to_str() {
            if let Some(rest) = s.strip_prefix(r"\\?\") {
                if rest.len() >= 3
                    && rest.as_bytes()[0].is_ascii_alphabetic()
                    && rest.as_bytes()[1] == b':'
                    && (rest.as_bytes()[2] == b'\\' || rest.as_bytes()[2] == b'/')
                {
                    return PathBuf::from(rest);
                }
            }
        }
    }
    path
}

/// Canonicalize an existing path and reject empty, null-byte, UNC, or ADS paths.
pub fn safe_existing_path(input: &str) -> SecResult<PathBuf> {
    let trimmed = input.trim();
    reject_dangerous_path_syntax(trimmed)?;
    let path = PathBuf::from(trimmed);
    if !path.exists() {
        return Err(SecurityError::InvalidPath(format!("Không tồn tại: {}", trimmed)));
    }
    Ok(strip_windows_verbatim(fs::canonicalize(&path)?))
}

/// Validate a target path (which may not exist yet) without permitting `..` traversal, UNC, or ADS.
pub fn safe_output_path(input: &str) -> SecResult<PathBuf> {
    let trimmed = input.trim();
    reject_dangerous_path_syntax(trimmed)?;
    let p = Path::new(trimmed);
    for comp in p.components() {
        if matches!(comp, Component::ParentDir) {
            return Err(SecurityError::InvalidPath(format!(
                "Không cho phép '..' trong đường dẫn: {}",
                trimmed
            )));
        }
    }
    if let Some(parent) = p.parent() {
        if !parent.as_os_str().is_empty() && parent.exists() {
            let canon_parent = strip_windows_verbatim(fs::canonicalize(parent)?);
            if let Some(name) = p.file_name() {
                return Ok(canon_parent.join(name));
            }
        }
    }
    Ok(p.to_path_buf())
}

/// Ensure `candidate` resides strictly inside `base` (prevents traversal & symlink escape).
pub fn ensure_within_base(base: &Path, candidate: &Path) -> SecResult<PathBuf> {
    let canon_base = strip_windows_verbatim(fs::canonicalize(base)?);
    let canon_cand = if candidate.exists() {
        strip_windows_verbatim(fs::canonicalize(candidate)?)
    } else {
        let mut cur = candidate.to_path_buf();
        let mut tail = Vec::new();
        while !cur.exists() {
            if let Some(name) = cur.file_name() {
                tail.push(name.to_os_string());
                cur.pop();
            } else {
                break;
            }
        }
        let mut resolved = strip_windows_verbatim(fs::canonicalize(&cur)?);
        for part in tail.into_iter().rev() {
            if part == ".." || part == "." {
                return Err(SecurityError::InvalidPath(candidate.display().to_string()));
            }
            resolved.push(part);
        }
        resolved
    };
    if !canon_cand.starts_with(&canon_base) {
        return Err(SecurityError::InvalidPath(format!(
            "{} nằm ngoài {}",
            canon_cand.display(),
            canon_base.display()
        )));
    }
    Ok(canon_cand)
}

/// Mask 12-digit CCCD, 9-digit CMND numbers, and Bearer/Cookie secrets in log lines.
pub fn mask_pii(text: &str) -> String {
    static RE_CCCD: OnceLock<Regex> = OnceLock::new();
    static RE_CMND: OnceLock<Regex> = OnceLock::new();
    static RE_TOKEN: OnceLock<Regex> = OnceLock::new();
    let re_cccd = RE_CCCD.get_or_init(|| Regex::new(r"\b(\d{4})(\d{4})(\d{4})\b").expect("valid regex"));
    let re_cmnd = RE_CMND.get_or_init(|| Regex::new(r"\b(\d{3})(\d{3})(\d{3})\b").expect("valid regex"));
    let re_tok = RE_TOKEN.get_or_init(|| {
        Regex::new(r"(?i)(Bearer\s+|Cookie:\s*|Set-Cookie:\s*)([^\s;,\r\n]{6,})").expect("valid regex")
    });
    let s1 = re_cccd.replace_all(text, "${1}****${3}");
    let s2 = re_cmnd.replace_all(&s1, "${1}***${3}");
    re_tok.replace_all(&s2, "${1}[REDACTED]").into_owned()
}

/// Neutralize spreadsheet formula injection (`=`, `+`, `-`, `@`, tab, CR, LF) unless strictly numeric.
pub fn sanitize_excel_cell(value: &str) -> String {
    if value.is_empty() {
        return String::new();
    }
    let first = value.chars().next().unwrap_or('\0');
    let trimmed_start = value.trim_start_matches([' ', '\t', '\r', '\n', '\u{feff}']);
    let first_non_ws = trimmed_start.chars().next().unwrap_or('\0');
    if matches!(first, '=' | '+' | '-' | '@' | '\t' | '\r' | '\n')
        || matches!(first_non_ws, '=' | '+' | '-' | '@')
    {
        if (first_non_ws == '-' || first_non_ws == '+')
            && !matches!(first, '\t' | '\r' | '\n')
            && value.trim().parse::<f64>().is_ok()
        {
            return value.to_string();
        }
        return format!("'{}", value);
    }
    value.to_string()
}

/// Atomic file write via same-directory temporary file + flush + rename.
pub fn atomic_write(target: &Path, data: &[u8]) -> SecResult<()> {
    if let Some(parent) = target.parent() {
        fs::create_dir_all(parent)?;
    }
    let dir = target.parent().unwrap_or_else(|| Path::new("."));
    let mut tmp = tempfile::NamedTempFile::new_in(dir)?;
    tmp.write_all(data)?;
    tmp.as_file().sync_all()?;
    tmp.persist(target).map_err(|e| e.error)?;
    Ok(())
}

/// Safely move a file or directory to the Windows Recycle Bin.
pub fn move_to_trash(path: &Path) -> Result<(), String> {
    if !path.exists() {
        return Ok(());
    }
    trash::delete(path).map_err(|e| format!("Không thể chuyển '{}' vào Thùng rác: {}", path.display(), e))
}

/// Open a ZIP archive and verify every entry against Zip-Slip and Zip-Bomb limits.
pub fn open_safe_zip<R: Read + std::io::Seek>(
    reader: R,
    max_entries: usize,
    max_total_uncompressed: u64,
) -> SecResult<ZipArchive<R>> {
    let mut archive = ZipArchive::new(reader)?;
    if archive.len() > max_entries {
        return Err(SecurityError::ZipBomb(format!(
            "Quá nhiều tệp trong archive ({} > {})",
            archive.len(),
            max_entries
        )));
    }
    let mut total_size: u64 = 0;
    for i in 0..archive.len() {
        let entry = archive.by_index_raw(i)?;
        let name = entry.name();
        if name.starts_with('/') || name.starts_with('\\') || name.contains(':') {
            return Err(SecurityError::ZipSlip(name.to_string()));
        }
        for comp in Path::new(name).components() {
            if matches!(comp, Component::ParentDir | Component::RootDir | Component::Prefix(_)) {
                return Err(SecurityError::ZipSlip(name.to_string()));
            }
        }
        total_size = total_size.saturating_add(entry.size());
        if total_size > max_total_uncompressed {
            return Err(SecurityError::ZipBomb(format!(
                "Tổng dung lượng giải nén vượt ngưỡng {} bytes",
                max_total_uncompressed
            )));
        }
    }
    Ok(archive)
}

/// Read a ZIP entry with a strict runtime decompressed byte cap (defends against spoofed ZIP headers / Zip Bombs).
pub fn read_zip_entry_bounded<R: Read>(
    entry: R,
    max_entry_bytes: u64,
    remaining_total: &mut u64,
) -> SecResult<Vec<u8>> {
    let limit = max_entry_bytes.min(*remaining_total);
    let mut buf = Vec::new();
    let mut limited = entry.take(limit.saturating_add(1));
    limited.read_to_end(&mut buf)?;
    if (buf.len() as u64) > limit {
        return Err(SecurityError::ZipBomb(format!(
            "Dung lượng giải nén thực tế vượt ngưỡng {} bytes",
            limit
        )));
    }
    *remaining_total = remaining_total.saturating_sub(buf.len() as u64);
    Ok(buf)
}

/// Guard against XML External Entity / DTD declarations across the entire XML part (no 4KB truncation bypass).
pub fn validate_xml_safety(bytes: &[u8]) -> SecResult<()> {
    let text = String::from_utf8_lossy(bytes);
    let upper = text.to_ascii_uppercase();
    if upper.contains("<!DOCTYPE") || upper.contains("<!ENTITY") {
        return Err(SecurityError::ForbiddenXmlEntity);
    }
    Ok(())
}

/// Compute lowercase SHA-256 hex digest of a file.
pub fn file_sha256(path: &Path) -> SecResult<String> {
    use sha2::{Digest, Sha256};
    let mut file = File::open(path)?;
    let mut hasher = Sha256::new();
    let mut buf = [0u8; 65536];
    loop {
        let n = file.read(&mut buf)?;
        if n == 0 {
            break;
        }
        hasher.update(&buf[..n]);
    }
    Ok(hex::encode(hasher.finalize()))
}

/// Resolve the application's dedicated user data directory in `%LOCALAPPDATA%\HPNET-VBDLIS-Suite`.
pub fn app_data_root() -> PathBuf {
    let base = std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .or_else(|| std::env::var_os("USERPROFILE").map(|p| PathBuf::from(p).join("AppData").join("Local")))
        .unwrap_or_else(std::env::temp_dir);
    let root = base.join("HPNET-VBDLIS-Suite");
    let _ = fs::create_dir_all(&root);
    root
}

/// Restrict Windows directory ACL to the current user on sensitive directories using full System32 icacls path.
pub fn harden_user_directory(dir: &Path) {
    let _ = fs::create_dir_all(dir);
    #[cfg(windows)]
    {
        if let Ok(user) = std::env::var("USERNAME") {
            let principal = match std::env::var("USERDOMAIN") {
                Ok(dom) if !dom.trim().is_empty() => format!("{}\\{}", dom.trim(), user.trim()),
                _ => user.trim().to_string(),
            };
            let system_root = std::env::var("SystemRoot").unwrap_or_else(|_| r"C:\Windows".to_string());
            let icacls_path = PathBuf::from(system_root).join("System32").join("icacls.exe");
            if !icacls_path.is_file() {
                return;
            }
            use std::os::windows::process::CommandExt;
            const CREATE_NO_WINDOW: u32 = 0x08000000;
            let _ = std::process::Command::new(icacls_path)
                .arg(dir)
                .arg("/inheritance:r")
                .arg("/grant:r")
                .arg(format!("{}:(OI)(CI)F", principal))
                .creation_flags(CREATE_NO_WINDOW)
                .output();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_mask_pii() {
        assert_eq!(
            mask_pii("Chu ho Nguyen Van A CCCD 031080001234 hop le"),
            "Chu ho Nguyen Van A CCCD 0310****1234 hop le"
        );
        assert_eq!(
            mask_pii("CMND cu 142567890 va Bearer secret_token_12345"),
            "CMND cu 142***890 va Bearer [REDACTED]"
        );
        assert_eq!(mask_pii("So to 10 thua 300"), "So to 10 thua 300");
    }

    #[test]
    fn test_sanitize_excel_cell() {
        assert_eq!(sanitize_excel_cell("=CMD|'/C calc'!A0"), "'=CMD|'/C calc'!A0");
        assert_eq!(sanitize_excel_cell(" =HYPERLINK(1)"), "' =HYPERLINK(1)");
        assert_eq!(sanitize_excel_cell("\n=1+1"), "'\n=1+1");
        assert_eq!(sanitize_excel_cell("+1+1"), "'+1+1");
        assert_eq!(sanitize_excel_cell("@SUM(A1)"), "'@SUM(A1)");
        assert_eq!(sanitize_excel_cell("-12.5"), "-12.5");
        assert_eq!(sanitize_excel_cell("Nguyễn Văn A"), "Nguyễn Văn A");
    }

    #[test]
    fn test_path_traversal_and_unc_ads_rejected() {
        assert!(safe_output_path("C:\\temp\\..\\Windows\\system32").is_err());
        assert!(safe_output_path(r"\\attacker\share\evil.xlsx").is_err());
        assert!(safe_output_path(r"C:\temp\file.txt:hidden").is_err());
        let dir = tempfile::tempdir().unwrap();
        let outside = dir.path().join("..").join("outside.txt");
        assert!(ensure_within_base(dir.path(), &outside).is_err());
    }

    #[test]
    fn test_xxe_past_4kb_rejected_and_bounded_zip_read() {
        let mut padded_xxe = vec![b' '; 8192];
        padded_xxe.extend_from_slice(b"<!DOCTYPE foo [<!ENTITY xxe SYSTEM \"file:///etc/passwd\">]>");
        assert!(matches!(validate_xml_safety(&padded_xxe), Err(SecurityError::ForbiddenXmlEntity)));

        let data = vec![b'A'; 1024];
        let mut remaining = 512u64;
        assert!(matches!(
            read_zip_entry_bounded(std::io::Cursor::new(&data), 1024, &mut remaining),
            Err(SecurityError::ZipBomb(_))
        ));
    }

    #[test]
    fn test_atomic_write_and_zip_slip() {
        let dir = tempfile::tempdir().unwrap();
        let target = dir.path().join("state.json");
        atomic_write(&target, br#"{"ok":true}"#).unwrap();
        assert_eq!(fs::read_to_string(&target).unwrap(), r#"{"ok":true}"#);

        // Create zip with ../evil.txt
        let zip_path = dir.path().join("evil.zip");
        {
            let file = File::create(&zip_path).unwrap();
            let mut zw = zip::ZipWriter::new(file);
            let opts = zip::write::SimpleFileOptions::default();
            zw.start_file("../evil.txt", opts).unwrap();
            zw.write_all(b"boom").unwrap();
            zw.finish().unwrap();
        }
        let f = File::open(&zip_path).unwrap();
        assert!(matches!(open_safe_zip(f, 100, 1024 * 1024), Err(SecurityError::ZipSlip(_))));
    }
}
