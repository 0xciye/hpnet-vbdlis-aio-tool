from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Confidence(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    NONE = "NONE"


class RecordStatus(str, Enum):
    VALID = "VALID"
    WARNING = "WARNING"
    SKIPPED = "SKIPPED"
    ERROR = "ERROR"


SYSTEM_FIELDS: tuple[tuple[str, str, bool], ...] = (
    ("HOUSEHOLD_ID", "STT / Mã hộ", False),
    ("FULL_NAME", "Họ và tên", True),
    ("BIRTH_DATE", "Ngày sinh", True),
    ("IDENTITY_NUMBER", "Số CCCD", True),
    ("MAP_SHEET_NUMBER", "Số tờ", True),
    ("PARCEL_NUMBER_PRIMARY", "Số thửa chính", False),
    ("PARCEL_NUMBER_FALLBACK", "Số thửa fallback", False),
    ("AREA", "Diện tích", True),
    ("FIELD_NAME", "Xứ đồng", False),
)


@dataclass(frozen=True, slots=True)
class ExcelColumnDescriptor:
    column_index: int
    column_letter: str
    raw_header_cells: tuple[str, ...]
    normalized_header_parts: tuple[str, ...]
    display_name: str
    canonical_name: str
    header_path: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class FieldMatchCandidate:
    field_id: str
    column_index: int
    column_letter: str
    score: float
    confidence: Confidence
    matched_alias: str | None = None
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class HeaderDetectionResult:
    start_row: int
    row_count: int
    data_start_row: int
    score: float
    fingerprint: str


@dataclass(frozen=True, slots=True)
class CellValue:
    value: Any
    formula: str | None = None
    number_format: str = "General"
    data_type: str = ""


@dataclass(frozen=True, slots=True)
class WorksheetSnapshot:
    path: str
    sheet_name: str
    max_row: int
    max_column: int
    cells: dict[tuple[int, int], CellValue]
    merged_ranges: tuple[str, ...]

    def cell(self, row: int, column: int) -> CellValue:
        return self.cells.get((row, column), CellValue(None))


@dataclass
class ColumnMapping:
    columns: dict[str, int | None] = field(default_factory=dict)
    confirmed: bool = False

    def get(self, field_id: str) -> int | None:
        return self.columns.get(field_id)

    def set(self, field_id: str, column: int | None) -> None:
        self.columns[field_id] = column

    def as_letters(self) -> dict[str, str | None]:
        from openpyxl.utils import get_column_letter
        return {key: get_column_letter(value) if value else None for key, value in self.columns.items()}

    def required_missing(self) -> list[str]:
        required = {field_id for field_id, _, is_required in SYSTEM_FIELDS if is_required}
        missing = [field_id for field_id in required if not self.get(field_id)]
        if not self.get("PARCEL_NUMBER_PRIMARY") and not self.get("PARCEL_NUMBER_FALLBACK"):
            missing.append("PARCEL_NUMBER")
        return missing


@dataclass
class RegistrationRecord:
    source_row: int
    household_id: str = ""
    full_name: str = ""
    birth_date: str = ""
    identity_number: str = ""
    map_sheet_number: str = ""
    parcel_number: str = ""
    area: str = ""
    field_name: str = "....."
    status: RecordStatus = RecordStatus.VALID
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    output_file: str = ""

    @property
    def message(self) -> str:
        return " ".join(self.errors + self.warnings)

    def as_template_values(self) -> dict[str, str]:
        return {
            "STT": self.household_id,
            "HOUSEHOLD_ID": self.household_id,
            "HO_TEN": self.full_name,
            "FULL_NAME": self.full_name,
            "NGAY_SINH": self.birth_date,
            "BIRTH_DATE": self.birth_date,
            "SO_CCCD": self.identity_number,
            "CCCD": self.identity_number,
            "IDENTITY_NUMBER": self.identity_number,
            "SO_TO": self.map_sheet_number,
            "MAP_SHEET_NUMBER": self.map_sheet_number,
            "SO_THUA": self.parcel_number,
            "PARCEL_NUMBER": self.parcel_number,
            "PARCEL_NUMBER_PRIMARY": self.parcel_number,
            "PARCEL_NUMBER_FALLBACK": self.parcel_number,
            "DIEN_TICH": self.area,
            "AREA": self.area,
            "XU_DONG": self.field_name,
            "FIELD_NAME": self.field_name,
        }


@dataclass(frozen=True)
class GenerationOptions:
    output_dir: str
    filename_pattern: str = "{STT}_{HO_TEN}_To_{SO_TO}_Thua_{SO_THUA}"
    separate_files: bool = True
    merged_file: bool = False
    merged_filename: str = "don_dang_ky_gop.docx"
