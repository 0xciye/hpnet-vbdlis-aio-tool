use crate::security::{atomic_write, safe_existing_path, safe_output_path, sanitize_excel_cell};
use crate::tools::land_id::{
    col_letter_to_index, fold_vietnamese, normalize_land_identifier, normalize_whitespace, read_excel_rows,
};
use cms::content_info::ContentInfo;
use cms::signed_data::SignedData;
use der::{Decode, Encode};
use lopdf::{Document, Object};
use regex::Regex;
use rsa::pkcs1v15;
use rsa::signature::Verifier as _;
use rsa::RsaPublicKey;
use rust_xlsxwriter::{Format, Workbook};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256, Sha384, Sha512};
use spki::DecodePublicKey;
use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::Path;
use walkdir::WalkDir;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct SignatureResult {
    pub status: String, // "SIGNED_VALID" | "UNSIGNED" | "SIGNATURE_INVALID" | "SIGNATURE_ERROR"
    pub cryptographic_integrity: bool,
    pub signer_subject: String,
    pub message: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
#[serde(default)]
pub struct ValidationRunConfig {
    pub upload_excel: String,
    pub upload_sheet: String,
    pub upload_header_row: usize,
    pub upload_header_row_2: Option<usize>,
    pub upload_columns: HashMap<String, String>,
    pub source_excel: Option<String>,
    pub source_sheet: Option<String>,
    pub source_header_row: Option<usize>,
    pub source_columns: HashMap<String, String>,
    pub docs_dir: String,
    pub tbxn_dir: Option<String>,
    pub ddk_dir: Option<String>,
    pub recursive: bool,
    pub separate_unsigned: bool,
    pub export_start: String, // default "A"
    pub export_end: String,   // default "AZ"
    pub export_package: bool,
    pub validation_mode: String, // "full" | "upload_only"
    pub output_report_path: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ParcelValidationItem {
    pub sheet: String,
    pub parcel: String,
    pub owner: String,
    pub upload_rows: Vec<usize>,
    pub status: String,
    pub readiness: String, // "READY_TO_UPLOAD" | "NEED_SIGNATURE" | "MISSING_OR_INVALID"
    pub issues: Vec<String>,
    pub description: String,
    pub recommendation: String,
    pub tbxn_file: String,
    pub ddk_file: String,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ValidationSummary {
    pub total_parcels: usize,
    pub valid_parcels: usize,
    pub issue_parcels: usize,
    pub ready_to_upload: usize,
    pub need_signature: usize,
    pub missing_or_invalid: usize,
    pub items: Vec<ParcelValidationItem>,
    pub report_path: String,
    pub package_dir: String,
    pub ready_excel: String,
    pub need_signature_excel: String,
    pub invalid_excel: String,
    pub document_complete_excel: String,
    pub document_actions_dir: String,
}

pub fn describe_issue(code: &str) -> &'static str {
    match code {
        "VALID" => "Hồ sơ thửa đất đã đủ dữ liệu và đủ hai tài liệu có chữ ký số hợp lệ.",
        "MISSING_TBXN" => "Chưa tìm thấy file Thông báo xác nhận (TBXN) của thửa đất này.",
        "MISSING_DDK" => "Chưa tìm thấy file Đơn đăng ký (DDK) của thửa đất này.",
        "MISSING_BOTH" => "Chưa tìm thấy cả file TBXN và file DDK của thửa đất này.",
        "TBXN_UNSIGNED" => "File TBXN chưa có chữ ký số PDF.",
        "DDK_UNSIGNED" => "File DDK chưa có chữ ký số PDF.",
        "BOTH_UNSIGNED" => "Cả file TBXN và file DDK đều chưa có chữ ký số PDF.",
        "TBXN_SIGNATURE_INVALID" => "Chữ ký số trong file TBXN không còn nguyên vẹn hoặc không xác minh được.",
        "DDK_SIGNATURE_INVALID" => "Chữ ký số trong file DDK không còn nguyên vẹn hoặc không xác minh được.",
        "BOTH_SIGNATURE_INVALID" => "Chữ ký số trong cả file TBXN và file DDK đều không hợp lệ.",
        "SOURCE_PARCEL_NOT_FOUND" => "Có dữ liệu VBDLIS nhưng không tìm thấy thửa tương ứng trong Excel nguồn.",
        "VBDLIS_PARCEL_NOT_FOUND" => "Có thửa trong Excel nguồn nhưng chưa có dòng tương ứng trong Excel VBDLIS.",
        "DUPLICATE_TBXN" => "Tìm thấy nhiều hơn một file TBXN cho cùng thửa đất.",
        "DUPLICATE_DDK" => "Tìm thấy nhiều hơn một file DDK cho cùng thửa đất.",
        "INVALID_SHEET_IDENTIFIER" => "Số tờ không hợp lệ (bắt buộc là số nguyên dương).",
        "INVALID_PARCEL_IDENTIFIER" => "Số thửa không hợp lệ (bắt buộc là số nguyên dương).",
        "AX_EMPTY" => "Cột Thông tin hồ sơ quét đang để trống.",
        "AX_REFERENCES_MISSING_TBXN" => "Excel có ghi tên TBXN nhưng chưa tìm thấy file TBXN tương ứng.",
        "AX_REFERENCES_MISSING_DDK" => "Excel có ghi tên DDK nhưng chưa tìm thấy file DDK tương ứng.",
        _ => "Cần kiểm tra lại thông tin thửa đất này.",
    }
}

pub fn recommended_action(code: &str) -> &'static str {
    match code {
        "VALID" => "Không cần xử lý.",
        "MISSING_TBXN" => "Bổ sung đúng file TBXN đã ký số cho thửa này.",
        "MISSING_DDK" => "Bổ sung đúng file DDK đã ký số cho thửa này.",
        "MISSING_BOTH" => "Bổ sung đủ file TBXN và DDK đã ký số cho thửa này.",
        "TBXN_UNSIGNED" => "Mở đúng file TBXN đã được ký số, sau đó chọn lại thư mục tài liệu.",
        "DDK_UNSIGNED" => "Mở đúng file DDK đã được ký số, sau đó chọn lại thư mục tài liệu.",
        "BOTH_UNSIGNED" => "Thay cả hai file bằng bản đã được ký số.",
        "TBXN_SIGNATURE_INVALID" => "Đề nghị ký lại TBXN hoặc lấy lại bản PDF đã ký nguyên vẹn.",
        "DDK_SIGNATURE_INVALID" => "Đề nghị ký lại DDK hoặc lấy lại bản PDF đã ký nguyên vẹn.",
        "BOTH_SIGNATURE_INVALID" => "Lấy lại hoặc ký lại cả file TBXN và file DDK.",
        "SOURCE_PARCEL_NOT_FOUND" => "Đối chiếu số tờ, số thửa và chủ hộ; chỉ upload khi thửa có trong nguồn.",
        "VBDLIS_PARCEL_NOT_FOUND" => "Bổ sung các dòng VBDLIS của thửa, gồm đầy đủ thành viên liên quan.",
        "DUPLICATE_TBXN" => "Giữ lại đúng một TBXN của thửa hoặc tách file dư khỏi thư mục kiểm tra.",
        "DUPLICATE_DDK" => "Giữ lại đúng một DDK của thửa hoặc tách file dư khỏi thư mục kiểm tra.",
        "AX_REFERENCES_MISSING_TBXN" => "Bổ sung đúng file TBXN được Excel tham chiếu hoặc sửa tên tham chiếu.",
        "AX_REFERENCES_MISSING_DDK" => "Bổ sung đúng file DDK được Excel tham chiếu hoặc sửa tên tham chiếu.",
        _ => "Kiểm tra lại dữ liệu nguồn và hồ sơ PDF.",
    }
}

pub fn describe_issues(codes: &[String]) -> String {
    codes
        .iter()
        .map(|c| describe_issue(c))
        .collect::<Vec<_>>()
        .join(" ")
}

pub fn recommended_actions(codes: &[String]) -> String {
    codes
        .iter()
        .map(|c| recommended_action(c))
        .collect::<Vec<_>>()
        .join(" ")
}

const MAX_PDF_BYTES: u64 = 104_857_600; // 100 MB

/// Verify embedded PDF `/Type /Sig` CMS/PKCS#7 cryptographic integrity against ByteRange slices.
/// Enforces full-document ByteRange coverage (prevents PDF shadow/trailing incremental attacks)
/// and rejects weak SHA-1 digests.
pub fn validate_pdf_signature(path: &Path) -> SignatureResult {
    if let Ok(meta) = fs::metadata(path) {
        if meta.len() > MAX_PDF_BYTES {
            return SignatureResult {
                status: "SIGNATURE_ERROR".to_string(),
                cryptographic_integrity: false,
                signer_subject: String::new(),
                message: "Tệp PDF vượt quá giới hạn an toàn 100 MB.".to_string(),
            };
        }
    }
    let raw = match fs::read(path) {
        Ok(b) => b,
        Err(e) => {
            return SignatureResult {
                status: "SIGNATURE_ERROR".to_string(),
                cryptographic_integrity: false,
                signer_subject: String::new(),
                message: format!("Không đọc được tệp PDF: {}", e),
            }
        }
    };

    let doc = match Document::load_mem(&raw) {
        Ok(d) => d,
        Err(e) => {
            return SignatureResult {
                status: "SIGNATURE_ERROR".to_string(),
                cryptographic_integrity: false,
                signer_subject: String::new(),
                message: format!("File PDF lỗi cấu trúc: {}", e),
            }
        }
    };

    let mut sig_dicts = Vec::new();
    for (_id, obj) in &doc.objects {
        if let Ok(dict) = obj.as_dict() {
            let is_sig = dict
                .get(b"Type")
                .and_then(|v| v.as_name())
                .map(|n| n == b"Sig")
                .unwrap_or(false);
            if is_sig && dict.has(b"ByteRange") && dict.has(b"Contents") {
                sig_dicts.push(dict);
            }
        }
    }

    if sig_dicts.is_empty() {
        return SignatureResult {
            status: "UNSIGNED".to_string(),
            cryptographic_integrity: false,
            signer_subject: String::new(),
            message: "PDF không có chữ ký số nhúng.".to_string(),
        };
    }

    let mut last_subject = String::new();
    let mut max_covered_end: usize = 0;
    for dict in sig_dicts {
        let br_arr = match dict.get(b"ByteRange").and_then(|o| o.as_array()) {
            Ok(a) if a.len() == 4 => a,
            _ => {
                return SignatureResult {
                    status: "SIGNATURE_INVALID".to_string(),
                    cryptographic_integrity: false,
                    signer_subject: last_subject,
                    message: "ByteRange chữ ký không hợp lệ.".to_string(),
                };
            }
        };
        let vals: Option<Vec<usize>> = br_arr
            .iter()
            .map(|o| match o {
                Object::Integer(i) if *i >= 0 => Some(*i as usize),
                _ => None,
            })
            .collect();
        let Some(br) = vals else {
            return SignatureResult {
                status: "SIGNATURE_INVALID".to_string(),
                cryptographic_integrity: false,
                signer_subject: last_subject,
                message: "Giá trị ByteRange âm hoặc hỏng.".to_string(),
            };
        };

        let (off1, len1, off2, len2) = (br[0], br[1], br[2], br[3]);
        if off1 != 0
            || len1 == 0
            || len2 == 0
            || off1.saturating_add(len1) > raw.len()
            || off2.saturating_add(len2) > raw.len()
            || off2 <= off1.saturating_add(len1)
        {
            return SignatureResult {
                status: "SIGNATURE_INVALID".to_string(),
                cryptographic_integrity: false,
                signer_subject: last_subject,
                message: "ByteRange không hợp lệ hoặc không bao phủ từ đầu tệp PDF.".to_string(),
            };
        }
        max_covered_end = max_covered_end.max(off2.saturating_add(len2));

        let mut signed_bytes = Vec::with_capacity(len1 + len2);
        signed_bytes.extend_from_slice(&raw[off1..off1 + len1]);
        signed_bytes.extend_from_slice(&raw[off2..off2 + len2]);

        let contents_bytes = match dict.get(b"Contents") {
            Ok(Object::String(b, _)) => b.as_slice(),
            _ => {
                return SignatureResult {
                    status: "SIGNATURE_INVALID".to_string(),
                    cryptographic_integrity: false,
                    signer_subject: last_subject,
                    message: "Không đọc được khối Contents PKCS#7.".to_string(),
                };
            }
        };

        // Trim trailing zero padding from PKCS#7 DER buffer if needed
        let cms_ci = match ContentInfo::from_der(contents_bytes) {
            Ok(ci) => ci,
            Err(_) => {
                // DER SEQUENCE length parsing fallback
                if contents_bytes.len() > 4 && contents_bytes[0] == 0x30 {
                    match ContentInfo::from_der(trim_der_padding(contents_bytes)) {
                        Ok(ci) => ci,
                        Err(e) => {
                            return SignatureResult {
                                status: "SIGNATURE_INVALID".to_string(),
                                cryptographic_integrity: false,
                                signer_subject: last_subject,
                                message: format!("CMS/PKCS#7 DER lỗi: {}", e),
                            };
                        }
                    }
                } else {
                    return SignatureResult {
                        status: "SIGNATURE_INVALID".to_string(),
                        cryptographic_integrity: false,
                        signer_subject: last_subject,
                        message: "CMS/PKCS#7 không đúng chuẩn DER.".to_string(),
                    };
                }
            }
        };

        let sd_der = match cms_ci.content.to_der() {
            Ok(d) => d,
            Err(e) => {
                return SignatureResult {
                    status: "SIGNATURE_INVALID".to_string(),
                    cryptographic_integrity: false,
                    signer_subject: last_subject,
                    message: format!("Không giải mã được SignedData: {}", e),
                };
            }
        };
        let signed_data = match SignedData::from_der(&sd_der) {
            Ok(sd) => sd,
            Err(e) => {
                return SignatureResult {
                    status: "SIGNATURE_INVALID".to_string(),
                    cryptographic_integrity: false,
                    signer_subject: last_subject,
                    message: format!("SignedData hỏng: {}", e),
                };
            }
        };

        let certs: Vec<x509_cert::Certificate> = signed_data
            .certificates
            .as_ref()
            .map(|cset| {
                cset.0
                    .iter()
                    .filter_map(|choice| match choice {
                        cms::cert::CertificateChoices::Certificate(cert) => Some(cert.clone()),
                        _ => None,
                    })
                    .collect()
            })
            .unwrap_or_default();

        if let Some(first_cert) = certs.first() {
            last_subject = first_cert.tbs_certificate.subject.to_string();
        }

        let mut verified_any_signer = false;
        for si in signed_data.signer_infos.0.iter() {
            // Compute message digest over signed_bytes according to digest_alg OID (SHA-2 family only)
            let digest_oid = si.digest_alg.oid.to_string();
            let computed_digest: Vec<u8> = match digest_oid.as_str() {
                "2.16.840.1.101.3.4.2.1" => Sha256::digest(&signed_bytes).to_vec(),
                "2.16.840.1.101.3.4.2.2" => Sha384::digest(&signed_bytes).to_vec(),
                "2.16.840.1.101.3.4.2.3" => Sha512::digest(&signed_bytes).to_vec(),
                "1.3.14.3.2.26" => {
                    return SignatureResult {
                        status: "SIGNATURE_INVALID".to_string(),
                        cryptographic_integrity: false,
                        signer_subject: last_subject,
                        message: "Thuật toán băm SHA-1 không còn an toàn, từ chối xác nhận.".to_string(),
                    };
                }
                other => {
                    return SignatureResult {
                        status: "SIGNATURE_INVALID".to_string(),
                        cryptographic_integrity: false,
                        signer_subject: last_subject,
                        message: format!("Thuật toán băm không hỗ trợ: {}", other),
                    };
                }
            };

            let Some(signed_attrs) = si.signed_attrs.as_ref() else {
                continue;
            };
            // Verify messageDigest attribute (OID 1.2.840.113549.1.9.4)
            let mut attr_digest: Option<Vec<u8>> = None;
            for attr in signed_attrs.iter() {
                if attr.oid.to_string() == "1.2.840.113549.1.9.4" {
                    if let Some(val) = attr.values.iter().next() {
                        if let Ok(oct) = der::asn1::OctetString::from_der(&val.to_der().unwrap_or_default()) {
                            attr_digest = Some(oct.as_bytes().to_vec());
                        }
                    }
                }
            }
            if attr_digest.as_deref() != Some(computed_digest.as_slice()) {
                return SignatureResult {
                    status: "SIGNATURE_INVALID".to_string(),
                    cryptographic_integrity: false,
                    signer_subject: last_subject,
                    message: "Nội dung PDF đã bị chỉnh sửa sau khi ký (MessageDigest không khớp).".to_string(),
                };
            }

            // Re-encode signed_attrs with EXPLICIT SET tag (0x31) per RFC 5652 §5.4 for signature verification
            let mut attrs_der = match signed_attrs.to_der() {
                Ok(d) => d,
                Err(_) => continue,
            };
            if !attrs_der.is_empty() {
                attrs_der[0] = 0x31;
            }
            let sig_bytes = si.signature.as_bytes();

            for cert in &certs {
                let spki_der = match cert.tbs_certificate.subject_public_key_info.to_der() {
                    Ok(d) => d,
                    Err(_) => continue,
                };
                if let Ok(rsa_pub) = RsaPublicKey::from_public_key_der(&spki_der) {
                    if let Ok(sig) = pkcs1v15::Signature::try_from(sig_bytes) {
                        let ok = match digest_oid.as_str() {
                            "2.16.840.1.101.3.4.2.1" => pkcs1v15::VerifyingKey::<Sha256>::new(rsa_pub)
                                .verify(&attrs_der, &sig)
                                .is_ok(),
                            "2.16.840.1.101.3.4.2.2" => pkcs1v15::VerifyingKey::<Sha384>::new(rsa_pub)
                                .verify(&attrs_der, &sig)
                                .is_ok(),
                            "2.16.840.1.101.3.4.2.3" => pkcs1v15::VerifyingKey::<Sha512>::new(rsa_pub)
                                .verify(&attrs_der, &sig)
                                .is_ok(),
                            _ => false,
                        };
                        if ok {
                            verified_any_signer = true;
                            break;
                        }
                    }
                }
                if digest_oid == "2.16.840.1.101.3.4.2.1" {
                    if let Ok(ec_pub) = p256::ecdsa::VerifyingKey::from_public_key_der(&spki_der) {
                        use p256::ecdsa::signature::Verifier;
                        if let Ok(sig) = p256::ecdsa::DerSignature::from_bytes(sig_bytes) {
                            if ec_pub.verify(&attrs_der, &sig).is_ok() {
                                verified_any_signer = true;
                                break;
                            }
                        }
                    }
                }
            }
        }

        if !verified_any_signer {
            return SignatureResult {
                status: "SIGNATURE_INVALID".to_string(),
                cryptographic_integrity: false,
                signer_subject: last_subject,
                message: "Không xác minh được chữ ký mật mã với chứng thư đính kèm.".to_string(),
            };
        }
    }

    // Ensure the outermost signature covers up to the end of the PDF (allowing only trailing ASCII whitespace).
    let trailing = &raw[max_covered_end..];
    if !trailing.iter().all(|b| b.is_ascii_whitespace()) {
        return SignatureResult {
            status: "SIGNATURE_INVALID".to_string(),
            cryptographic_integrity: false,
            signer_subject: last_subject,
            message: "Phát hiện dữ liệu chưa được ký nối thêm sau chữ ký số (Incremental/Shadow attack).".to_string(),
        };
    }

    SignatureResult {
        status: "SIGNED_VALID".to_string(),
        cryptographic_integrity: true,
        signer_subject: last_subject,
        message: "Chữ ký số PDF nguyên vẹn và hợp lệ.".to_string(),
    }
}

fn trim_der_padding(buf: &[u8]) -> &[u8] {
    if buf.len() < 4 || buf[0] != 0x30 {
        return buf;
    }
    let len_byte = buf[1];
    let total = if len_byte & 0x80 == 0 {
        2 + (len_byte as usize)
    } else {
        let num_octets = (len_byte & 0x7f) as usize;
        if num_octets == 0 || num_octets > 4 || buf.len() < 2 + num_octets {
            return buf;
        }
        let mut l = 0usize;
        for &b in &buf[2..2 + num_octets] {
            l = (l << 8) | (b as usize);
        }
        2 + num_octets + l
    };
    if total <= buf.len() {
        &buf[..total]
    } else {
        buf
    }
}

fn strip_pdf_suffixes(name: &str) -> String {
    let mut s = Regex::new(r"(?i)\.pdf$").unwrap().replace(name, "").into_owned();
    let re_sig = Regex::new(r"(?i)\.(?:signed|ldsigned|lsigned)$").unwrap();
    while re_sig.is_match(&s) {
        s = re_sig.replace(&s, "").into_owned();
    }
    s
}

#[derive(Debug, Clone)]
struct ScannedPdf {
    path: String,
    kind: String, // "TBXN" | "DDK"
    sig: SignatureResult,
}

fn parse_pdf_parcel(path: &Path, hint_kind: Option<&str>) -> Option<(String, String, String)> {
    let fname = path.file_name().and_then(|s| s.to_str()).unwrap_or("");
    let base = strip_pdf_suffixes(fname);

    let re_proj = Regex::new(r"(?i)^(?P<body>.+?)-(?P<kind>TBXN|DDK)$").unwrap();
    if let Some(c) = re_proj.captures(&base) {
        let kind = c.name("kind").unwrap().as_str().to_ascii_uppercase();
        let parts: Vec<&str> = c.name("body").unwrap().as_str().split('_').filter(|s| !s.is_empty()).collect();
        if parts.len() >= 3 && matches!(parts[0].to_ascii_uppercase().as_str(), "CHUACOGIAY" | "CHUACAPGIAY") {
            let sheet = normalize_land_identifier(parts[parts.len() - 2]);
            let parcel = normalize_land_identifier(parts[parts.len() - 1]);
            if !sheet.is_empty() && !parcel.is_empty() {
                return Some((kind, sheet, parcel));
            }
        }
    }

    let re_type = Regex::new(r"(?i)(?:^|[-_.\s])(TBXN|DDK)(?:$|[-_.\s])").unwrap();
    let kind = re_type
        .captures(&base)
        .map(|c| c.get(1).unwrap().as_str().to_ascii_uppercase())
        .or_else(|| hint_kind.map(|k| k.to_ascii_uppercase()))
        .unwrap_or_else(|| "UNKNOWN".to_string());
    let re_generic = Regex::new(
        r"(?i)(?:^|[_\s-])(?:to|tờ)(?:[_\s-]*(?:so|số|ban[_\s-]*do|bản[_\s-]*đồ))?[_\s-]*(?P<sheet>[0-9]+).*?(?:thua|thửa)(?:[_\s-]*(?:so|số|dat|đất))?[_\s-]*(?P<parcel>[0-9]+)"
    ).unwrap();
    if let Some(c) = re_generic.captures(&fold_vietnamese(&base)) {
        let s = normalize_land_identifier(c.name("sheet").unwrap().as_str());
        let p = normalize_land_identifier(c.name("parcel").unwrap().as_str());
        if !s.is_empty() && !p.is_empty() && kind != "UNKNOWN" {
            return Some((kind, s, p));
        }
    }
    if let Some(hk) = hint_kind {
        let parts: Vec<&str> = base.split('_').filter(|s| !s.is_empty()).collect();
        if parts.len() >= 2 {
            let s = normalize_land_identifier(parts[parts.len() - 2]);
            let p = normalize_land_identifier(parts[parts.len() - 1]);
            if !s.is_empty() && !p.is_empty() {
                return Some((hk.to_ascii_uppercase(), s, p));
            }
        }
    }
    None
}

pub fn run_vbdlis_validation(cfg: &ValidationRunConfig) -> Result<ValidationSummary, String> {
    let upload_path = safe_existing_path(&cfg.upload_excel).map_err(|e| e.to_string())?;
    let report_path = safe_output_path(&cfg.output_report_path).map_err(|e| e.to_string())?;

    let mut scan_roots: Vec<(std::path::PathBuf, Option<&str>)> = Vec::new();
    if let Some(d) = &cfg.tbxn_dir {
        if !d.trim().is_empty() {
            scan_roots.push((safe_existing_path(d).map_err(|e| e.to_string())?, Some("TBXN")));
        }
    }
    if let Some(d) = &cfg.ddk_dir {
        if !d.trim().is_empty() {
            let p = safe_existing_path(d).map_err(|e| e.to_string())?;
            if !scan_roots.iter().any(|(existing, _)| existing == &p) {
                scan_roots.push((p, Some("DDK")));
            }
        }
    }
    if scan_roots.is_empty() {
        scan_roots.push((safe_existing_path(&cfg.docs_dir).map_err(|e| e.to_string())?, None));
    }

    let upload_start = cfg.upload_header_row_2.unwrap_or(cfg.upload_header_row) + 1;
    let upload_rows = read_excel_rows(&upload_path, &cfg.upload_sheet, upload_start)?;

    let u_sheet_col = cfg.upload_columns.get("sheet").cloned().unwrap_or_default().to_ascii_uppercase();
    let u_parcel_col = cfg.upload_columns.get("parcel").cloned().unwrap_or_default().to_ascii_uppercase();
    let u_person_col = cfg.upload_columns.get("person").cloned().unwrap_or_default().to_ascii_uppercase();
    let u_combined_col = cfg.upload_columns.get("combined").cloned().unwrap_or_default().to_ascii_uppercase();

    let mut upload_parcels: HashMap<(String, String), (String, Vec<String>, Vec<usize>)> = HashMap::new();
    for (rnum, map) in upload_rows {
        let s = normalize_land_identifier(map.get(&u_sheet_col).map(|v| v.as_str()).unwrap_or(""));
        let p = normalize_land_identifier(map.get(&u_parcel_col).map(|v| v.as_str()).unwrap_or(""));
        if s.is_empty() || p.is_empty() {
            continue;
        }
        let owner = normalize_whitespace(map.get(&u_person_col).map(|v| v.as_str()).unwrap_or(""));
        let ax = normalize_whitespace(map.get(&u_combined_col).map(|v| v.as_str()).unwrap_or(""));
        let entry = upload_parcels.entry((s, p)).or_insert_with(|| (owner, Vec::new(), Vec::new()));
        if !ax.is_empty() {
            entry.1.push(ax);
        }
        entry.2.push(rnum);
    }

    let mut source_parcels: HashMap<(String, String), String> = HashMap::new();
    if cfg.validation_mode == "full" {
        if let (Some(src_p), Some(src_s), Some(src_h)) = (&cfg.source_excel, &cfg.source_sheet, cfg.source_header_row) {
            let spath = safe_existing_path(src_p).map_err(|e| e.to_string())?;
            let srows = read_excel_rows(&spath, src_s, src_h + 1)?;
            let sc_sheet = cfg.source_columns.get("sheet").cloned().unwrap_or_default().to_ascii_uppercase();
            let sc_parcel = cfg.source_columns.get("parcel").cloned().unwrap_or_default().to_ascii_uppercase();
            let sc_owner = cfg.source_columns.get("owner").cloned().unwrap_or_default().to_ascii_uppercase();
            for (_r, map) in srows {
                let s = normalize_land_identifier(map.get(&sc_sheet).map(|v| v.as_str()).unwrap_or(""));
                let p = normalize_land_identifier(map.get(&sc_parcel).map(|v| v.as_str()).unwrap_or(""));
                if !s.is_empty() && !p.is_empty() {
                    let owner = normalize_whitespace(map.get(&sc_owner).map(|v| v.as_str()).unwrap_or(""));
                    source_parcels.entry((s, p)).or_insert(owner);
                }
            }
        }
    }

    let mut pdfs_by_parcel: HashMap<(String, String), Vec<ScannedPdf>> = HashMap::new();
    let mut seen_pdf_paths: HashSet<String> = HashSet::new();
    for (root, hint_kind) in &scan_roots {
        let walker = if cfg.recursive {
            WalkDir::new(root)
        } else {
            WalkDir::new(root).max_depth(1)
        };
        for entry in walker.into_iter().filter_map(|e| e.ok()) {
            if !entry.file_type().is_file() {
                continue;
            }
            let p = entry.path();
            if !p.extension().and_then(|s| s.to_str()).map(|s| s.eq_ignore_ascii_case("pdf")).unwrap_or(false) {
                continue;
            }
            let p_str = p.display().to_string();
            if !seen_pdf_paths.insert(p_str.clone()) {
                continue;
            }
            if let Some((kind, sheet, parcel)) = parse_pdf_parcel(p, *hint_kind) {
                let sig = validate_pdf_signature(p);
                pdfs_by_parcel.entry((sheet, parcel)).or_default().push(ScannedPdf {
                    path: p_str,
                    kind,
                    sig,
                });
            }
        }
    }

    let mut all_keys: HashSet<(String, String)> = HashSet::new();
    all_keys.extend(upload_parcels.keys().cloned());
    all_keys.extend(source_parcels.keys().cloned());
    let mut sorted_keys: Vec<(String, String)> = all_keys.into_iter().collect();
    sorted_keys.sort();

    let mut items = Vec::with_capacity(sorted_keys.len());
    for (sheet, parcel) in sorted_keys {
        let mut issues = Vec::new();
        let in_upload = upload_parcels.get(&(sheet.clone(), parcel.clone()));
        let in_source = source_parcels.get(&(sheet.clone(), parcel.clone()));

        if cfg.validation_mode == "full" {
            if in_source.is_none() {
                issues.push("SOURCE_PARCEL_NOT_FOUND".to_string());
            }
            if in_upload.is_none() {
                issues.push("VBDLIS_PARCEL_NOT_FOUND".to_string());
            }
        }

        let docs = pdfs_by_parcel.get(&(sheet.clone(), parcel.clone())).cloned().unwrap_or_default();
        let tbxns: Vec<&ScannedPdf> = docs.iter().filter(|d| d.kind == "TBXN").collect();
        let ddks: Vec<&ScannedPdf> = docs.iter().filter(|d| d.kind == "DDK").collect();

        if tbxns.is_empty() && ddks.is_empty() {
            issues.push("MISSING_BOTH".to_string());
        } else if tbxns.is_empty() {
            issues.push("MISSING_TBXN".to_string());
        } else if ddks.is_empty() {
            issues.push("MISSING_DDK".to_string());
        }

        if tbxns.len() > 1 {
            issues.push("DUPLICATE_TBXN".to_string());
        }
        if ddks.len() > 1 {
            issues.push("DUPLICATE_DDK".to_string());
        }

        if let Some(t) = tbxns.first() {
            if t.sig.status == "UNSIGNED" {
                issues.push("TBXN_UNSIGNED".to_string());
            } else if t.sig.status != "SIGNED_VALID" {
                issues.push("TBXN_SIGNATURE_INVALID".to_string());
            }
        }
        if let Some(d) = ddks.first() {
            if d.sig.status == "UNSIGNED" {
                issues.push("DDK_UNSIGNED".to_string());
            } else if d.sig.status != "SIGNED_VALID" {
                issues.push("DDK_SIGNATURE_INVALID".to_string());
            }
        }

        if !u_combined_col.is_empty() {
            if let Some((_, ax_list, _)) = in_upload {
                let ax_joined = ax_list.join(" | ");
                let ax_folded = ax_joined.to_ascii_lowercase();
                if ax_joined.trim().is_empty() {
                    issues.push("AX_EMPTY".to_string());
                } else {
                    if ax_folded.contains("tbxn") && tbxns.is_empty() {
                        issues.push("AX_REFERENCES_MISSING_TBXN".to_string());
                    }
                    if ax_folded.contains("ddk") && ddks.is_empty() {
                        issues.push("AX_REFERENCES_MISSING_DDK".to_string());
                    }
                }
            }
        }

        let owner = in_upload
            .map(|(o, _, _)| o.clone())
            .or_else(|| in_source.cloned())
            .unwrap_or_default();
        let row_nums = in_upload.map(|(_, _, rows)| rows.clone()).unwrap_or_default();
        let (status, readiness) = if issues.is_empty() {
            issues.push("VALID".to_string());
            ("VALID".to_string(), "READY_TO_UPLOAD".to_string())
        } else {
            let only_unsigned = !issues.is_empty()
                && issues
                    .iter()
                    .all(|i| i == "TBXN_UNSIGNED" || i == "DDK_UNSIGNED" || i == "BOTH_UNSIGNED");
            (
                "ISSUE".to_string(),
                if only_unsigned {
                    "NEED_SIGNATURE".to_string()
                } else {
                    "MISSING_OR_INVALID".to_string()
                },
            )
        };

        items.push(ParcelValidationItem {
            sheet,
            parcel,
            owner,
            upload_rows: row_nums,
            status,
            readiness,
            description: describe_issues(&issues),
            recommendation: recommended_actions(&issues),
            issues,
            tbxn_file: tbxns.first().map(|d| d.path.clone()).unwrap_or_default(),
            ddk_file: ddks.first().map(|d| d.path.clone()).unwrap_or_default(),
        });
    }

    let valid_parcels = items.iter().filter(|i| i.status == "VALID").count();
    let issue_parcels = items.len() - valid_parcels;
    let ready_to_upload = items.iter().filter(|i| i.readiness == "READY_TO_UPLOAD").count();
    let need_signature = items.iter().filter(|i| i.readiness == "NEED_SIGNATURE").count();
    let missing_or_invalid = items.iter().filter(|i| i.readiness == "MISSING_OR_INVALID").count();

    let mut wb = Workbook::new();
    let bold = Format::new().set_bold();
    let write_sheet = |wb: &mut Workbook, sheet_name: &str, rows: Vec<&ParcelValidationItem>| -> Result<(), String> {
        let ws = wb.add_worksheet();
        let _ = ws.set_name(sheet_name);
        for (c, h) in ["Số tờ", "Số thửa", "Chủ sử dụng", "Phân loại", "Trạng thái", "Vấn đề", "Hướng xử lý"].iter().enumerate() {
            ws.write_string_with_format(0, c as u16, *h, &bold).map_err(|e| e.to_string())?;
        }
        for (i, item) in rows.iter().enumerate() {
            let r = (i + 1) as u32;
            ws.write_string(r, 0, sanitize_excel_cell(&item.sheet)).map_err(|e| e.to_string())?;
            ws.write_string(r, 1, sanitize_excel_cell(&item.parcel)).map_err(|e| e.to_string())?;
            ws.write_string(r, 2, sanitize_excel_cell(&item.owner)).map_err(|e| e.to_string())?;
            ws.write_string(r, 3, &item.readiness).map_err(|e| e.to_string())?;
            ws.write_string(r, 4, &item.status).map_err(|e| e.to_string())?;
            ws.write_string(r, 5, sanitize_excel_cell(&item.description)).map_err(|e| e.to_string())?;
            ws.write_string(r, 6, sanitize_excel_cell(&item.recommendation)).map_err(|e| e.to_string())?;
        }
        Ok(())
    };
    write_sheet(&mut wb, "KetQuaDoiSoat", items.iter().collect())?;
    write_sheet(&mut wb, "SanSangUpload", items.iter().filter(|i| i.readiness == "READY_TO_UPLOAD").collect())?;
    if cfg.separate_unsigned {
        write_sheet(&mut wb, "CanKySo", items.iter().filter(|i| i.readiness == "NEED_SIGNATURE").collect())?;
    }
    write_sheet(&mut wb, "ThieuHoacLoi", items.iter().filter(|i| i.readiness == "MISSING_OR_INVALID").collect())?;

    let buf = wb.save_to_buffer().map_err(|e| e.to_string())?;
    atomic_write(&report_path, &buf).map_err(|e| e.to_string())?;

    let mut package_dir = String::new();
    let mut ready_excel = String::new();
    let mut need_signature_excel = String::new();
    let mut invalid_excel = String::new();
    let mut document_complete_excel = String::new();
    let mut document_actions_dir = String::new();

    if cfg.export_package {
        let base_parent = report_path.parent().unwrap_or_else(|| Path::new("."));
        let stamp = chrono::Local::now().format("%Y%m%d_%H%M%S");
        let pkg = base_parent.join(format!("VBDLIS_KetQua_{}", stamp));
        fs::create_dir_all(&pkg).map_err(|e| e.to_string())?;

        let start_col_str = if cfg.export_start.trim().is_empty() { "A" } else { cfg.export_start.trim() };
        let end_col_str = if cfg.export_end.trim().is_empty() { "AZ" } else { cfg.export_end.trim() };
        let start_col = col_letter_to_index(start_col_str)?;
        let end_col = col_letter_to_index(end_col_str)?;
        if start_col > end_col {
            return Err("Cột bắt đầu xuất phải đứng trước cột kết thúc.".to_string());
        }
        let header_end = cfg.upload_header_row_2.unwrap_or(cfg.upload_header_row).max(1);

        let mut row_to_item: HashMap<usize, &ParcelValidationItem> = HashMap::new();
        let mut ready_rows = Vec::new();
        let mut need_sig_rows = Vec::new();
        let mut invalid_rows = Vec::new();
        let mut doc_complete_rows = Vec::new();
        for it in &items {
            for &r in &it.upload_rows {
                row_to_item.insert(r, it);
            }
            if it.readiness == "READY_TO_UPLOAD" {
                ready_rows.extend(&it.upload_rows);
            } else if it.readiness == "NEED_SIGNATURE" {
                need_sig_rows.extend(&it.upload_rows);
            } else {
                invalid_rows.extend(&it.upload_rows);
            }
            if !it.tbxn_file.is_empty() && !it.ddk_file.is_empty() {
                doc_complete_rows.extend(&it.upload_rows);
            }
        }
        ready_rows.sort_unstable();
        ready_rows.dedup();
        need_sig_rows.sort_unstable();
        need_sig_rows.dedup();
        invalid_rows.sort_unstable();
        invalid_rows.dedup();
        doc_complete_rows.sort_unstable();
        doc_complete_rows.dedup();

        let src_book = umya_spreadsheet::reader::xlsx::read(&upload_path)
            .map_err(|e| format!("Không đọc được workbook VBDLIS gốc để tách file: {}", e))?;

        let p_ready = pkg.join("VBDLIS_READY_TO_UPLOAD.xlsx");
        write_split_upload_excel(&src_book, &cfg.upload_sheet, header_end, start_col, end_col, &ready_rows, &row_to_item, false, &p_ready)?;
        let p_need = pkg.join("VBDLIS_NEED_SIGNATURE.xlsx");
        write_split_upload_excel(&src_book, &cfg.upload_sheet, header_end, start_col, end_col, &need_sig_rows, &row_to_item, true, &p_need)?;
        let p_inv = pkg.join("VBDLIS_MISSING_OR_INVALID.xlsx");
        write_split_upload_excel(&src_book, &cfg.upload_sheet, header_end, start_col, end_col, &invalid_rows, &row_to_item, true, &p_inv)?;
        let p_comp = pkg.join("VBDLIS_DOCUMENT_COMPLETE.xlsx");
        write_split_upload_excel(&src_book, &cfg.upload_sheet, header_end, start_col, end_col, &doc_complete_rows, &row_to_item, false, &p_comp)?;

        let actions_root = pkg.join("DOCUMENT_ACTIONS");
        copy_action_documents(&items, &actions_root)?;

        package_dir = pkg.display().to_string();
        ready_excel = p_ready.display().to_string();
        need_signature_excel = p_need.display().to_string();
        invalid_excel = p_inv.display().to_string();
        document_complete_excel = p_comp.display().to_string();
        document_actions_dir = actions_root.display().to_string();
    }

    Ok(ValidationSummary {
        total_parcels: items.len(),
        valid_parcels,
        issue_parcels,
        ready_to_upload,
        need_signature,
        missing_or_invalid,
        items,
        report_path: report_path.display().to_string(),
        package_dir,
        ready_excel,
        need_signature_excel,
        invalid_excel,
        document_complete_excel,
        document_actions_dir,
    })
}

fn write_split_upload_excel(
    src_book: &umya_spreadsheet::Spreadsheet,
    sheet_name: &str,
    header_end: usize,
    start_col: usize,
    end_col: usize,
    row_numbers: &[usize],
    row_to_item: &HashMap<usize, &ParcelValidationItem>,
    diagnostics: bool,
    target_path: &Path,
) -> Result<(), String> {
    let src_ws = src_book
        .get_sheet_by_name(sheet_name)
        .ok_or_else(|| format!("Không tìm thấy sheet '{}' trong file VBDLIS.", sheet_name))?;
    let mut dst_book = umya_spreadsheet::new_file();
    let dst_ws = dst_book.get_sheet_mut(&0).ok_or("Không tạo được sheet đích.")?;
    let safe_title: String = sheet_name.chars().take(31).collect();
    let _ = dst_ws.set_name(&safe_title);

    for r in 1..=header_end {
        for c in start_col..=end_col {
            let tc = (c - start_col + 1) as u32;
            if let Some(cell) = src_ws.get_cell((c as u32, r as u32)) {
                let dst_cell = dst_ws.get_cell_mut((tc, r as u32));
                dst_cell.set_value(cell.get_value());
                *dst_cell.get_style_mut() = cell.get_style().clone();
            }
        }
    }
    let diag_start = (end_col - start_col + 2) as u32;
    if diagnostics {
        let diag_headers = ["Phân loại", "Trạng thái", "Vấn đề", "Hướng xử lý", "Mã lỗi", "File TBXN", "File DDK", "Dòng gốc"];
        for (idx, h) in diag_headers.iter().enumerate() {
            let cell = dst_ws.get_cell_mut((diag_start + idx as u32, header_end as u32));
            cell.set_value(*h);
            cell.get_style_mut().get_font_mut().set_bold(true);
        }
    }

    for (i, &src_row) in row_numbers.iter().enumerate() {
        let dst_row = (header_end + 1 + i) as u32;
        for c in start_col..=end_col {
            let tc = (c - start_col + 1) as u32;
            if let Some(cell) = src_ws.get_cell((c as u32, src_row as u32)) {
                let dst_cell = dst_ws.get_cell_mut((tc, dst_row));
                dst_cell.set_value(cell.get_value());
                *dst_cell.get_style_mut() = cell.get_style().clone();
            }
        }
        if diagnostics {
            if let Some(item) = row_to_item.get(&src_row) {
                let vals = [
                    item.readiness.clone(),
                    item.status.clone(),
                    sanitize_excel_cell(&item.description),
                    sanitize_excel_cell(&item.recommendation),
                    item.issues.join(" | "),
                    sanitize_excel_cell(&item.tbxn_file),
                    sanitize_excel_cell(&item.ddk_file),
                    src_row.to_string(),
                ];
                for (idx, v) in vals.iter().enumerate() {
                    dst_ws.get_cell_mut((diag_start + idx as u32, dst_row)).set_value(v);
                }
            }
        }
    }

    let parent = target_path.parent().unwrap_or_else(|| Path::new("."));
    let tmp = tempfile::NamedTempFile::new_in(parent).map_err(|e| e.to_string())?;
    umya_spreadsheet::writer::xlsx::write(&dst_book, tmp.path())
        .map_err(|e| format!("Lỗi ghi file Excel tách {}: {}", target_path.display(), e))?;
    let bytes = fs::read(tmp.path()).map_err(|e| e.to_string())?;
    atomic_write(target_path, &bytes).map_err(|e| e.to_string())
}

fn copy_action_documents(items: &[ParcelValidationItem], root: &Path) -> Result<(), String> {
    let categories = [
        "NEED_SIGNATURE/TBXN_UNSIGNED",
        "NEED_SIGNATURE/DDK_UNSIGNED",
        "NEED_SIGNATURE/BOTH_UNSIGNED",
        "MISSING_DOCUMENTS/MISSING_TBXN",
        "MISSING_DOCUMENTS/MISSING_DDK",
        "INVALID_SIGNATURE",
        "DUPLICATE_DOCUMENT",
    ];
    for cat in categories {
        fs::create_dir_all(root.join(cat)).map_err(|e| e.to_string())?;
    }
    let mut copied: HashSet<(String, String)> = HashSet::new();
    for item in items {
        if item.readiness == "READY_TO_UPLOAD" {
            continue;
        }
        let mut to_copy: Vec<(&str, &str)> = Vec::new();
        let has = |code: &str| item.issues.iter().any(|i| i == code);
        if item.readiness == "NEED_SIGNATURE" {
            let t_un = has("TBXN_UNSIGNED");
            let d_un = has("DDK_UNSIGNED");
            if t_un && d_un {
                if !item.tbxn_file.is_empty() { to_copy.push(("NEED_SIGNATURE/BOTH_UNSIGNED", &item.tbxn_file)); }
                if !item.ddk_file.is_empty() { to_copy.push(("NEED_SIGNATURE/BOTH_UNSIGNED", &item.ddk_file)); }
            } else if t_un && !item.tbxn_file.is_empty() {
                to_copy.push(("NEED_SIGNATURE/TBXN_UNSIGNED", &item.tbxn_file));
            } else if d_un && !item.ddk_file.is_empty() {
                to_copy.push(("NEED_SIGNATURE/DDK_UNSIGNED", &item.ddk_file));
            }
        } else {
            if has("MISSING_DDK") && !item.tbxn_file.is_empty() {
                to_copy.push(("MISSING_DOCUMENTS/MISSING_DDK", &item.tbxn_file));
            }
            if has("MISSING_TBXN") && !item.ddk_file.is_empty() {
                to_copy.push(("MISSING_DOCUMENTS/MISSING_TBXN", &item.ddk_file));
            }
            if has("TBXN_SIGNATURE_INVALID") && !item.tbxn_file.is_empty() {
                to_copy.push(("INVALID_SIGNATURE", &item.tbxn_file));
            }
            if has("DDK_SIGNATURE_INVALID") && !item.ddk_file.is_empty() {
                to_copy.push(("INVALID_SIGNATURE", &item.ddk_file));
            }
            if has("DUPLICATE_TBXN") && !item.tbxn_file.is_empty() {
                to_copy.push(("DUPLICATE_DOCUMENT", &item.tbxn_file));
            }
            if has("DUPLICATE_DDK") && !item.ddk_file.is_empty() {
                to_copy.push(("DUPLICATE_DOCUMENT", &item.ddk_file));
            }
        }
        for (cat, src_str) in to_copy {
            let src = Path::new(src_str);
            if !src.is_file() {
                continue;
            }
            if let Some(fname) = src.file_name().and_then(|s| s.to_str()) {
                let dst = root.join(cat).join(fname);
                if copied.insert((src_str.to_string(), dst.display().to_string())) {
                    let _ = fs::copy(src, &dst);
                }
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::tools::land_id::read_excel_headers;

    #[test]
    fn test_two_level_headers_and_guidance() {
        let dir = tempfile::tempdir().unwrap();
        let p = dir.path().join("two-level.xlsx");
        let mut book = umya_spreadsheet::new_file();
        let ws = book.get_sheet_mut(&0).unwrap();
        let _ = ws.set_name("Data");
        ws.get_cell_mut((1, 1)).set_value("Hộ gia đình");
        ws.add_merge_cells("A1:B1");
        ws.get_cell_mut((1, 2)).set_value("Tên chủ hộ");
        ws.get_cell_mut((2, 2)).set_value("Mã hộ");
        ws.get_cell_mut((1, 3)).set_value("Nguyễn Văn A");
        ws.get_cell_mut((2, 3)).set_value("H001");
        umya_spreadsheet::writer::xlsx::write(&book, &p).unwrap();

        let hdrs = read_excel_headers(&p, "Data", 1, Some(2)).unwrap();
        assert_eq!(hdrs[1].label, "Hộ gia đình — Mã hộ");
        assert!(describe_issue("MISSING_DDK").contains("Chưa tìm thấy file Đơn đăng ký"));
        assert!(recommended_action("MISSING_DDK").contains("Bổ sung đúng file DDK"));
    }

    #[test]
    fn test_real_pdf_signature_verification_via_python_pyhanko() {
        let dir = tempfile::tempdir().unwrap();
        let unsigned = dir.path().join("unsigned.pdf");
        let mut doc = Document::with_version("1.4");
        let pages_id = doc.new_object_id();
        let mut page_dict = lopdf::Dictionary::new();
        page_dict.set("Type", Object::Name(b"Page".to_vec()));
        page_dict.set("Parent", Object::Reference(pages_id));
        page_dict.set("MediaBox", Object::Array(vec![0.into(), 0.into(), 200.into(), 200.into()]));
        let page_id = doc.add_object(page_dict);

        let mut pages_dict = lopdf::Dictionary::new();
        pages_dict.set("Type", Object::Name(b"Pages".to_vec()));
        pages_dict.set("Count", Object::Integer(1));
        pages_dict.set("Kids", Object::Array(vec![Object::Reference(page_id)]));
        doc.objects.insert(pages_id, Object::Dictionary(pages_dict));

        let mut catalog_dict = lopdf::Dictionary::new();
        catalog_dict.set("Type", Object::Name(b"Catalog".to_vec()));
        catalog_dict.set("Pages", Object::Reference(pages_id));
        let catalog_id = doc.add_object(catalog_dict);
        doc.trailer.set("Root", catalog_id);
        doc.save(&unsigned).unwrap();

        let res = validate_pdf_signature(&unsigned);
        assert_eq!(res.status, "UNSIGNED");
        assert!(!res.cryptographic_integrity);

        assert_eq!(
            parse_pdf_parcel(Path::new("10_300.pdf"), Some("TBXN")),
            Some(("TBXN".to_string(), "10".to_string(), "300".to_string()))
        );
    }
}
