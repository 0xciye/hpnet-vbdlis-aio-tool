use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "lowercase")]
pub enum BrowserEngine {
    Chromium,
    Firefox,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BrowserInfo {
    pub id: String,
    pub name: String,
    pub engine: BrowserEngine,
    pub executable_path: String,
    pub detected: bool,
}

struct BrowserSpec {
    id: &'static str,
    name: &'static str,
    engine: BrowserEngine,
    reg_exe_names: &'static [&'static str],
    candidate_paths: &'static [&'static str],
}

const KNOWN_BROWSERS: &[BrowserSpec] = &[
    BrowserSpec {
        id: "msedge",
        name: "Microsoft Edge",
        engine: BrowserEngine::Chromium,
        reg_exe_names: &["msedge.exe"],
        candidate_paths: &[
            r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
            r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
            r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe",
        ],
    },
    BrowserSpec {
        id: "chrome",
        name: "Google Chrome",
        engine: BrowserEngine::Chromium,
        reg_exe_names: &["chrome.exe"],
        candidate_paths: &[
            r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
            r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
            r"%LocalAppData%\Google\Chrome\Application\chrome.exe",
        ],
    },
    BrowserSpec {
        id: "coccoc",
        name: "Cốc Cốc",
        engine: BrowserEngine::Chromium,
        reg_exe_names: &["browser.exe"],
        candidate_paths: &[
            r"%LocalAppData%\CocCoc\Browser\Application\browser.exe",
            r"%ProgramFiles%\CocCoc\Browser\Application\browser.exe",
            r"%ProgramFiles(x86)%\CocCoc\Browser\Application\browser.exe",
        ],
    },
    BrowserSpec {
        id: "brave",
        name: "Brave Browser",
        engine: BrowserEngine::Chromium,
        reg_exe_names: &["brave.exe"],
        candidate_paths: &[
            r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"%ProgramFiles(x86)%\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"%LocalAppData%\BraveSoftware\Brave-Browser\Application\brave.exe",
        ],
    },
    BrowserSpec {
        id: "vivaldi",
        name: "Vivaldi",
        engine: BrowserEngine::Chromium,
        reg_exe_names: &["vivaldi.exe"],
        candidate_paths: &[
            r"%LocalAppData%\Vivaldi\Application\vivaldi.exe",
            r"%ProgramFiles%\Vivaldi\Application\vivaldi.exe",
        ],
    },
    BrowserSpec {
        id: "opera",
        name: "Opera",
        engine: BrowserEngine::Chromium,
        reg_exe_names: &["opera.exe"],
        candidate_paths: &[
            r"%LocalAppData%\Programs\Opera\opera.exe",
            r"%ProgramFiles%\Opera\opera.exe",
        ],
    },
    BrowserSpec {
        id: "firefox",
        name: "Mozilla Firefox",
        engine: BrowserEngine::Firefox,
        reg_exe_names: &["firefox.exe"],
        candidate_paths: &[
            r"%ProgramFiles%\Mozilla Firefox\firefox.exe",
            r"%ProgramFiles(x86)%\Mozilla Firefox\firefox.exe",
            r"%LocalAppData%\Mozilla Firefox\firefox.exe",
        ],
    },
];

fn expand_env_vars(pattern: &str) -> PathBuf {
    let mut result = pattern.to_string();
    for var in ["ProgramFiles", "ProgramFiles(x86)", "LocalAppData", "USERPROFILE"] {
        if let Ok(val) = std::env::var(var) {
            result = result.replace(&format!("%{}%", var), &val);
        }
    }
    PathBuf::from(result)
}

