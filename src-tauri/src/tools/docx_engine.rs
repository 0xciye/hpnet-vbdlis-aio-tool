use crate::security::{open_safe_zip, read_zip_entry_bounded, validate_xml_safety};
use regex::Regex;
use sha2::{Digest, Sha256};
use std::collections::{BTreeSet, HashMap};
use std::fs::File;
use std::io::{Cursor, Read, Write};
use std::path::{Path, PathBuf};
use zip::write::SimpleFileOptions;
use zip::{CompressionMethod, ZipWriter};

const MAX_ZIP_ENTRIES: usize = 2000;
const MAX_UNCOMPRESSED: u64 = 104_857_600; // 100 MB
const BLANK_NOTICE_NUMBER: &str = "\u{2007}\u{2007}\u{2007}\u{2007}\u{2007}\u{2007}";

pub fn publish_docx_unique(target: &Path, payload: &[u8]) -> Result<PathBuf, String> {
    WordTemplate::verify(payload)?;
    let parent = target.parent().ok_or("Đường dẫn xuất không hợp lệ.")?;
    std::fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    for index in 1..100_000 {
        let candidate = if index == 1 { target.to_path_buf() } else {
            parent.join(format!("{}_{}.docx", target.file_stem().unwrap_or_default().to_string_lossy(), index))
        };
        let mut temp = tempfile::NamedTempFile::new_in(parent).map_err(|e| e.to_string())?;
        temp.write_all(payload).map_err(|e| e.to_string())?;
        match temp.persist_noclobber(&candidate) {
            Ok(_) => return Ok(candidate),
            Err(error) if error.error.kind() == std::io::ErrorKind::AlreadyExists => continue,
            Err(error) => return Err(error.to_string()),
        }
    }
    Err("Không thể tạo tên file không trùng.".into())
}

#[derive(Debug, Clone)]
pub struct DocxEntry {
    pub name: String,
    pub data: Vec<u8>,
    pub is_text_part: bool,
}

#[derive(Debug, Clone)]
pub struct WordTemplate {
    pub digest: String,
    pub entries: Vec<DocxEntry>,
    pub tokens: BTreeSet<String>,
}

fn is_word_text_part(name: &str) -> bool {
    let re = Regex::new(r"^word/(document|header[0-9]+|footer[0-9]+|footnotes|endnotes)\.xml$").unwrap();
    re.is_match(name)
}

fn xml_escape(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for ch in s.chars() {
        match ch {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            _ => out.push(ch),
        }
    }
    out
}

fn xml_unescape(s: &str) -> String {
    s.replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", "\"")
        .replace("&apos;", "'")
        .replace("&amp;", "&")
}

/// Extract concatenated text of all `<w:t...>` inside a `<w:p>...</w:p>` or `<w:tr>...</w:tr>` slice.
fn extract_wt_text(xml_slice: &str) -> String {
    let re_wt = Regex::new(r"(?s)<w:t(?:\s[^>]*)?>(.*?)</w:t>").unwrap();
    let mut buf = String::new();
    for cap in re_wt.captures_iter(xml_slice) {
        buf.push_str(&xml_unescape(cap.get(1).map(|m| m.as_str()).unwrap_or("")));
    }
    buf
}

