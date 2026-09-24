from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from tools.notice_builder.core.renderer import WordTemplate

from .models import RegistrationRecord
from .recognition import folded


@dataclass(frozen=True)
class TemplateInspection:
    path: str
    placeholders: tuple[str, ...]
    required_suggestions: dict[str, str]


class TemplateInspector:
    def inspect(self, path: str | Path) -> TemplateInspection:
        template = WordTemplate(path, required_tokens=())
        placeholders = tuple(sorted(template.tokens))
        suggestions: dict[str, str] = {}
        aliases = {
            "HOUSEHOLD_ID": ("stt", "ma ho", "ma chu"),
            "FULL_NAME": ("ho ten", "ho ten chu ho", "ten chu ho"),
            "BIRTH_DATE": ("ngay sinh", "nam sinh"),
            "IDENTITY_NUMBER": ("cccd", "so cccd", "cmnd"),
            "MAP_SHEET_NUMBER": ("so to", "to ban do", "map sheet"),
            "PARCEL_NUMBER_PRIMARY": ("so thua", "thua"),
            "AREA": ("dien tich", "dt", "area"),
            "FIELD_NAME": ("xu dong", "dia danh", "vi tri"),
        }
        for field, names in aliases.items():
            for token in placeholders:
                token_folded = folded(token.replace("_", " "))
                if any(folded(name) == token_folded or folded(name) in token_folded for name in names):
                    suggestions[field] = token
                    break
        return TemplateInspection(str(Path(path).resolve()), placeholders, suggestions)


class PlaceholderMappingService:
    def confirm(self, inspection: TemplateInspection, mapping: dict[str, str], custom_values: dict[str, str] | None = None) -> dict[str, str]:
        result = {key: value for key, value in (mapping or {}).items() if value and value in inspection.placeholders}
        for key, value in (custom_values or {}).items():
            if key in inspection.placeholders:
                result[key] = str(value)
        return result

    @staticmethod
    def values_for_record(record: RegistrationRecord, system_to_placeholder: dict[str, str], custom_values: dict[str, str] | None = None) -> dict[str, str]:
        values = dict(custom_values or {})
        field_values = record.as_template_values()
        for field_id, placeholder in system_to_placeholder.items():
            if placeholder:
                values[placeholder] = field_values.get(field_id, "")
        return values


class RegistrationTemplateRenderer:
    def __init__(self, template_path: str | Path, required_placeholders: set[str] | None = None):
        self.template = WordTemplate(template_path, required_tokens=tuple(sorted(required_placeholders or ())))

    @property
    def placeholders(self) -> set[str]:
        return set(self.template.tokens)

    def render(self, values: dict[str, str]) -> bytes:
        payload = self.template.render(values)
        self.template.verify(payload)
        return payload
