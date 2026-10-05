from __future__ import annotations

from collections import defaultdict
from typing import Any

from tools.vbdlis_excel_builder.models import Certificate, Household, MappingProfile, Parcel, Person, Severity, ValidationIssue
from tools.vbdlis_excel_builder.utils.dates import normalize_birth_date
from tools.vbdlis_excel_builder.utils.text import (
    excel_identifier,
    infer_gender_from_cccd,
    is_blank,
    is_summary_label,
    normalize_area,
    normalize_cccd,
    normalize_name,
    normalize_whitespace,
)
from tools.land_identifier import normalize_land_identifier


def _mapped(row: dict[str, Any], mapping: dict[str, str], key: str) -> Any:
    column = mapping.get(key, "")
    return row.get(column) if column else None


def _summary_label(row: dict[str, Any], mapping: dict[str, str]) -> str:
    # Identity information is evidence of a person; keep such rows for normal
    # validation even if their name happens to resemble a total label.
    name = _mapped(row, mapping, "person_name")
    if normalize_whitespace(name).casefold() in {"tổng", "tong"}:
        return normalize_whitespace(name)
    if any(not is_blank(_mapped(row, mapping, key)) for key in ("cccd", "birth_date")):
        return ""
    stt = _mapped(row, mapping, "household_stt")
    if is_summary_label(name):
        return normalize_whitespace(name)
    if is_blank(name) and is_summary_label(stt):
        return normalize_whitespace(stt)
    return ""


