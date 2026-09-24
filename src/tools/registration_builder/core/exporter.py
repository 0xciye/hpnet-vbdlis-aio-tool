from __future__ import annotations

import re
import shutil
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from xml.dom import minidom

from .models import GenerationOptions, RecordStatus, RegistrationRecord
from .template import PlaceholderMappingService, RegistrationTemplateRenderer


class NamingTemplateEngine:
    TOKENS = ("STT", "HO_TEN", "NGAY_SINH", "CCCD", "SO_TO", "SO_THUA", "DIEN_TICH", "XU_DONG", "ROW", "SHEET")
    INVALID = re.compile(r'[\\/:*?"<>|\x00-\x1f]')

    def render(self, pattern: str, record: RegistrationRecord, sheet_name: str = "") -> str:
        values = record.as_template_values() | {"ROW": str(record.source_row), "SHEET": sheet_name}
        result = str(pattern or "{STT}_{HO_TEN}_To_{SO_TO}_Thua_{SO_THUA}")
        for token in self.TOKENS:
            result = result.replace("{" + token + "}", str(values.get(token, "")))
        result = self.INVALID.sub("_", result).strip(" ._") or f"don_dang_ky_{record.source_row}"
        return result if result.lower().endswith(".docx") else result + ".docx"


def _unique_path(target: Path) -> Path:
    if not target.exists():
        return target
    for index in range(2, 100000):
        candidate = target.with_name(f"{target.stem}_{index}{target.suffix}")
        if not candidate.exists():
            return candidate
    raise RuntimeError("Không thể tạo tên file không trùng.")


def _publish(payload: bytes, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    target = _unique_path(target)
    temp = target.with_name(f".{target.name}.tmp")
    temp.write_bytes(payload)
    try:
        temp.replace(target)
    finally:
        if temp.exists():
            temp.unlink()
    return target


class DocumentMerger:
    """Merge the rendered template bodies while retaining the original package."""

    DOCUMENT_XML = "word/document.xml"
    W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

    def merge(self, payloads: list[bytes]) -> bytes:
        if not payloads:
            raise ValueError("Không có tài liệu để gộp.")
        base = BytesIO(payloads[0])
        with ZipFile(base, "r") as source_zip:
            entries = {info.filename: source_zip.read(info.filename) for info in source_zip.infolist()}
        base_doc = minidom.parseString(entries[self.DOCUMENT_XML])
        base_body = base_doc.getElementsByTagNameNS(self.W_NS, "body")[0]
        section = next((child for child in list(base_body.childNodes) if child.namespaceURI == self.W_NS and child.localName == "sectPr"), None)
        if section is not None:
            base_body.removeChild(section)
        for payload in payloads[1:]:
            with ZipFile(BytesIO(payload), "r") as source_zip:
                document = minidom.parseString(source_zip.read(self.DOCUMENT_XML))
            body = document.getElementsByTagNameNS(self.W_NS, "body")[0]
            break_paragraph = base_doc.createElementNS(self.W_NS, "w:p")
            run = base_doc.createElementNS(self.W_NS, "w:r")
            br = base_doc.createElementNS(self.W_NS, "w:br")
            br.setAttributeNS(self.W_NS, "w:type", "page")
            run.appendChild(br); break_paragraph.appendChild(run); base_body.appendChild(break_paragraph)
            for child in list(body.childNodes):
                if child.namespaceURI == self.W_NS and child.localName == "sectPr":
                    continue
                base_body.appendChild(base_doc.importNode(child, deep=True))
        if section is not None:
            base_body.appendChild(base_doc.importNode(section, deep=True))
        entries[self.DOCUMENT_XML] = base_doc.toxml(encoding="utf-8")
        output = BytesIO()
        with ZipFile(output, "w", ZIP_DEFLATED) as target_zip:
            for name, data in entries.items():
                target_zip.writestr(name, data)
        return output.getvalue()


class ExportReportService:
    HEADERS = ["Excel Row", "STT", "Họ tên", "Ngày sinh", "CCCD", "Số tờ", "Số thửa", "Diện tích", "Xứ đồng", "Status", "Warnings", "Errors", "Output File"]

    def write(self, path: str | Path, records: list[RegistrationRecord]) -> Path:
        book = Workbook()
        sheet = book.active
        sheet.title = "Generation report"
        sheet.append(self.HEADERS)
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="2458C5")
        for record in records:
            sheet.append([record.source_row, record.household_id, record.full_name, record.birth_date, record.identity_number, record.map_sheet_number, record.parcel_number, record.area, record.field_name, record.status.value, " ".join(record.warnings), " ".join(record.errors), record.output_file])
        sheet.freeze_panes = "A2"
        for column in sheet.columns:
            width = min(42, max(12, max(len(str(cell.value or "")) for cell in column) + 2))
            sheet.column_dimensions[column[0].column_letter].width = width
        destination = Path(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        book.save(destination)
        return destination


class BatchExporter:
    def __init__(self, renderer: RegistrationTemplateRenderer):
        self.renderer = renderer
        self.naming = NamingTemplateEngine()
        self.merger = DocumentMerger()
        self.report = ExportReportService()

    def export(self, records: list[RegistrationRecord], options: GenerationOptions, sheet_name: str, system_to_placeholder: dict[str, str], custom_values: dict[str, str] | None = None, progress=None, cancelled=None) -> tuple[list[Path], Path | None, Path]:
        output_dir = Path(options.output_dir).resolve()
        documents_dir = output_dir / "Documents"
        reports_dir = output_dir / "Reports"
        documents_dir.mkdir(parents=True, exist_ok=True)
        payloads: list[bytes] = []
        paths: list[Path] = []
        valid_records = [record for record in records if record.status in {RecordStatus.VALID, RecordStatus.WARNING}]
        for index, record in enumerate(valid_records, 1):
            if cancelled and cancelled():
                break
            try:
                values = PlaceholderMappingService.values_for_record(record, system_to_placeholder, custom_values)
                payload = self.renderer.render(values)
                filename = self.naming.render(options.filename_pattern, record, sheet_name)
                target = _publish(payload, documents_dir / filename) if options.separate_files else documents_dir / filename
                if options.separate_files:
                    record.output_file = str(target)
                    paths.append(target)
                payloads.append(payload)
            except Exception as exc:
                record.status = RecordStatus.ERROR
                record.errors.append(f"Không tạo được DOCX: {exc}")
            if progress:
                progress(index, len(valid_records), record)
        merged_path = None
        if options.merged_file and payloads:
            merged_path = _publish(self.merger.merge(payloads), documents_dir / options.merged_filename)
        report_path = self.report.write(reports_dir / "generation_report.xlsx", records)
        return paths, merged_path, report_path
