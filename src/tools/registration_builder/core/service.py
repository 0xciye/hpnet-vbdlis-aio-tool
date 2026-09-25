from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .excel_reader import HeaderDetector, HeaderResolver, WorkbookService
from .exporter import BatchExporter
from .models import ColumnMapping, ExcelColumnDescriptor, GenerationOptions, HeaderDetectionResult, RegistrationRecord, WorksheetSnapshot
from .parser import RegistrationRecordParser
from .recognition import FieldRecognitionService
from .template import PlaceholderMappingService, RegistrationTemplateRenderer, TemplateInspection, TemplateInspector


@dataclass
class RegistrationSession:
    source_path: Path | None = None
    sheet_name: str = ""
    snapshot: WorksheetSnapshot | None = None
    header: HeaderDetectionResult | None = None
    descriptors: list[ExcelColumnDescriptor] = field(default_factory=list)
    mapping: ColumnMapping = field(default_factory=ColumnMapping)
    template: TemplateInspection | None = None
    placeholder_mapping: dict[str, str] = field(default_factory=dict)
    custom_values: dict[str, str] = field(default_factory=dict)
    records: list[RegistrationRecord] = field(default_factory=list)

    def reset_for_sheet(self) -> None:
        self.header = None
        self.descriptors = []
        self.mapping = ColumnMapping()
        self.records = []

    def reset_for_workbook(self) -> None:
        self.source_path = None
        self.sheet_name = ""
        self.snapshot = None
        self.template = None
        self.placeholder_mapping = {}
        self.custom_values = {}
        self.reset_for_sheet()


class RegistrationService:
    def __init__(self):
        self.workbooks = WorkbookService()
        self.recognition = FieldRecognitionService()
        self.header_resolver = HeaderResolver(self.recognition)
        self.header_detector = HeaderDetector(self.header_resolver)
        self.parser = RegistrationRecordParser()
        self.templates = TemplateInspector()
        self.placeholder_service = PlaceholderMappingService()
        self.session = RegistrationSession()

    def load_workbook(self, path: str | Path, sheet_name: str | None = None) -> tuple[list[str], str]:
        source = Path(path).resolve()
        sheets = self.workbooks.sheet_names(source)
        if not sheets:
            raise ValueError("Workbook không có sheet.")
        selected = sheet_name if sheet_name in sheets else sheets[0]
        self.session.reset_for_workbook()
        self.session.source_path = source
        self.session.sheet_name = selected
        self._load_sheet_snapshot(selected)
        return sheets, selected

    def change_sheet(self, sheet_name: str) -> HeaderDetectionResult:
        if self.session.source_path is None:
            raise ValueError("Chưa chọn workbook.")
        self.session.reset_for_sheet()
        self.session.sheet_name = sheet_name
        return self._load_sheet_snapshot(sheet_name)

    def _load_sheet_snapshot(self, sheet_name: str) -> HeaderDetectionResult:
        if self.session.source_path is None:
            raise ValueError("Chưa chọn workbook.")
        snapshot = self.workbooks.snapshot(self.session.source_path, sheet_name)
        detection = self.header_detector.detect(snapshot)
        self.session.snapshot = snapshot
        self.session.header = detection
        self.session.descriptors = self.header_resolver.resolve(snapshot, detection.start_row, detection.row_count)
        return detection

    def resolve_header(self, start_row: int, row_count: int, data_start_row: int | None = None) -> list[ExcelColumnDescriptor]:
        snapshot = self._snapshot()
        self.session.header = HeaderDetectionResult(start_row, row_count, data_start_row or start_row + row_count, 0.0, self.header_resolver.fingerprint(self.header_resolver.resolve(snapshot, start_row, row_count), row_count, snapshot.merged_ranges))
        self.session.descriptors = self.header_resolver.resolve(snapshot, start_row, row_count)
        self.session.mapping = ColumnMapping()
        self.session.records = []
        return self.session.descriptors

    def suggestions(self):
        return {field: candidate for field, candidate in self.recognition.suggest(self.session.descriptors).items()}

    def candidates(self, field_id: str):
        return self.recognition.candidates(field_id, self.session.descriptors)

    def confirm_mapping(self, columns: dict[str, int | None]) -> ColumnMapping:
        self.session.mapping = ColumnMapping(dict(columns), True)
        self.session.records = []
        return self.session.mapping

    def inspect_template(self, path: str | Path) -> TemplateInspection:
        inspection = self.templates.inspect(path)
        self.session.template = inspection
        self.session.placeholder_mapping = dict(inspection.required_suggestions)
        return inspection

    def parse(self, data_start_row: int | None = None, data_end_row: int | None = None) -> tuple[list[RegistrationRecord], dict[str, int]]:
        snapshot = self._snapshot()
        if not self.session.mapping.confirmed:
            raise ValueError("Hãy xác nhận ánh xạ cột trước khi phân tích.")
        start = data_start_row or (self.session.header.data_start_row if self.session.header else 1)
        records, stats = self.parser.parse(snapshot, self.session.mapping, start, data_end_row)
        self.session.records = records
        return records, stats

    def export(self, options: GenerationOptions, template_path: str | Path, placeholder_mapping: dict[str, str], custom_values: dict[str, str] | None = None, progress: Callable[[int, int, RegistrationRecord], None] | None = None, cancelled: Callable[[], bool] | None = None):
        if not self.session.records:
            raise ValueError("Chưa có dữ liệu đã phân tích.")
        if self.session.source_path is None:
            raise ValueError("Chưa chọn workbook.")
        renderer = RegistrationTemplateRenderer(template_path, set(placeholder_mapping.values()))
        exporter = BatchExporter(renderer)
        return exporter.export(self.session.records, options, self.session.sheet_name, placeholder_mapping, custom_values, progress, cancelled)

    def render_preview(self, template_path: str | Path, record: RegistrationRecord, placeholder_mapping: dict[str, str], custom_values: dict[str, str] | None = None) -> bytes:
        """Render one record using the exact same validation as batch export."""
        renderer = RegistrationTemplateRenderer(template_path, set(placeholder_mapping.values()))
        values = PlaceholderMappingService.values_for_record(record, placeholder_mapping, custom_values)
        return renderer.render(values)
    def _snapshot(self) -> WorksheetSnapshot:
        if self.session.snapshot is None:
            raise ValueError("Chưa chọn sheet.")
        return self.session.snapshot