/// Replace all `{{TOKEN}}` occurrences inside a `<w:p>...</w:p>` XML fragment even if Word split a token across multiple `<w:r><w:t>` runs.
fn replace_tokens_in_paragraph(para_xml: &str, values: &HashMap<String, String>, strip_empty_xu_dong: bool) -> Result<String, String> {
    let re_wt = Regex::new(r"(?s)<w:t(\s[^>]*)?>(.*?)</w:t>").unwrap();
    struct Span {
        full_start: usize,
        full_end: usize,
        attrs: String,
        text: String,
    }
    let mut spans = Vec::new();
    let mut joined = String::new();
    for cap in re_wt.captures_iter(para_xml) {
        let m = cap.get(0).unwrap();
        let attrs = cap.get(1).map(|a| a.as_str()).unwrap_or("").to_string();
        let raw_inner = cap.get(2).map(|t| t.as_str()).unwrap_or("");
        let decoded = xml_unescape(raw_inner);
        joined.push_str(&decoded);
        spans.push(Span {
            full_start: m.start(),
            full_end: m.end(),
            attrs,
            text: decoded,
        });
    }
    if spans.is_empty() || !joined.contains("{{") {
        return Ok(para_xml.to_string());
    }

    let mut working = joined.clone();
    let mut edits: Vec<(usize, usize, String)> = Vec::new();

    if strip_empty_xu_dong {
        let xu_empty = values.get("XU_DONG").map(|s| s.trim().is_empty()).unwrap_or(true);
        if xu_empty {
            let re_xd = Regex::new(r"(?i)xứ\s+đồng\s*\{\{XU_DONG\}\}\s*,?\s*").unwrap();
            if let Some(m) = re_xd.find(&working) {
                edits.push((m.start(), m.end(), String::new()));
            }
        }
    }

    // Map edits onto character ranges in `working` and verify all placeholders resolve.

    // Simpler & exact: build a char-by-char mapping from `working` index to (span_idx, local_byte_idx)
    // Apply regex replacements from right to left on `working` and map spans sequentially.
    let re_tok = Regex::new(r"\{\{([A-Z_0-9]+)\}\}").unwrap();
    if !edits.is_empty() {
        // Apply XU_DONG removal first, then re-map
        let (es, ee, rep) = &edits[0];
        working = format!("{}{}{}", &working[..*es], rep, &working[*ee..]);
    }
    let mut final_text = working.clone();
    let matches: Vec<(usize, usize, String)> = re_tok
        .captures_iter(&working)
        .map(|c| {
            let m = c.get(0).unwrap();
            let key = c.get(1).unwrap().as_str();
            let mut val = values.get(key).cloned().unwrap_or_default();
            if key == "SO_TB" && val.trim().is_empty() {
                val = BLANK_NOTICE_NUMBER.to_string();
            }
            (m.start(), m.end(), val)
        })
        .collect();
    for (s, e, rep) in matches.into_iter().rev() {
        final_text.replace_range(s..e, &rep);
    }

    // Check if any unresolved {{ remains
    if final_text.contains("{{") {
        return Err("Mẫu còn placeholder không đúng định dạng hoặc chưa được điền.".to_string());
    }

    // Fast path: if only 1 span or no edits changed span boundaries weirdly, put `final_text` into span 0 if spans > 0
    // Better: preserve run formatting for untouched prefix/suffix runs!
    // Find longest common prefix and suffix between `joined` and `final_text`? Even cleaner:
    // Perform span-aware replacement step by step on `spans`!
    let mut cur_spans: Vec<(String, String)> = spans.iter().map(|s| (s.attrs.clone(), s.text.clone())).collect();
    let do_replace = |cur: &mut Vec<(String, String)>, start: usize, end: usize, repl: &str| {
        let mut pos = 0usize;
        let mut inserted = false;
        for (_attrs, txt) in cur.iter_mut() {
            let stop = pos + txt.len();
            if pos < end && stop > start {
                let left = start.saturating_sub(pos);
                let right = (end - pos).min(txt.len());
                let mut new_t = String::new();
                new_t.push_str(&txt[..left]);
                if !inserted {
                    new_t.push_str(repl);
                    inserted = true;
                }
                new_t.push_str(&txt[right..]);
                *txt = new_t;
            }
            pos = stop;
        }
    };

    if strip_empty_xu_dong && values.get("XU_DONG").map(|s| s.trim().is_empty()).unwrap_or(true) {
        let joined_now: String = cur_spans.iter().map(|(_, t)| t.as_str()).collect();
        let re_xd = Regex::new(r"(?i)xứ\s+đồng\s*\{\{XU_DONG\}\}\s*,?\s*").unwrap();
        if let Some(m) = re_xd.find(&joined_now) {
            do_replace(&mut cur_spans, m.start(), m.end(), "");
        }
    }

    let joined_now: String = cur_spans.iter().map(|(_, t)| t.as_str()).collect();
    let tok_matches: Vec<(usize, usize, String)> = re_tok
        .captures_iter(&joined_now)
        .map(|c| {
            let m = c.get(0).unwrap();
            let key = c.get(1).unwrap().as_str();
            let mut val = values.get(key).cloned().unwrap_or_default();
            if key == "SO_TB" && val.trim().is_empty() {
                val = BLANK_NOTICE_NUMBER.to_string();
            }
            (m.start(), m.end(), val)
        })
        .collect();
    for (s, e, rep) in tok_matches.into_iter().rev() {
        do_replace(&mut cur_spans, s, e, &rep);
    }

    // Reconstruct paragraph XML
    let mut out = String::with_capacity(para_xml.len() + 128);
    let mut last = 0usize;
    for (span, (attrs, new_txt)) in spans.iter().zip(cur_spans.into_iter()) {
        out.push_str(&para_xml[last..span.full_start]);
        let has_preserve = attrs.contains("xml:space");
        let attr_str = if has_preserve {
            attrs.clone()
        } else if attrs.is_empty() {
            " xml:space=\"preserve\"".to_string()
        } else {
            format!("{} xml:space=\"preserve\"", attrs)
        };
        out.push_str(&format!("<w:t{}>{}</w:t>", attr_str, xml_escape(&new_txt)));
        last = span.full_end;
    }
    out.push_str(&para_xml[last..]);
    Ok(out)
}

