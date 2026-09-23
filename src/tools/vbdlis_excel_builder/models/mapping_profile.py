from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


DEFAULT_ITEM_2 = "{PREFIX}_{MA_XA}_{SO_TO}_{SO_THUA}"
DEFAULT_ITEM_49 = (
    "{PREFIX}_{MA_XA}_{SO_TO}_{SO_THUA}-TBXN.pdf, "
    "{PREFIX}_{MA_XA}_{SO_TO}_{SO_THUA}-DDK.pdf"
)

DEFAULT_GCN_DOCUMENT = "{{GCN}}-GCN.pdf"
DEFAULT_GT_DOCUMENT = "{{GCN}}-GT.pdf"
DEFAULT_TBXN_FALLBACK = "{{PREFIX}}_{{MADVHC}}_{{SOTO}}_{{SOTHUA}}-TBXN.pdf"
DEFAULT_DDK_FALLBACK = "{{PREFIX}}_{{MADVHC}}_{{SOTO}}_{{SOTHUA}}-DDK.pdf"


@dataclass(slots=True)
class DocumentTemplate:
    """One configurable Mục 49 document reference.

    The primary pattern is selected per parcel when a GCN issue number exists;
    the fallback pattern is selected when it does not.  Names are labels only,
    so custom document types never require a source-code enum.
    """

    name: str = "Tài liệu"
    enabled: bool = True
    required: bool = False
    primary_pattern: str = ""
    fallback_pattern: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "DocumentTemplate":
        # Accept both the Python config format and the camelCase shape shown in
        # earlier design notes/imported JSON files.
        return cls(
            name=str(data.get("name", "Tài liệu")),
            enabled=bool(data.get("enabled", True)),
            required=bool(data.get("required", False)),
            primary_pattern=str(data.get("primary_pattern", data.get("primaryPattern", "")) or ""),
            fallback_pattern=str(data.get("fallback_pattern", data.get("fallbackPattern", "")) or ""),
        )


def default_document_templates() -> list[DocumentTemplate]:
    # The GCN/GT suggestions are deliberately patterns, not hardcoded branches.
    # Legacy CHUACOGIAY names remain the no-GCN fallback.
    return [
        DocumentTemplate("GCN", True, False, DEFAULT_GCN_DOCUMENT, DEFAULT_TBXN_FALLBACK),
        DocumentTemplate("GT", True, False, DEFAULT_GT_DOCUMENT, DEFAULT_DDK_FALLBACK),
    ]


def migrate_legacy_item_49(template: str) -> list[DocumentTemplate]:
    """Convert an old comma-separated Mục 49 rule without discarding it."""
    legacy = str(template or DEFAULT_ITEM_49).strip()
    if legacy == DEFAULT_ITEM_49:
        return default_document_templates()
    parts = [part.strip() for part in legacy.split(",") if part.strip()]
    return [
        DocumentTemplate(
            name=f"Tài liệu {index}",
            enabled=True,
            required=False,
            primary_pattern=part,
            fallback_pattern=part,
        )
        for index, part in enumerate(parts, 1)
    ]


@dataclass(slots=True)
class MappingProfile:
    profile_name: str = "Mặc định"
    commune_code: str = ""
    address: str = ""
    prefix: str = "CHUACOGIAY"
    entity_type: str = "Hộ gia đình"
    owner_value: str = "Chủ hộ"
    member_value: str = "Thành viên hộ gia đình"
    document_type: str = "Loại 5"
    item_2_template: str = DEFAULT_ITEM_2
    item_49_template: str = DEFAULT_ITEM_49
    documents: list[DocumentTemplate] = field(default_factory=default_document_templates)
    location_fallback: str = "address"
    location_fallback_value: str = ""
    gcn_mode: str = "auto"
    invalid_cccd_action: str = "keep"
    normalize_names: bool = True
    normalize_cccd: bool = True
    gender_mode: str = "cccd"
    household_mode: bool = True
    skip_invalid_data: bool = True
    source_mapping: dict[str, str] = field(default_factory=dict)
    field_rules: dict[str, dict[str, Any]] = field(default_factory=dict)
    output_folder: str = ""
    output_filename: str = "VBDLIS_Output.xlsx"
    export_audit_report: bool = True
    keep_reference_sheets: bool = False
    last_sheet: str = ""
    header_row: int = 1
    header_row_2: int | None = None

    def __post_init__(self) -> None:
        self.documents = [
            value if isinstance(value, DocumentTemplate) else DocumentTemplate.from_dict(value)
            for value in self.documents
            if isinstance(value, (dict, DocumentTemplate))
        ]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MappingProfile":
        allowed = cls.__dataclass_fields__.keys()
        payload = {key: value for key, value in data.items() if key in allowed}
        raw_documents = data.get("documents")
        if isinstance(raw_documents, list):
            payload["documents"] = [
                value if isinstance(value, DocumentTemplate) else DocumentTemplate.from_dict(value)
                for value in raw_documents
                if isinstance(value, (dict, DocumentTemplate))
            ]
        else:
            payload["documents"] = migrate_legacy_item_49(str(data.get("item_49_template", DEFAULT_ITEM_49)))
        # CCCD luôn phải có. Giá trị đã có nhưng chưa chuẩn có thể giữ để người dùng kiểm tra.
        payload["invalid_cccd_action"] = "error" if payload.get("invalid_cccd_action") == "error" else "keep"
        payload["normalize_cccd"] = True
        # Migrate existing/imported profiles to the mandatory CCCD gender rule.
        payload["gender_mode"] = "cccd"
        return cls(**payload)