class HouseholdParser:
    def parse(
        self,
        rows: list[dict[str, Any]],
        profile: MappingProfile,
    ) -> tuple[list[Household], list[ValidationIssue], dict[str, int]]:
        mapping = profile.source_mapping
        households: list[Household] = []
        issues: list[ValidationIssue] = []
        duplicate_count = 0
        summary_count = 0
        current: Household | None = None
        implicit_id = 0

        def finish(household: Household | None) -> None:
            nonlocal duplicate_count
            if household is None:
                return
            seen: dict[tuple[str, str, str, str], Parcel] = {}
            identity_certificates: dict[tuple[str, str], set[tuple[tuple[str, str], ...]]] = defaultdict(set)
            unique: list[Parcel] = []
            for parcel in household.parcels:
                signature = parcel.certificate.signature
                if signature:
                    identity_certificates[parcel.identity_key].add(signature)
                existing = seen.get(parcel.duplicate_key)
                if existing is not None and existing.certificate.signature == signature:
                    duplicate_count += 1
                    issues.append(
                        ValidationIssue(
                            Severity.INFO,
                            "DUPLICATE_PARCEL_REMOVED",
                            "Đã loại một dòng thửa trùng hoàn toàn trong cùng hộ.",
                            parcel.source_row,
                            household.household_id,
                            value=f"{parcel.sheet_number}/{parcel.parcel_number}",
                        )
                    )
                    continue
                seen[parcel.duplicate_key] = parcel
                unique.append(parcel)
            household.parcels = unique
            for identity, signatures in identity_certificates.items():
                if len(signatures) > 1:
                    issues.append(
                        ValidationIssue(
                            Severity.ERROR,
                            "GCN_CONFLICT",
                            "Cùng tờ/thửa có nhiều bộ thông tin GCN khác nhau; không tự động chọn hoặc gộp.",
                            household.source_row,
                            household.household_id,
                            value=f"{identity[0]}/{identity[1]}",
                        )
                    )
            if not household.people:
                issues.append(
                    ValidationIssue(
                        Severity.ERROR,
                        "HOUSEHOLD_WITHOUT_PERSON",
                        "Hộ không có người hợp lệ.",
                        household.source_row,
                        household.household_id,
                    )
                )
            if not household.parcels:
                issues.append(
                    ValidationIssue(
                        Severity.WARNING,
                        "HOUSEHOLD_WITHOUT_PARCEL",
                        "Hộ không có thửa hợp lệ nên không sinh dòng output.",
                        household.source_row,
                        household.household_id,
                    )
                )
            households.append(household)

        for row in rows:
            source_row = int(row.get("_row", 0))
            label = _summary_label(row, mapping)
            if label:
                summary_count += 1
                issues.append(
                    ValidationIssue(
                        Severity.INFO,
                        "SUMMARY_ROW_SKIPPED",
                        f"Đã bỏ qua dòng tổng hợp '{label}'; không tạo người hoặc thửa từ dòng này.",
                        source_row,
                        current.household_id if current is not None else "",
                        value=label,
                    )
                )
                continue
            household_value = _mapped(row, mapping, "household_stt")
            household_column = mapping.get("household_stt", "").upper()
            starts_household = (
                not is_blank(household_value)
                or household_column in row.get("_formula_cells", ())
            )
            if not profile.household_mode:
                starts_household = True
                household_value = source_row
            if starts_household:
                finish(current)
                implicit_id += 1
                current = Household(excel_identifier(household_value) or str(implicit_id), source_row)
            elif current is None:
                if any(not is_blank(value) for key, value in row.items() if key != "_row"):
                    issues.append(
                        ValidationIssue(
                            Severity.ERROR,
                            "ROW_WITHOUT_HOUSEHOLD",
                            "Dòng dữ liệu xuất hiện trước dòng bắt đầu hộ (STT hộ trống).",
                            source_row,
                        )
                    )
                continue

            name_value = _mapped(row, mapping, "person_name")
            if not is_blank(name_value):
                name = normalize_name(name_value, profile.normalize_names)
                cccd_raw = _mapped(row, mapping, "cccd")
                cccd, cccd_valid = normalize_cccd(cccd_raw)
                if not cccd:
                    issues.append(
                        ValidationIssue(
                            Severity.ERROR,
                            "MISSING_CCCD",
                            "CCCD là bắt buộc; người này đang thiếu CCCD.",
                            source_row,
                            current.household_id,
                            name,
                        )
                    )
                    cccd = ""
                elif not cccd_valid:
                    issues.append(
                        ValidationIssue(
                            Severity.WARNING,
                            "INVALID_CCCD",
                            "CCCD/CMND đã có nhưng không ở dạng chuẩn 9 hoặc 12 chữ số; cần kiểm tra lại.",
                            source_row,
                            current.household_id,
                            name,
                            cccd,
                        )
                    )
                    if profile.invalid_cccd_action == "error":
                        issues.append(
                            ValidationIssue(
                                Severity.ERROR,
                                "CCCD_BLOCKING",
                                "Cấu hình yêu cầu dừng khi CCCD/CMND không ở dạng chuẩn 9 hoặc 12 chữ số.",
                                source_row,
                                current.household_id,
                                name,
                                cccd,
                            )
                        )
                person = Person(
                    name=name,
                    cccd=cccd,
                    birth_date=normalize_birth_date(_mapped(row, mapping, "birth_date")),
                    gender=infer_gender_from_cccd(cccd),
                    is_head=len(current.people) == 0,
                    source_row=source_row,
                    raw=dict(row),
                )
                person_key = (normalize_name(person.name), person.cccd.replace(" ", ""))
                if any((normalize_name(existing.name), existing.cccd.replace(" ", "")) == person_key
                       for existing in current.people):
                    issues.append(ValidationIssue(
                        Severity.INFO,
                        "DUPLICATE_PERSON_ROW_MERGED",
                        "Người này lặp lại ở dòng thửa khác trong cùng hộ; chỉ giữ một người và vẫn giữ các thửa.",
                        source_row,
                        current.household_id,
                        person.name,
                    ))
                else:
                    current.people.append(person)
            elif starts_household or any(not is_blank(_mapped(row, mapping, key)) for key in ("cccd", "birth_date")):
                issues.append(ValidationIssue(
                    Severity.ERROR, "MISSING_PERSON_NAME", "Dòng có CCCD/ngày sinh nhưng chưa có họ tên.",
                    source_row, current.household_id, source_fields=("person_name", "cccd", "birth_date")))

            sheet_number = _mapped(row, mapping, "sheet_number")
            parcel_number = _mapped(row, mapping, "parcel_number")
            area = _mapped(row, mapping, "area")
            location = _mapped(row, mapping, "land_location")
            gcn_values = {
                key: _mapped(row, mapping, key)
                for key in mapping
                if key.startswith("gcn_") and not is_blank(_mapped(row, mapping, key))
            }
            # A person/member row may contain descriptive cells but no parcel.
            # When GCN and all three parcel essentials are absent, ignore the
            # parcel portion instead of reporting a partially empty parcel.
            has_parcel_content = any(
                not is_blank(value)
                for value in (sheet_number, parcel_number, area, *gcn_values.values())
            )
            if has_parcel_content:
                missing = [
                    label
                    for label, value in (
                        ("Số tờ", sheet_number),
                        ("Số thửa", parcel_number),
                        ("Diện tích", area),
                    )
                    if is_blank(value)
                ]
                if missing:
                    issues.append(
                        ValidationIssue(
                            Severity.WARNING,
                            "INVALID_PARCEL",
                            f"Không tạo thửa vì thiếu: {', '.join(missing)}.",
                            source_row,
                            current.household_id,
                        )
                    )
                elif not normalize_land_identifier(sheet_number) or not normalize_land_identifier(parcel_number):
                    issues.append(
                        ValidationIssue(
                            Severity.WARNING,
                            "INVALID_PARCEL_IDENTIFIER",
                            "Không tạo thửa vì Số tờ/Số thửa phải là số nguyên dương và không được chứa chữ cái.",
                            source_row,
                            current.household_id,
                            value=f"{excel_identifier(sheet_number)}/{excel_identifier(parcel_number)}",
                        )
                    )
                else:
                    if profile.gcn_mode == "all_without":
                        gcn_values = {}
                    certificate = Certificate(gcn_values)
                    if profile.gcn_mode == "with_gcn" and not certificate.has_data:
                        issues.append(
                            ValidationIssue(
                                Severity.WARNING,
                                "EXPECTED_GCN_MISSING",
                                "Chế độ dữ liệu có GCN nhưng thửa này chưa có thông tin GCN.",
                                source_row,
                                current.household_id,
                            )
                        )
                    current.parcels.append(
                        Parcel(
                            normalize_land_identifier(sheet_number),
                            normalize_land_identifier(parcel_number),
                            normalize_area(area),
                            normalize_whitespace(location),
                            certificate,
                            source_row,
                            dict(row),
                        )
                    )

        finish(current)
        cross_removed, cross_conflicts = self._cross_household_duplicates(households, issues, profile)
        duplicate_count += cross_removed
        stats = {
            "households": len(households),
            "people": sum(len(household.people) for household in households),
            "parcels": sum(len(household.parcels) for household in households),
            "duplicates": duplicate_count,
            "cross_household_conflicts": cross_conflicts,
            "summary_rows_skipped": summary_count,
        }
        return households, issues, stats

    @staticmethod
    def _cross_household_duplicates(households: list[Household], issues: list[ValidationIssue],
                                    profile: MappingProfile) -> tuple[int, int]:
        """Apply the TBXN rule to one tờ/thửa listed under several households.

        The same owner repeating an identical parcel keeps the first row. Any other
        repeat is a source conflict: the notice builder issues no TBXN for it, so
        the VBDLIS row must not reference one either.
        """
        def owner(household: Household) -> tuple[str, str]:
            head = next((p for p in household.people if p.is_head), household.people[0] if household.people else None)
            return (normalize_name(head.name).casefold(), head.cccd) if head else ("", "")

        occurrences: dict[tuple[str, str], list[tuple[Household, Parcel]]] = defaultdict(list)
        for household in households:
            for parcel in household.parcels:
                if all(parcel.identity_key):
                    occurrences[parcel.identity_key].append((household, parcel))
        drop: set[int] = set()
        removed = conflicts = 0
        for key, found in occurrences.items():
            if len({id(household) for household, _ in found}) < 2:
                continue
            rows = ", ".join(str(parcel.source_row) for _, parcel in found)
            first_household, first_parcel = found[0]
            same = all(parcel.duplicate_key == first_parcel.duplicate_key
                       and parcel.certificate.signature == first_parcel.certificate.signature
                       and owner(household) == owner(first_household)
                       for household, parcel in found[1:])
            if same:
                for household, parcel in found[1:]:
                    drop.add(id(parcel))
                    removed += 1
                    issues.append(ValidationIssue(
                        Severity.WARNING, "DUPLICATE_PARCEL_ACROSS_HOUSEHOLDS",
                        f"Cùng chủ hộ, cùng tờ/thửa đã có ở dòng {first_parcel.source_row}; chỉ giữ một dòng.",
                        parcel.source_row, household.household_id, value=f"{key[0]}/{key[1]} (dòng {rows})"))
                continue
            conflicts += 1
            skip = profile.skip_invalid_data
            for household, parcel in found:
                if skip:
                    drop.add(id(parcel))
                issues.append(ValidationIssue(
                    Severity.WARNING if skip else Severity.ERROR, "PARCEL_CONFLICT_ACROSS_HOUSEHOLDS",
                    f"Tờ/thửa {key[0]}/{key[1]} có ở nhiều hộ khác nhau (dòng {rows}). "
                    + ("Đã bỏ cả nhóm, giống công cụ tạo TBXN." if skip else "Sửa số tờ/thửa trong file nguồn trước khi xuất."),
                    parcel.source_row, household.household_id, value=f"{key[0]}/{key[1]}",
                    source_fields=("sheet_number", "parcel_number")))
        if drop:
            for household in households:
                household.parcels = [parcel for parcel in household.parcels if id(parcel) not in drop]
        return removed, conflicts