fn replace_paragraphs(
    xml: &str,
    values: &HashMap<String, String>,
    strip_empty_xu_dong: bool,
) -> Result<String, String> {
    let re_p = Regex::new(r"(?s)<w:p(?:\s[^>]*)?>.*?</w:p>").unwrap();
    let mut out = String::with_capacity(xml.len() + 256);
    let mut last = 0usize;
    for m in re_p.find_iter(xml) {
        out.push_str(&xml[last..m.start()]);
        let replaced = replace_tokens_in_paragraph(m.as_str(), values, strip_empty_xu_dong)?;
        out.push_str(&replaced);
        last = m.end();
    }
    out.push_str(&xml[last..]);
    Ok(out)
}

fn expand_member_rows(xml: &str, members: &[HashMap<String, String>]) -> Result<String, String> {
    let re_tr = Regex::new(r"(?s)<w:tr(?:\s[^>]*)?>.*?</w:tr>").unwrap();
    let mut out = String::with_capacity(xml.len() + members.len() * 512);
    let mut last = 0usize;
    for m in re_tr.find_iter(xml) {
        let row_xml = m.as_str();
        let row_text = extract_wt_text(row_xml);
        if !row_text.contains("{{MEMBER_NAME}}") {
            continue;
        }
        out.push_str(&xml[last..m.start()]);
        for (idx, mem) in members.iter().enumerate() {
            let mut vals = HashMap::new();
            vals.insert("MEMBER_STT".to_string(), (idx + 1).to_string());
            vals.insert("MEMBER_NAME".to_string(), mem.get("name").cloned().unwrap_or_default());
            vals.insert("MEMBER_BIRTH_DATE".to_string(), mem.get("birth_date").cloned().unwrap_or_default());
            vals.insert("MEMBER_IDENTITY".to_string(), mem.get("identity").cloned().unwrap_or_default());
            vals.insert("MEMBER_ADDRESS".to_string(), mem.get("address").cloned().unwrap_or_default());
            let cloned_row = replace_paragraphs(row_xml, &vals, false)?;
            out.push_str(&cloned_row);
        }
        last = m.end();
    }
    out.push_str(&xml[last..]);
    Ok(out)
}

impl WordTemplate {
    pub fn load(path: &Path, required_tokens: &[&str]) -> Result<Self, String> {
        let meta = std::fs::metadata(path).map_err(|e| format!("Không đọc được mẫu Word: {}", e))?;
        if meta.len() > 52_428_800 {
            return Err("Mẫu Word vượt quá giới hạn an toàn 50 MB.".to_string());
        }
        let raw = std::fs::read(path).map_err(|e| format!("Không đọc được mẫu Word: {}", e))?;
        let digest = hex::encode(Sha256::digest(&raw));
        let mut archive = open_safe_zip(Cursor::new(&raw), MAX_ZIP_ENTRIES, MAX_UNCOMPRESSED)
            .map_err(|e| format!("Mẫu Word không hợp lệ: {}", e))?;

        let mut entries = Vec::with_capacity(archive.len());
        let mut has_doc_xml = false;
        let mut tokens = BTreeSet::new();
        let re_tok = Regex::new(r"\{\{([A-Z_0-9]+)\}\}").unwrap();
        let re_p = Regex::new(r"(?s)<w:p(?:\s[^>]*)?>.*?</w:p>").unwrap();
        let mut remaining_bytes = MAX_UNCOMPRESSED;

        for i in 0..archive.len() {
            let file = archive.by_index(i).map_err(|e| e.to_string())?;
            let name = file.name().to_string();
            if name == "word/document.xml" {
                has_doc_xml = true;
            }
            let data = read_zip_entry_bounded(file, MAX_UNCOMPRESSED, &mut remaining_bytes)
                .map_err(|e| e.to_string())?;
            let lower_name = name.to_ascii_lowercase();
            if lower_name.ends_with(".xml") || lower_name.ends_with(".rels") {
                validate_xml_safety(&data).map_err(|e| e.to_string())?;
            }
            let is_text = is_word_text_part(&name);
            if is_text {
                let text_xml = String::from_utf8_lossy(&data);
                for pm in re_p.find_iter(&text_xml) {
                    let ptext = extract_wt_text(pm.as_str());
                    for cap in re_tok.captures_iter(&ptext) {
                        if let Some(k) = cap.get(1) {
                            tokens.insert(k.as_str().to_string());
                        }
                    }
                }
            }
            entries.push(DocxEntry {
                name,
                data,
                is_text_part: is_text,
            });
        }
        if !has_doc_xml {
            return Err("Mẫu Word không phải DOCX hợp lệ (thiếu word/document.xml).".to_string());
        }
        let missing: Vec<&str> = required_tokens
            .iter()
            .copied()
            .filter(|t| !tokens.contains(*t))
            .collect();
        if !missing.is_empty() {
            return Err(format!("Mẫu thiếu placeholder bắt buộc: {}", missing.join(", ")));
        }

        Ok(Self {
            digest,
            entries,
            tokens,
        })
    }

