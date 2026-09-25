from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from .excel_reader import MergedCellResolver
from .models import ColumnMapping, RecordStatus, RegistrationRecord, WorksheetSnapshot


def _blank(value: Any) -> bool:
    return value is None or str(value).strip().casefold() in {"", "none", "null", "nan"}


def _text(cell) -> str:
    value = cell.value
    if _blank(value):
        return ""
    if isinstance(value, str):
        return " ".join(value.replace("\u00a0", " ").split())
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, (int, float)) and re.fullmatch(r"0+", str(cell.number_format or "")):
        return str(int(value)).zfill(len(str(cell.number_format)))
    return str(value).strip()


def _date(value: Any) -> str:
    if _blank(value):
        return ""
    if isinstance(value, datetime):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, (int, float)) and not isinstance(value, bool) and 1 <= value <= 100000:
        try:
            return (datetime(1899, 12, 30) + timedelta(days=float(value))).strftime("%d/%m/%Y")
        except (OverflowError, ValueError):
            pass
    text = " ".join(str(value).replace("\u00a0", " ").split())
    if re.fullmatch(r"\d{4}", text):
        return text
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt).strftime("%d/%m/%Y")
        except ValueError:
            continue
    return text


def _numeric(value: Any) -> str:
    if _blank(value):
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
            return ""
        return str(int(value)) if float(value).is_integer() else format(value, "f").rstrip("0").rstrip(".")
    text = " ".join(str(value).replace("\u00a0", " ").split())
    compact = text.replace(",", ".")
    try:
        number = Decimal(compact)
    except InvalidOperation:
        return text
    return format(number, "f").rstrip("0").rstrip(".") if "." in format(number, "f") else format(number, "f")


class RegistrationRecordParser:
    def parse(self, snapshot: WorksheetSnapshot, mapping: ColumnMapping, data_start_row: int, data_end_row: int | None = None) -> tuple[list[RegistrationRecord], dict[str, int]]:
        if mapping.required_missing():
            raise ValueError("Chưa ánh xạ đủ trường bắt buộc: " + ", ".join(mapping.required_missing()))
        merged = MergedCellResolver(snapshot)
        end = min(snapshot.max_row, data_end_row or snapshot.max_row)
        records: list[RegistrationRecord] = []
        context: dict[str, str] = {"HOUSEHOLD_ID": "", "FULL_NAME": "", "BIRTH_DATE": "", "IDENTITY_NUMBER": ""}
        context_row = 0
        skipped = errors = warnings = valid = 0
        for row_number in range(max(1, data_start_row), end + 1):
            row_cells = [merged.value(row_number, column) for column in range(1, snapshot.max_column + 1)]
            if not any(not _blank(cell.value) or cell.formula for cell in row_cells):
                continue
            def get(field_id: str) -> str:
                column = mapping.get(field_id)
                return "" if not column else _text(merged.value(row_number, column))
            household_column = mapping.get("HOUSEHOLD_ID") or 1
            stt_cell = merged.value(row_number, household_column)
            # A vertically merged STT cell belongs to the first row of the
            # household.  MergedCellResolver intentionally exposes its value
            # on following rows, but that inherited value must not reset the
            # owner context as if a new household had started there.
            raw_stt_cell = snapshot.cell(row_number, household_column)
            stt = _text(stt_cell)
            if stt_cell.formula and _blank(stt_cell.value):
                record = RegistrationRecord(row_number, status=RecordStatus.SKIPPED, errors=[f"Dòng {row_number}: Công thức STT chưa có giá trị tính sẵn."])
                records.append(record); skipped += 1; continue
            name = get("FULL_NAME")
            birth = _date(merged.value(row_number, mapping.get("BIRTH_DATE") or 1).value) if mapping.get("BIRTH_DATE") else ""
            identity = get("IDENTITY_NUMBER")
            sheet = _numeric(get("MAP_SHEET_NUMBER"))
            primary = _numeric(get("PARCEL_NUMBER_PRIMARY"))
            fallback = _numeric(get("PARCEL_NUMBER_FALLBACK"))
            parcel = primary or fallback
            area = _numeric(get("AREA"))
            field_name = get("FIELD_NAME") or "....."
            has_parcel = bool(sheet or primary or fallback or area or get("FIELD_NAME"))
            explicit_boundary = bool(_text(raw_stt_cell))
            if explicit_boundary:
                context = {"HOUSEHOLD_ID": stt, "FULL_NAME": "", "BIRTH_DATE": "", "IDENTITY_NUMBER": ""}
                context_row = row_number
            elif not context["HOUSEHOLD_ID"] and has_parcel:
                records.append(RegistrationRecord(row_number, status=RecordStatus.SKIPPED, errors=[f"Dòng {row_number}: Không xác định được hộ/STT."]))
                skipped += 1; continue
            if name:
                context["FULL_NAME"] = name
            if birth:
                context["BIRTH_DATE"] = birth
            if identity:
                context["IDENTITY_NUMBER"] = identity
            if not has_parcel:
                continue
            record = RegistrationRecord(
                source_row=row_number,
                household_id=context["HOUSEHOLD_ID"],
                full_name=context["FULL_NAME"],
                birth_date=context["BIRTH_DATE"],
                identity_number=context["IDENTITY_NUMBER"],
                map_sheet_number=sheet,
                parcel_number=parcel,
                area=area,
                field_name=field_name,
            )
            if not record.full_name:
                record.errors.append(f"Dòng {row_number}: Thiếu họ và tên của chủ hộ.")
            if not record.birth_date:
                record.errors.append(f"Dòng {row_number}: Thiếu ngày sinh của chủ hộ.")
            if not record.identity_number:
                record.errors.append(f"Dòng {row_number}: Thiếu số CCCD của chủ hộ.")
            if not record.map_sheet_number:
                record.errors.append(f"Dòng {row_number}: Thiếu số tờ.")
            if not record.parcel_number:
                record.errors.append(f"Dòng {row_number}: Không tìm thấy số thửa ở cột chính hoặc cột dự phòng.")
            if not record.area:
                record.errors.append(f"Dòng {row_number}: Thiếu diện tích.")
            if not get("FIELD_NAME"):
                record.warnings.append(f"Dòng {row_number}: Xứ đồng trống, sử dụng '.....'.")
            if record.errors:
                record.status = RecordStatus.ERROR
                errors += 1
            elif record.warnings:
                record.status = RecordStatus.WARNING
                warnings += 1
            else:
                record.status = RecordStatus.VALID
                valid += 1
            records.append(record)
        return records, {"analyzed": len(records), "valid": valid, "warnings": warnings, "errors": errors, "skipped": skipped}
