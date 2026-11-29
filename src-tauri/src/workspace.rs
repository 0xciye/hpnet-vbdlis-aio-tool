use crate::security::{app_data_root, atomic_write, harden_user_directory};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::fs;
use std::path::PathBuf;

const ALLOWED_HPNET_HOSTS: &[&str] = &[
    "qlvb.hpnet.vn",
    "qlvb2.hpnet.vn",
    "hpnet.haiphong.gov.vn",
];

pub fn validate_hpnet_base_url(raw: &str) -> Result<String, String> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return Ok("https://qlvb.hpnet.vn".to_string());
    }
    let lower = trimmed.to_ascii_lowercase();
    if !lower.starts_with("https://") {
        return Err("URL cổng HPNet bắt buộc phải sử dụng giao thức HTTPS.".to_string());
    }
    let rest = &lower["https://".len()..];
    let host = rest
        .split(['/', '?', '#', ':'])
        .next()
        .unwrap_or("");
    if !ALLOWED_HPNET_HOSTS
        .iter()
        .any(|h| host == *h || host.ends_with(&format!(".{}", h)))
    {
        return Err(format!("Tên miền HPNet '{}' không nằm trong danh sách được phép.", host));
    }
    Ok(trimmed.to_string())
}

#[derive(Debug, Clone, Serialize, Deserialize)]
#[serde(default)]
pub struct WorkspaceState {
    pub source_excel: String,
    pub sheet_name: String,
    pub header_row: usize,
    pub work_dir: String,
    pub output_dir: String,
    pub generated_docs_dir: String,
    pub signed_pdf_dir: String,
    pub vbdlis_upload_excel: String,
    pub commune_code: String,
    pub commune_name: String,
    pub village_name: String,
    pub address: String,
    pub prefix: String,
    pub profile_name: String,
    pub selected_browser_id: String,
    pub custom_browser_path: String,
    pub hpnet_base_url: String,
    pub source_mapping: HashMap<String, String>,
}

impl Default for WorkspaceState {
    fn default() -> Self {
        Self {
            source_excel: String::new(),
            sheet_name: String::new(),
            header_row: 1,
            work_dir: String::new(),
            output_dir: String::new(),
            generated_docs_dir: String::new(),
            signed_pdf_dir: String::new(),
            vbdlis_upload_excel: String::new(),
            commune_code: String::new(),
            commune_name: String::new(),
            village_name: String::new(),
            address: String::new(),
            prefix: "CHUACOGIAY".to_string(),
            profile_name: "Mặc định".to_string(),
            selected_browser_id: "msedge".to_string(),
            custom_browser_path: String::new(),
            hpnet_base_url: "https://qlvb.hpnet.vn".to_string(),
            source_mapping: HashMap::new(),
        }
    }
}

pub fn workspace_file_path() -> PathBuf {
    app_data_root().join("workspace.json")
}

pub fn load_workspace() -> WorkspaceState {
    let path = workspace_file_path();
    if let Ok(raw) = fs::read_to_string(&path) {
        if let Ok(state) = serde_json::from_str::<WorkspaceState>(&raw) {
            return state;
        }
    }
    WorkspaceState::default()
}

pub fn save_workspace(state: &WorkspaceState) -> Result<WorkspaceState, String> {
    let mut sanitized = state.clone();
    sanitized.hpnet_base_url = validate_hpnet_base_url(&state.hpnet_base_url)?;
    let root = app_data_root();
    harden_user_directory(&root);
    let json = serde_json::to_vec_pretty(&sanitized).map_err(|e| e.to_string())?;
    atomic_write(&workspace_file_path(), &json).map_err(|e| e.to_string())?;
    Ok(sanitized)
}

pub fn tool_profiles_file_path() -> PathBuf {
    app_data_root().join("tool_profiles.json")
}

fn load_all_tool_profiles() -> HashMap<String, HashMap<String, serde_json::Value>> {
    fs::read_to_string(tool_profiles_file_path())
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_default()
}

pub fn load_tool_profiles(tool: &str) -> HashMap<String, serde_json::Value> {
    load_all_tool_profiles().remove(tool).unwrap_or_default()
}

pub fn save_tool_profile(
    tool: &str,
    name: &str,
    data: serde_json::Value,
) -> Result<HashMap<String, serde_json::Value>, String> {
    let clean_name = name.trim();
    if clean_name.is_empty() {
        return Err("Tên hồ sơ cấu hình không được để trống.".to_string());
    }
    let root = app_data_root();
    harden_user_directory(&root);
    let mut all = load_all_tool_profiles();
    all.entry(tool.to_string())
        .or_default()
        .insert(clean_name.to_string(), data);
    let json = serde_json::to_vec_pretty(&all).map_err(|e| e.to_string())?;
    atomic_write(&tool_profiles_file_path(), &json).map_err(|e| e.to_string())?;
    Ok(all.remove(tool).unwrap_or_default())
}

pub fn delete_tool_profile(tool: &str, name: &str) -> Result<HashMap<String, serde_json::Value>, String> {
    let mut all = load_all_tool_profiles();
    if let Some(map) = all.get_mut(tool) {
        map.remove(name);
    }
    let root = app_data_root();
    harden_user_directory(&root);
    let json = serde_json::to_vec_pretty(&all).map_err(|e| e.to_string())?;
    atomic_write(&tool_profiles_file_path(), &json).map_err(|e| e.to_string())?;
    Ok(all.remove(tool).unwrap_or_default())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_validate_hpnet_base_url() {
        assert!(validate_hpnet_base_url("https://qlvb.hpnet.vn").is_ok());
        assert!(validate_hpnet_base_url("https://hpnet.haiphong.gov.vn").is_ok());
        assert!(validate_hpnet_base_url("http://qlvb.hpnet.vn").is_err());
        assert!(validate_hpnet_base_url("https://evil.example.com").is_err());
        assert!(validate_hpnet_base_url("javascript:alert(1)").is_err());
    }
}