    pub fn render(
        &self,
        values: &HashMap<String, String>,
        members: Option<&[HashMap<String, String>]>,
        strip_empty_xu_dong: bool,
    ) -> Result<Vec<u8>, String> {
        for (k, v) in values {
            if v.contains("{{") || v.chars().any(|c| c.is_control() && c != '\n' && c != '\r' && c != '\t') {
                return Err(format!("Giá trị '{}' chứa ký tự điều khiển hoặc placeholder không hợp lệ.", k));
            }
        }

        let mut out_buf = Cursor::new(Vec::new());
        {
            let mut zw = ZipWriter::new(&mut out_buf);
            let opts = SimpleFileOptions::default().compression_method(CompressionMethod::Deflated);
            for entry in &self.entries {
                zw.start_file(&entry.name, opts).map_err(|e| e.to_string())?;
                if entry.is_text_part {
                    let mut xml = String::from_utf8(entry.data.clone())
                        .map_err(|_| "Phần XML trong DOCX không phải UTF-8.".to_string())?;
                    if entry.name == "word/document.xml" {
                        if let Some(mems) = members {
                            xml = expand_member_rows(&xml, mems)?;
                        }
                    }
                    let rendered = replace_paragraphs(&xml, values, strip_empty_xu_dong)?;
                    zw.write_all(rendered.as_bytes()).map_err(|e| e.to_string())?;
                } else {
                    zw.write_all(&entry.data).map_err(|e| e.to_string())?;
                }
            }
            zw.finish().map_err(|e| e.to_string())?;
        }

        let payload = out_buf.into_inner();
        Self::verify(&payload)?;
        Ok(payload)
    }

    pub fn verify(payload: &[u8]) -> Result<(), String> {
        let mut archive = open_safe_zip(Cursor::new(payload), MAX_ZIP_ENTRIES, MAX_UNCOMPRESSED)
            .map_err(|e| format!("DOCX đầu ra không hợp lệ: {}", e))?;
        let mut has_doc = false;
        for i in 0..archive.len() {
            let f = archive.by_index(i).map_err(|e| e.to_string())?;
            if f.name() == "word/document.xml" {
                has_doc = true;
            }
        }
        if !has_doc {
            return Err("File Word vừa tạo thiếu word/document.xml.".to_string());
        }
        Ok(())
    }

    pub fn file_digest(path: &Path) -> Result<String, String> {
        let mut file = File::open(path).map_err(|e| e.to_string())?;
        let mut hasher = Sha256::new();
        let mut buf = [0u8; 65536];
        loop {
            let n = file.read(&mut buf).map_err(|e| e.to_string())?;
            if n == 0 {
                break;
            }
            hasher.update(&buf[..n]);
        }
        Ok(hex::encode(hasher.finalize()))
    }
}

