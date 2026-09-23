from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from openpyxl import Workbook

from tools.vbdlis_excel_builder.core.auto_mapper import AutoMapper
from tools.vbdlis_excel_builder.core.file_pattern_resolver import FilePatternResolver
from tools.vbdlis_excel_builder.core.household_parser import HouseholdParser
from tools.vbdlis_excel_builder.core.source_reader import SourceColumn, SourceReader
from tools.vbdlis_excel_builder.core.template_schema_reader import TemplateSchemaReader
from tools.vbdlis_excel_builder.core.transform_engine import TransformEngine
from tools.vbdlis_excel_builder.core.validator import Validator
from tools.vbdlis_excel_builder.models import DocumentTemplate, MappingProfile, Severity
from tools.vbdlis_excel_builder.models.mapping_profile import DEFAULT_ITEM_49


PROJECT = Path(__file__).resolve().parents[1]


def schemas():
    return TemplateSchemaReader(PROJECT / "config" / "template_schema.json").read(
        PROJECT / "resources" / "BieuMauThuThapThongTinGiayChungNhan.xlsx"
    )[2]


def profile() -> MappingProfile:
    return MappingProfile(
        commune_code="01001",
        address="Địa chỉ thử nghiệm",
        source_mapping={
            "household_stt": "A", "person_name": "B", "cccd": "C",
            "sheet_number": "D", "parcel_number": "E", "area": "F",
            "land_location": "G", "gcn_issue_number": "H",
        },
    )


def transform(rows, current_profile=None):
    current_profile = current_profile or profile()
    households, parse_issues, _ = HouseholdParser().parse(rows, current_profile)
    output, issues, stats = TransformEngine().transform(households, schemas(), current_profile)
    return output, parse_issues + issues, stats


def test_default_patterns_use_gcn_and_gt_when_gcn_exists():
    output, issues, _ = transform([
        {"_row": 2, "A": 1, "B": "A", "C": "031204001234", "D": 12, "E": 105,
         "F": 100, "H": "CS123456"},
    ])
    assert output[0]["C"] == "CS123456"  # Mục 2
    assert output[0]["AX"] == "CS123456-GCN.pdf, CS123456-GT.pdf"
    assert not [issue for issue in issues if issue.severity == Severity.ERROR]


def test_default_patterns_keep_legacy_names_without_gcn():
    output, _, _ = transform([
        {"_row": 2, "A": 1, "B": "A", "C": "031204001234", "D": 12, "E": 105, "F": 100},
    ])
    expected_stem = "CHUACOGIAY_01001_12_105"
    assert output[0]["C"] == expected_stem
    assert output[0]["AX"] == f"{expected_stem}-TBXN.pdf, {expected_stem}-DDK.pdf"


def test_mixed_gcn_rows_resolve_per_parcel():
    rows = [
        {"_row": 2, "A": 1, "B": "A", "C": "031204001234", "D": 12, "E": 101, "F": 100, "H": "CS001"},
        {"_row": 3, "D": 12, "E": 102, "F": 100, "H": ""},
        {"_row": 4, "D": 12, "E": 103, "F": 100, "H": "CS003"},
        {"_row": 5, "D": 12, "E": 104, "F": 100, "H": None},
    ]
    output, _, stats = transform(rows)
    assert [row["AX"].split(", ")[0] for row in output] == [
        "CS001-GCN.pdf",
        "CHUACOGIAY_01001_12_102-TBXN.pdf",
        "CS003-GCN.pdf",
        "CHUACOGIAY_01001_12_104-TBXN.pdf",
    ]
    assert stats["with_gcn"] == 2
    assert stats["without_gcn"] == 2


def test_one_or_no_documents_are_valid():
    only_gt = profile()
    only_gt.documents[0].enabled = False
    output, issues, _ = transform([
        {"_row": 2, "A": 1, "B": "A", "C": "031204001234", "D": 1, "E": 2, "F": 3, "H": "GCN01"},
    ], only_gt)
    assert output[0]["AX"] == "GCN01-GT.pdf"
    assert not [issue for issue in issues if issue.severity == Severity.ERROR]

    none = profile()
    for document in none.documents:
        document.enabled = False
    output, issues, _ = transform([
        {"_row": 2, "A": 1, "B": "A", "C": "031204001234", "D": 1, "E": 2, "F": 3},
    ], none)
    assert output[0]["AX"] == ""
    assert not [issue for issue in Validator().validate_output(output, schemas(), none)
                if issue.severity == Severity.ERROR]


