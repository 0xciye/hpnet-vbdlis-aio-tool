from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from .models import CellValue, ExcelColumnDescriptor, HeaderDetectionResult, WorksheetSnapshot
from .recognition import FieldRecognitionService, folded, normalize_header


class WorkbookService:
    """Read-only workbook snapshots. No worksheet object escapes this class."""

    def sheet_names(self, path: str | Path) -> list[str]:
        workbook = load_workbook(path, read_only=True, data_only=False)
        try:
            return list(workbook.sheetnames)
        finally:
            workbook.close()

    def snapshot(self, path: str | Path, sheet_name: str) -> WorksheetSnapshot:
        source = Path(path).resolve()
        values_wb = load_workbook(source, read_only=False, data_only=True)
        formulas_wb = load_workbook(source, read_only=False, data_only=False)
        try:
            if sheet_name not in values_wb.sheetnames:
                raise ValueError(f"Không tìm thấy sheet '{sheet_name}'.")
            values_ws = values_wb[sheet_name]
            formulas_ws = formulas_wb[sheet_name]
            cells: dict[tuple[int, int], CellValue] = {}
            for row in range(1, values_ws.max_row + 1):
                for column in range(1, values_ws.max_column + 1):
                    value_cell = values_ws.cell(row, column)
                    formula_cell = formulas_ws.cell(row, column)
                    formula = formula_cell.value if formula_cell.data_type == "f" or (isinstance(formula_cell.value, str) and formula_cell.value.startswith("=")) else None
                    cells[(row, column)] = CellValue(value_cell.value, formula, str(value_cell.number_format or "General"), value_cell.data_type)
            return WorksheetSnapshot(str(source), sheet_name, values_ws.max_row, values_ws.max_column, cells, tuple(str(item) for item in values_ws.merged_cells.ranges))
        finally:
            values_wb.close()
            formulas_wb.close()


class MergedCellResolver:
    def __init__(self, snapshot: WorksheetSnapshot):
        self.snapshot = snapshot
        self._owners: dict[tuple[int, int], tuple[int, int]] = {}
        for range_text in snapshot.merged_ranges:
            match = re.fullmatch(r"([A-Z]+)(\d+):([A-Z]+)(\d+)", range_text)
            if not match:
                continue
            from openpyxl.utils.cell import column_index_from_string
            min_col, min_row = column_index_from_string(match[1]), int(match[2])
            max_col, max_row = column_index_from_string(match[3]), int(match[4])
            for row in range(min_row, max_row + 1):
                for col in range(min_col, max_col + 1):
                    self._owners[(row, col)] = (min_row, min_col)

    def value(self, row: int, column: int) -> CellValue:
        owner = self._owners.get((row, column), (row, column))
        return self.snapshot.cell(*owner)


class HeaderResolver:
    def __init__(self, recognition: FieldRecognitionService | None = None):
        self.recognition = recognition or FieldRecognitionService()

    def resolve(self, snapshot: WorksheetSnapshot, start_row: int, row_count: int) -> list[ExcelColumnDescriptor]:
        if start_row < 1 or row_count < 1 or start_row + row_count - 1 > snapshot.max_row:
            raise ValueError("Vùng tiêu đề không nằm trong worksheet.")
        merged = MergedCellResolver(snapshot)
        descriptors: list[ExcelColumnDescriptor] = []
        for column in range(1, snapshot.max_column + 1):
            raw: list[str] = []
            parts: list[str] = []
            for row in range(start_row, start_row + row_count):
                cell = merged.value(row, column)
                display = "" if cell.value is None else str(cell.value).strip()
                raw.append(display)
                normalized = normalize_header(display)
                if normalized and (not parts or normalized != parts[-1]):
                    parts.append(display)
            while parts and not normalize_header(parts[0]):
                parts.pop(0)
            normalized_parts = tuple(folded(item) for item in parts if normalize_header(item))
            canonical = " > ".join(normalized_parts)
            display_path = " > ".join(item for item in parts if normalize_header(item)) or "[Không có tiêu đề]"
            descriptors.append(ExcelColumnDescriptor(column, get_column_letter(column), tuple(raw), normalized_parts, f"{get_column_letter(column)} - {display_path}", canonical, tuple(parts)))
        return descriptors

    @staticmethod
    def fingerprint(descriptors: list[ExcelColumnDescriptor], row_count: int, merged_ranges: tuple[str, ...] = ()) -> str:
        payload = {"rows": row_count, "columns": [descriptor.canonical_name for descriptor in descriptors], "merges": sorted(merged_ranges)}
        return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


