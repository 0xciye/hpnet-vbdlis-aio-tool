from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Any


SAFE_PLACEHOLDERS = {
    "PREFIX",
    "MA_XA",
    "SO_TO",
    "SO_THUA",
    "HO_TEN",
    "CCCD",
    "DIA_CHI",
    "XU_DONG",
    "STT",
    "GCN",
    # Vietnamese UI aliases. Existing profile placeholders remain valid.
    "MADVHC",
    "SOTO",
    "SOTHUA",
}


def is_blank(value: Any) -> bool:
    if value is None:
        return True
    text = str(value).strip()
    return text == "" or text.casefold() in {"nan", "none", "null"}


def normalize_whitespace(value: Any) -> str:
    if is_blank(value):
        return ""
    return " ".join(str(value).replace("\u00a0", " ").split())


def normalize_name(value: Any, uppercase: bool = True) -> str:
    text = unicodedata.normalize("NFC", normalize_whitespace(value))
    return text.upper() if uppercase else text


def is_summary_label(value: Any) -> bool:
    """Match complete total labels, never arbitrary names containing 'Tổng'."""
    text = unicodedata.normalize("NFC", normalize_whitespace(value)).casefold()
    text = re.sub(r"\s*\(\s*m[2²]\s*\)\s*$", "", text)
    text = normalize_whitespace(re.sub(r"[.:;,\-–—_=]+", " ", text))
    # Match complete aggregate labels only. A real name such as 'Tống Công'
    # or 'Nguyễn Văn Tổng' must remain a person.
    return text in {
        "tổng", "tong", "tổng dt", "tong dt", "tổng d t", "tong d t",
        "tổng diện tích", "tong dien tich", "tổng cộng", "tong cong",
        "cộng dt", "cong dt", "cộng diện tích", "cong dien tich",
    }


def excel_identifier(value: Any) -> str:
    if is_blank(value):
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    text = normalize_whitespace(value)
    if re.fullmatch(r"[+-]?\d+\.0+", text):
        return text.split(".", 1)[0]
    return text


def normalize_cccd(value: Any) -> tuple[str, bool]:
    text = excel_identifier(value).replace(" ", "")
    if not text:
        return "", False
    if re.fullmatch(r"[0-9]{9}(?:[0-9]{3})?", text):
        return text, True
    return text, False


def normalize_area(value: Any) -> Any:
    if is_blank(value):
        return ""
    if isinstance(value, (int, float)):
        return value
    text = normalize_whitespace(value)
    try:
        number = Decimal(text.replace(",", "."))
        return int(number) if number == number.to_integral() else float(number)
    except (InvalidOperation, ValueError):
        return text


def safe_template_replace(template: str, values: dict[str, Any]) -> str:
    """Replace both legacy ``{NAME}`` and UI-friendly ``{{NAME}}`` tokens."""
    token = re.compile(r"\{\{([A-Z_]+)\}\}|\{([A-Z_]+)\}")

    def replace(match: re.Match[str]) -> str:
        field_name = match.group(1) or match.group(2)
        if field_name not in SAFE_PLACEHOLDERS:
            raise ValueError(f"Biến không được hỗ trợ: {{{{{field_name}}}}}")
        value = values.get(field_name, "")
        return "" if value is None else str(value)

    resolved = token.sub(replace, str(template))
    if "{" in resolved or "}" in resolved:
        raise ValueError("Template chứa dấu ngoặc hoặc biểu thức không hợp lệ.")
    return resolved


def infer_gender_from_cccd(cccd: str) -> str:
    """Infer gender from the century/gender marker of a 12-digit CCCD."""
    if not isinstance(cccd, str) or not re.fullmatch(r"[0-9]{12}", cccd):
        return ""
    marker = cccd[3]
    if marker in {"0", "2"}:
        return "Nam"
    if marker in {"1", "3"}:
        return "Nữ"
    return ""