fn split_body_and_sect_pr(doc_xml: &str) -> Result<(usize, usize, String, String), String> {
    let open_re = Regex::new(r"<w:body(?:\s[^>]*)?>").unwrap();
    let open_m = open_re
        .find(doc_xml)
        .ok_or_else(|| "word/document.xml thiếu thẻ <w:body>.".to_string())?;
    let close_pos = doc_xml
        .rfind("</w:body>")
        .ok_or_else(|| "word/document.xml thiếu thẻ </w:body>.".to_string())?;
    if close_pos < open_m.end() {
        return Err("Cấu trúc <w:body> trong word/document.xml không hợp lệ.".to_string());
    }
    let inner = &doc_xml[open_m.end()..close_pos];
    let re_sect = Regex::new(r"(?s)<w:sectPr\b[^>]*>.*?</w:sectPr>\s*$").unwrap();
    let (content, sect) = if let Some(sm) = re_sect.find(inner) {
        (inner[..sm.start()].to_string(), sm.as_str().to_string())
    } else {
        (inner.to_string(), String::new())
    };
    Ok((open_m.end(), close_pos, content, sect))
}

/// Merge multiple rendered DOCX documents (from the same template) into a single DOCX separated by page breaks.
pub fn merge_docx_payloads(payloads: &[Vec<u8>]) -> Result<Vec<u8>, String> {
    if payloads.is_empty() {
        return Err("Không có tài liệu để gộp.".to_string());
    }
    if payloads.len() == 1 {
        return Ok(payloads[0].clone());
    }
    let mut base_archive = open_safe_zip(Cursor::new(&payloads[0]), MAX_ZIP_ENTRIES, MAX_UNCOMPRESSED)
        .map_err(|e| format!("DOCX gốc không hợp lệ: {}", e))?;
    let mut entries: Vec<(String, Vec<u8>)> = Vec::with_capacity(base_archive.len());
    let mut remaining = MAX_UNCOMPRESSED;
    let mut base_doc_xml = String::new();
    for i in 0..base_archive.len() {
        let f = base_archive.by_index(i).map_err(|e| e.to_string())?;
        let name = f.name().to_string();
        let data = read_zip_entry_bounded(f, MAX_UNCOMPRESSED, &mut remaining).map_err(|e| e.to_string())?;
        if name == "word/document.xml" {
            base_doc_xml = String::from_utf8(data.clone()).map_err(|_| "word/document.xml không phải UTF-8.".to_string())?;
        }
        entries.push((name, data));
    }
    let (body_start, body_end, mut merged_body, sect_pr) = split_body_and_sect_pr(&base_doc_xml)?;
    const PAGE_BREAK: &str = "<w:p><w:r><w:br w:type=\"page\"/></w:r></w:p>";

    for payload in &payloads[1..] {
        let mut arch = open_safe_zip(Cursor::new(payload), MAX_ZIP_ENTRIES, MAX_UNCOMPRESSED)
            .map_err(|e| format!("DOCX thành phần không hợp lệ: {}", e))?;
        let mut rem = MAX_UNCOMPRESSED;
        let doc_file = arch
            .by_name("word/document.xml")
            .map_err(|_| "DOCX thành phần thiếu word/document.xml.".to_string())?;
        let data = read_zip_entry_bounded(doc_file, MAX_UNCOMPRESSED, &mut rem).map_err(|e| e.to_string())?;
        let xml = String::from_utf8(data).map_err(|_| "word/document.xml không phải UTF-8.".to_string())?;
        let (_, _, content, _) = split_body_and_sect_pr(&xml)?;
        merged_body.push_str(PAGE_BREAK);
        merged_body.push_str(&content);
    }

    let mut final_doc = String::with_capacity(base_doc_xml.len() + merged_body.len());
    final_doc.push_str(&base_doc_xml[..body_start]);
    final_doc.push_str(&merged_body);
    final_doc.push_str(&sect_pr);
    final_doc.push_str(&base_doc_xml[body_end..]);

    let mut out_buf = Cursor::new(Vec::new());
    {
        let mut zw = ZipWriter::new(&mut out_buf);
        let opts = SimpleFileOptions::default().compression_method(CompressionMethod::Deflated);
        for (name, data) in entries {
            zw.start_file(&name, opts).map_err(|e| e.to_string())?;
            if name == "word/document.xml" {
                zw.write_all(final_doc.as_bytes()).map_err(|e| e.to_string())?;
            } else {
                zw.write_all(&data).map_err(|e| e.to_string())?;
            }
        }
        zw.finish().map_err(|e| e.to_string())?;
    }
    let out = out_buf.into_inner();
    WordTemplate::verify(&out)?;
    Ok(out)
}