class HeaderDetector:
    def __init__(self, resolver: HeaderResolver | None = None, scan_rows: int = 30, max_header_rows: int = 5):
        self.resolver = resolver or HeaderResolver()
        self.scan_rows = scan_rows
        self.max_header_rows = max_header_rows

    def detect(self, snapshot: WorksheetSnapshot) -> HeaderDetectionResult:
        best: tuple[float, int, int] | None = None
        limit = min(self.scan_rows, max(1, snapshot.max_row - 1))
        for start in range(1, limit + 1):
            for row_count in range(1, min(self.max_header_rows, snapshot.max_row - start + 1) + 1):
                descriptors = self.resolver.resolve(snapshot, start, row_count)
                nonblank = sum(bool(descriptor.canonical_name) for descriptor in descriptors)
                # Header detection only needs a lightweight semantic hint. Do
                # not call the field auto-mapper here: the DDK flow no longer
                # offers confidence-based mapping, and running the old scorer
                # while loading a workbook made large sheets needlessly slow.
                known = sum(
                    1.0
                    for descriptor in descriptors
                    if any(
                        folded(alias) in folded(descriptor.canonical_name)
                        for definition in self.resolver.recognition.registry.DEFINITIONS.values()
                        for alias in definition.get("strong", ())
                    )
                )
                semantic_cells = 0
                data_like_penalty = 0
                for row in range(start, start + row_count):
                    raw_values = [snapshot.cell(row, column).value for column in range(1, snapshot.max_column + 1)]
                    texts = [str(value).strip() for value in raw_values if value not in (None, "")]
                    semantic_cells += sum(1 for text in texts if any(folded(alias) in folded(text) for definition in self.resolver.recognition.registry.DEFINITIONS.values() for alias in definition.get("strong", ())))
                    numeric_count = sum(1 for value in raw_values if isinstance(value, (int, float)) and not isinstance(value, bool))
                    date_count = sum(1 for value in raw_values if hasattr(value, "year") and hasattr(value, "month"))
                    looks_like_date = any(re.search(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", text) for text in texts)
                    if numeric_count + date_count >= max(2, len(texts) // 3) or (numeric_count >= 2 and looks_like_date):
                        data_like_penalty += 18
                        # A header block that reaches the first numeric/data row
                        # is almost always an over-wide candidate. Penalize rows
                        # after the first two heavily while retaining support for
                        # genuine three-level text-only headers.
                        if row > start + 1:
                            data_like_penalty += 60
                    if len(texts) <= 2 and any(len(text) > 35 for text in texts):
                        data_like_penalty += 18
                merge_bonus = min(8, sum(1 for value in snapshot.merged_ranges if self._range_inside(value, start, start + row_count - 1) and self._range_height(value) > 1) * 2)
                data_rows = sum(1 for row in range(start + row_count, min(snapshot.max_row, start + row_count + 8) + 1) if any(snapshot.cell(row, column).value not in (None, "") for column in range(1, snapshot.max_column + 1)))
                score = nonblank + known + semantic_cells * 3 + merge_bonus + min(data_rows, 8) - data_like_penalty
                candidate = (score, start, row_count)
                if best is None or candidate > best:
                    best = candidate
        if best is None:
            best = (0.0, 1, 1)
        score, start, row_count = best
        descriptors = self.resolver.resolve(snapshot, start, row_count)
        fingerprint = self.resolver.fingerprint(descriptors, row_count, snapshot.merged_ranges)
        return HeaderDetectionResult(start, row_count, start + row_count, score, fingerprint)

    @staticmethod
    def _range_intersects_rows(value: str, start: int, end: int) -> bool:
        match = re.fullmatch(r"[A-Z]+(\d+):[A-Z]+(\d+)", value)
        return bool(match and int(match[1]) <= end and int(match[2]) >= start)

    @staticmethod
    def _range_inside(value: str, start: int, end: int) -> bool:
        match = re.fullmatch(r"[A-Z]+(\d+):[A-Z]+(\d+)", value)
        return bool(match and start <= int(match[1]) and int(match[2]) <= end)

    @staticmethod
    def _range_height(value: str) -> int:
        match = re.fullmatch(r"[A-Z]+(\d+):[A-Z]+(\d+)", value)
        return int(match[2]) - int(match[1]) + 1 if match else 1


def header_preview(descriptors: list[ExcelColumnDescriptor]) -> list[str]:
    return [descriptor.display_name for descriptor in descriptors if descriptor.canonical_name or descriptor.raw_header_cells]