def test_custom_document_and_gcn_in_middle_of_name():
    current = profile()
    current.documents = [
        DocumentTemplate("PHIEUKIEMTRA", True, False, "HoSo_{{GCN}}_BienBan.pdf", "HoSo_{{SOTO}}_BienBan.pdf"),
        DocumentTemplate("MID", True, False, "TBXN_{{GCN}}_2026.pdf", ""),
    ]
    output, _, _ = transform([
        {"_row": 2, "A": 1, "B": "A", "C": "031204001234", "D": 1, "E": 2, "F": 3, "H": "CS 001234"},
    ], current)
    assert output[0]["AX"] == "HoSo_CS 001234_BienBan.pdf, TBXN_CS 001234_2026.pdf"


def test_required_unresolved_blocks_but_optional_unresolved_is_skipped():
    current = profile()
    current.documents = [
        DocumentTemplate("BATBUOC", True, True, "{{GCN}}-BATBUOC.pdf", ""),
        DocumentTemplate("TUYCHON", True, False, "{{GCN}}-TUYCHON.pdf", ""),
    ]
    output, issues, stats = transform([
        {"_row": 2, "A": 1, "B": "A", "C": "031204001234", "D": 1, "E": 2, "F": 3},
    ], current)
    assert output[0]["AX"] == ""
    assert stats["missing_required_documents"] == 1
    assert stats["optional_documents_skipped"] == 1
    assert any(issue.code == "MISSING_REQUIRED_DOCUMENT" and issue.severity == Severity.ERROR for issue in issues)
    assert any(issue.code == "OPTIONAL_DOCUMENT_SKIPPED" and issue.severity == Severity.INFO for issue in issues)


def test_legacy_config_migrates_without_losing_custom_patterns():
    migrated_default = MappingProfile.from_dict({"item_49_template": DEFAULT_ITEM_49})
    assert migrated_default.documents[0].primary_pattern == "{{GCN}}-GCN.pdf"
    assert migrated_default.documents[0].fallback_pattern.endswith("-TBXN.pdf")

    custom = "HoSo_{MA_XA}_{SO_TO}_{SO_THUA}-A.pdf"
    migrated_custom = MappingProfile.from_dict({"item_49_template": custom})
    assert len(migrated_custom.documents) == 1
    assert migrated_custom.documents[0].primary_pattern == custom
    assert migrated_custom.documents[0].fallback_pattern == custom


def test_double_and_single_brace_placeholders_and_windows_sanitizing():
    values = {"GCN": "CS:001", "SOTO": "12"}
    assert FilePatternResolver.resolve_pattern("{{GCN}}-{SOTO}.pdf", values) == "CS_001-12.pdf"


def test_plain_gcn_header_is_auto_mapped_and_leading_zero_text_is_preserved(tmp_path):
    columns = [SourceColumn(1, "A", "GCN")]
    assert AutoMapper().suggest(columns)["gcn_issue_number"] == "A"

    source = tmp_path / "gcn.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["GCN"])
    sheet.append(["001234"])
    workbook.save(source)
    workbook.close()
    assert SourceReader().read_rows(source, sheet.title, 1)[0]["A"] == "001234"


def test_row_without_gcn_sheet_parcel_and_area_does_not_create_invalid_parcel():
    current = profile()
    rows = [{"_row": 2, "A": 1, "B": "A", "C": "031204001234", "G": "Mô tả phụ"}]
    households, issues, _ = HouseholdParser().parse(rows, current)
    assert len(households) == 1
    assert households[0].parcels == []
    assert not [issue for issue in issues if issue.code == "INVALID_PARCEL"]


class DocumentPatternTests(unittest.TestCase):
    """Expose the scenario functions to the project's unittest build runner."""

    def test_default_patterns_use_gcn_and_gt_when_gcn_exists(self):
        test_default_patterns_use_gcn_and_gt_when_gcn_exists()

    def test_default_patterns_keep_legacy_names_without_gcn(self):
        test_default_patterns_keep_legacy_names_without_gcn()

    def test_mixed_gcn_rows_resolve_per_parcel(self):
        test_mixed_gcn_rows_resolve_per_parcel()

    def test_one_or_no_documents_are_valid(self):
        test_one_or_no_documents_are_valid()

    def test_custom_document_and_gcn_in_middle_of_name(self):
        test_custom_document_and_gcn_in_middle_of_name()

    def test_required_unresolved_blocks_but_optional_unresolved_is_skipped(self):
        test_required_unresolved_blocks_but_optional_unresolved_is_skipped()

    def test_legacy_config_migrates_without_losing_custom_patterns(self):
        test_legacy_config_migrates_without_losing_custom_patterns()

    def test_double_and_single_brace_placeholders_and_windows_sanitizing(self):
        test_double_and_single_brace_placeholders_and_windows_sanitizing()

    def test_plain_gcn_header_is_auto_mapped_and_leading_zero_text_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            test_plain_gcn_header_is_auto_mapped_and_leading_zero_text_is_preserved(Path(directory))

    def test_row_without_gcn_sheet_parcel_and_area_does_not_create_invalid_parcel(self):
        test_row_without_gcn_sheet_parcel_and_area_does_not_create_invalid_parcel()
