use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct HelpDoc {
    pub id: String,
    pub title: String,
    pub content: String,
}

fn help_dir(resource_dir: Option<&Path>) -> PathBuf {
    if let Some(r) = resource_dir {
        let p = r.join("help");
        if p.is_dir() {
            return p;
        }
    }
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("resources").join("help")
}

pub fn load_help_docs(resource_dir: Option<&Path>) -> Vec<HelpDoc> {
    let dir = help_dir(resource_dir);
    let specs = [
        ("readme", "Tổng quan bộ công cụ", "README.txt"),
        ("guide", "Hướng dẫn sử dụng chi tiết", "Huong_dan_su_dung_chi_tiet.txt"),
        ("changelog", "Quy trình chuẩn & Lưu ý v4.0", "HUONG_DAN_BAN_SUA.txt"),
    ];
    specs
        .into_iter()
        .map(|(id, title, fname)| {
            let p = dir.join(fname);
            let raw = fs::read_to_string(&p).unwrap_or_else(|_| "Không tìm thấy tài liệu hướng dẫn.".to_string());
            let clean = raw.trim_start_matches('\u{feff}').to_string();
            HelpDoc {
                id: id.to_string(),
                title: title.to_string(),
                content: clean,
            }
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_embedded_help_complete() {
        let docs = load_help_docs(None);
        assert_eq!(docs.len(), 3);
        assert!(docs.iter().all(|d| !d.content.is_empty()));
    }
}