#[cfg(windows)]
fn lookup_app_paths(exe_name: &str) -> Option<PathBuf> {
    use winreg::enums::{HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE};
    use winreg::RegKey;

    let subkey = format!(r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{}", exe_name);
    for hive in [HKEY_LOCAL_MACHINE, HKEY_CURRENT_USER] {
        let root = RegKey::predef(hive);
        if let Ok(key) = root.open_subkey(&subkey) {
            if let Ok(val) = key.get_value::<String, _>("") {
                let cleaned = val.trim().trim_matches('"');
                let p = PathBuf::from(cleaned);
                if p.is_file() {
                    return Some(p);
                }
            }
        }
    }
    None
}

#[cfg(not(windows))]
fn lookup_app_paths(_exe_name: &str) -> Option<PathBuf> {
    None
}

fn find_browser_executable(spec: &BrowserSpec) -> Option<PathBuf> {
    for raw in spec.candidate_paths {
        let p = expand_env_vars(raw);
        if p.is_file() {
            return Some(p);
        }
    }
    for exe in spec.reg_exe_names {
        if let Some(p) = lookup_app_paths(exe) {
            if spec.id == "coccoc" && !p.to_string_lossy().to_ascii_lowercase().contains("coccoc") {
                continue;
            }
            return Some(p);
        }
    }
    None
}

/// Validate a user-supplied custom browser executable path:
/// - Reject UNC/SMB network paths and null bytes
/// - Require `.exe` extension on Windows and non-symlink regular file
/// - Block Windows scripting / LOLBin executables
pub fn validate_custom_browser_path(raw: &str) -> Result<PathBuf, String> {
    let clean = raw.trim();
    if clean.is_empty() || clean.contains('\0') {
        return Err("Đường dẫn trình duyệt tùy chọn không hợp lệ.".to_string());
    }
    if clean.starts_with(r"\\") || clean.starts_with("//") {
        return Err("Không cho phép chạy trình duyệt từ đường dẫn mạng UNC.".to_string());
    }
    let p = Path::new(clean);
    let meta = std::fs::symlink_metadata(p)
        .map_err(|_| "Không tìm thấy tệp thực thi trình duyệt tùy chọn.".to_string())?;
    if meta.file_type().is_symlink() || !meta.is_file() {
        return Err("Đường dẫn trình duyệt tùy chọn phải là tệp thực thi cục bộ (không phải symlink).".to_string());
    }
    let canon = std::fs::canonicalize(p).map_err(|e| format!("Không chuẩn hóa được đường dẫn trình duyệt: {}", e))?;
    let fname = canon
        .file_name()
        .and_then(|s| s.to_str())
        .unwrap_or("")
        .to_ascii_lowercase();
    #[cfg(windows)]
    if !fname.ends_with(".exe") {
        return Err("Trình duyệt tùy chọn trên Windows bắt buộc phải là tệp .exe.".to_string());
    }
    const BLOCKED_EXES: &[&str] = &[
        "cmd.exe",
        "powershell.exe",
        "pwsh.exe",
        "wscript.exe",
        "cscript.exe",
        "mshta.exe",
        "rundll32.exe",
        "regsvr32.exe",
        "certutil.exe",
        "bitsadmin.exe",
        "msiexec.exe",
        "conhost.exe",
        "explorer.exe",
    ];
    if BLOCKED_EXES.contains(&fname.as_str()) {
        return Err(format!("Tệp '{}' bị chặn vì không phải trình duyệt hợp lệ.", fname));
    }
    Ok(canon)
}

pub fn detect_browsers(custom_path: Option<&str>) -> Vec<BrowserInfo> {
    let mut list = Vec::with_capacity(KNOWN_BROWSERS.len() + 1);
    for spec in KNOWN_BROWSERS {
        let exe = find_browser_executable(spec);
        list.push(BrowserInfo {
            id: spec.id.to_string(),
            name: spec.name.to_string(),
            engine: spec.engine.clone(),
            executable_path: exe.as_ref().map(|p| p.display().to_string()).unwrap_or_default(),
            detected: exe.is_some(),
        });
    }

    let custom_clean = custom_path.unwrap_or("").trim();
    let validated = if custom_clean.is_empty() {
        None
    } else {
        validate_custom_browser_path(custom_clean).ok()
    };
    let custom_engine = if custom_clean.to_ascii_lowercase().contains("firefox") {
        BrowserEngine::Firefox
    } else {
        BrowserEngine::Chromium
    };
    list.push(BrowserInfo {
        id: "custom".to_string(),
        name: "Trình duyệt tùy chọn (.exe)".to_string(),
        engine: custom_engine,
        executable_path: validated
            .as_ref()
            .map(|p| p.display().to_string())
            .unwrap_or_default(),
        detected: validated.is_some(),
    });
    list
}

pub fn resolve_browser_launch(
    browser_id: &str,
    custom_path: Option<&str>,
) -> Result<BrowserInfo, String> {
    let all = detect_browsers(custom_path);
    let chosen = all
        .into_iter()
        .find(|b| b.id == browser_id)
        .ok_or_else(|| format!("Không hỗ trợ mã trình duyệt: {}", browser_id))?;
    if !chosen.detected || chosen.executable_path.is_empty() {
        return Err(format!(
            "Không tìm thấy trình duyệt '{}' trên máy. Hãy chọn trình duyệt khác hoặc trỏ đường dẫn .exe.",
            chosen.name
        ));
    }
    Ok(chosen)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_detect_browsers_returns_all_supported_engines() {
        let browsers = detect_browsers(None);
        let ids: Vec<&str> = browsers.iter().map(|b| b.id.as_str()).collect();
        assert!(ids.contains(&"msedge"));
        assert!(ids.contains(&"chrome"));
        assert!(ids.contains(&"coccoc"));
        assert!(ids.contains(&"brave"));
        assert!(ids.contains(&"firefox"));
        assert!(ids.contains(&"custom"));
    }

    #[test]
    fn test_custom_browser_blocks_unc_and_lolbins() {
        assert!(validate_custom_browser_path(r"\\attacker\share\browser.exe").is_err());
        assert!(validate_custom_browser_path(r"C:\Windows\System32\cmd.exe").is_err());
        assert!(validate_custom_browser_path(r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe").is_err());
    }
}
