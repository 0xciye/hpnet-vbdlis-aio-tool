from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from tools.vbdlis_excel_builder.models import DocumentTemplate, MappingProfile
from tools.vbdlis_excel_builder.utils.text import is_blank, safe_template_replace


INVALID_WINDOWS_FILENAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
PLACEHOLDER = re.compile(r"\{\{([A-Z_]+)\}\}|\{([A-Z_]+)\}")


@dataclass(slots=True)
class DocumentResolution:
    name: str
    required: bool
    pattern: str
    filename: str = ""
    included: bool = False
    exists: bool | None = None
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "required": self.required,
            "pattern": self.pattern,
            "filename": self.filename,
            "included": self.included,
            "exists": self.exists,
            "reason": self.reason,
        }


def sanitize_filename(value: str) -> str:
    """Return a Windows-safe basename while preserving Unicode, case and spaces."""
    normalized = unicodedata.normalize("NFC", str(value)).strip()
    normalized = INVALID_WINDOWS_FILENAME.sub("_", normalized).rstrip(" .")
    return normalized


def missing_placeholders(pattern: str, values: dict[str, Any]) -> list[str]:
    names = [left or right for left, right in PLACEHOLDER.findall(pattern)]
    return sorted({name for name in names if is_blank(values.get(name))})


class FilePatternResolver:
    """Resolve generic document patterns using values from one Excel row."""

    @staticmethod
    def resolve_pattern(pattern: str, values: dict[str, Any]) -> str:
        missing = missing_placeholders(pattern, values)
        if missing:
            raise ValueError("Thiếu dữ liệu cho biến: " + ", ".join(f"{{{{{name}}}}}" for name in missing))
        filename = sanitize_filename(safe_template_replace(pattern, values))
        if not filename:
            raise ValueError("Pattern tạo ra tên file rỗng.")
        return filename

    def resolve_document(
        self,
        document: DocumentTemplate,
        values: dict[str, Any],
    ) -> DocumentResolution:
        pattern = document.primary_pattern if not is_blank(values.get("GCN")) else document.fallback_pattern
        result = DocumentResolution(document.name, document.required, pattern)
        if is_blank(pattern):
            result.reason = "Chưa cấu hình primary pattern." if not is_blank(values.get("GCN")) else "Chưa cấu hình fallback pattern."
            return result
        try:
            result.filename = self.resolve_pattern(pattern, values)
        except ValueError as exc:
            result.reason = str(exc)
            return result

        result.included = True
        return result

    def resolve(self, profile: MappingProfile, values: dict[str, Any]) -> list[DocumentResolution]:
        return [
            self.resolve_document(document, values)
            for document in profile.documents
            if document.enabled
        ]

    @staticmethod
    def joined(results: list[DocumentResolution]) -> str:
        return ", ".join(result.filename for result in results if result.included)
