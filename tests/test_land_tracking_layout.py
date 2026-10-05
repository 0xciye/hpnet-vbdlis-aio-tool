"""TBXN and DDK read the commune land-tracking sheet layout (Quý Dương style).

The layout has title rows, a two-row merged header, a "Vị trí/ Xứ đồng" column
that holds numbers, the real "Xứ đồng" under the "Diện tích đất (m2)" group,
and household continuation rows. Data here is synthetic.
"""
from datetime import datetime

from openpyxl import Workbook

from tools.notice_builder.core import ColumnMapping, inspect_workbook, workbook_info
from tools.registration_builder.core.service import RegistrationService


def _land_tracking(path, *, with_stt_header=True, with_map_area=True):
    wb = Workbook()
    ws = wb.active
    ws.title = "Xóm 4"
    ws["A1"] = "UBND XÃ"
    ws["A3"] = "BẢNG THEO DÕI THU THẬP DỮ LIỆU ĐẤT ĐAI"
    top, sub = 5, 6
    singles = {"B": "", "C": "Tên hộ", "D": "Ngày tháng năm sinh", "L": "Vị trí/ Xứ đồng"}
    if with_stt_header:
        singles["A"] = "STT"
    for col, text in singles.items():
        if text:
            ws[f"{col}{top}"] = text
        ws.merge_cells(f"{col}{top}:{col}{sub}")
    ws[f"M{sub}"], ws[f"N{sub}"] = "Tờ bản đồ số", "Thửa đất số"
    ws[f"E{top}"] = "CCCD"; ws.merge_cells(f"E{top}:F{top}")
    ws[f"E{sub}"], ws[f"F{sub}"] = "SỐ", "NGÀY CẤP"
    ws[f"G{top}"] = "Địa chỉ"; ws.merge_cells(f"G{top}:K{top}")
    ws[f"G{sub}"], ws[f"K{sub}"] = "Hộ khẩu thường trú", "Nơi ở hiện nay"
    area_cols = ["O", "P", "Q"] if with_map_area else ["O", "P"]
    ws[f"O{top}"] = "Diện tích đất (m2)"; ws.merge_cells(f"O{top}:{area_cols[-1]}{top}")
    ws[f"O{sub}"] = "Diện tích giao (m2)"
    if with_map_area:
        ws[f"P{sub}"] = "Diện tích theo bản đồ"
    ws[f"{area_cols[-1]}{sub}"] = "Xứ đồng"
    xd = area_cols[-1]

    def row(stt, name, birth, cccd, sheet, parcel, given, mapped, field):
        r = ws.max_row + 1
        values = {"A": stt, "B": "Xóm 4", "C": name, "D": birth, "E": cccd, "L": sheet,
                  "M": sheet, "N": parcel, "O": given, xd: field}
        if with_map_area:
            values["P"] = mapped
        for col, value in values.items():
            ws[f"{col}{r}"] = value

    row(1, "Nguyễn Văn A", datetime(1963, 8, 10), "030063000001", 6, 395, 793, 789, "Đồng Chằm")
    row(None, None, None, None, 10, 1020, 893, 863, "Chùa Dệu")
    row(2, "Trần Thị B", "22/02/1979", "030179000002", 10, 1154, 898, 868, "Sau Đồng")
    wb.save(path)
    wb.close()
    return path, xd


def test_notice_builder_suggests_real_field_name_and_map_area(tmp_path):
    path, xd = _land_tracking(tmp_path / "xom4.xlsx")
    info = workbook_info(path)
    assert (info["header_row"], info["depth"]) == (5, 2)
    assert info["suggestions"] == {"household_index": "A", "owner": "C", "sheet": "M", "parcel": "N",
                                   "area": "P", "location": xd, "identity": "E", "birth_date": "D"}
    data = inspect_workbook(path, "Xóm 4", 5, 2, ColumnMapping(**info["suggestions"]))
    assert [(r.owner, r.sheet, r.parcel, r.area, r.location) for r in data.records] == [
        ("Nguyễn Văn A", "6", "395", "789", "Đồng Chằm"),
        ("Nguyễn Văn A", "10", "1020", "863", "Chùa Dệu"),
        ("Trần Thị B", "10", "1154", "868", "Sau Đồng"),
    ]
    assert all(not r.errors for r in data.records)
    assert data.records[1].identity == "030063000001"


def test_notice_builder_finds_untitled_stt_and_allocated_area(tmp_path):
    path, xd = _land_tracking(tmp_path / "xom3.xlsx", with_stt_header=False, with_map_area=False)
    suggestions = workbook_info(path)["suggestions"]
    assert suggestions["household_index"] == "A"
    assert suggestions["area"] == "O" and suggestions["location"] == xd


def test_registration_builder_maps_land_tracking_columns(tmp_path):
    path, xd = _land_tracking(tmp_path / "xom4.xlsx")
    service = RegistrationService()
    service.load_workbook(path, "Xóm 4")
    suggested = {field: item.column_letter for field, item in service.suggestions().items()}
    assert suggested == {"HOUSEHOLD_ID": "A", "FULL_NAME": "C", "BIRTH_DATE": "D",
                         "IDENTITY_NUMBER": "E", "MAP_SHEET_NUMBER": "M",
                         "PARCEL_NUMBER_PRIMARY": "N", "AREA": "P", "FIELD_NAME": xd}
    service.confirm_mapping({field: item.column_index for field, item in service.suggestions().items()})
    records, stats = service.parse()
    assert stats["valid"] == 3 and stats["errors"] == 0
    assert [(r.full_name, r.birth_date, r.identity_number, r.parcel_number, r.area, r.field_name)
            for r in records][:2] == [
        ("Nguyễn Văn A", "10/08/1963", "030063000001", "395", "789", "Đồng Chằm"),
        ("Nguyễn Văn A", "10/08/1963", "030063000001", "1020", "863", "Chùa Dệu"),
    ]


def test_registration_builder_uses_allocated_area_when_no_map_area(tmp_path):
    path, _ = _land_tracking(tmp_path / "xom3.xlsx", with_map_area=False)
    service = RegistrationService()
    service.load_workbook(path, "Xóm 4")
    assert service.suggestions()["AREA"].column_letter == "O"


def _cross_household_source(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Nguồn"
    ws.append(["STT", "Tên hộ", "CCCD", "Ngày sinh", "Tờ", "Thửa", "Diện tích", "Xứ đồng"])
    ws.append([1, "Nguyễn Văn A", "030063000001", "1963", 53, 100, 400, "Đồng Chằm"])
    ws.append([None, None, None, None, 53, 228, 495, "Mả Dà"])
    ws.append([2, "Trần Văn B", "030063000002", "1964", 57, 235, 759, "Ngo Lô 4"])
    ws.append([3, "Lê Thị C", "030163000003", "1965", 53, 228, 495, "Đồng Dộc"])
    ws.append([4, "Trần Văn B", "030063000002", "1964", 57, 235, 759, "Ngo Lô 4"])
    wb.save(path)
    wb.close()
    return path


def test_parcel_repeated_across_households_matches_between_tbxn_and_vbdlis(tmp_path):
    """Lê Vũ case: VBDLIS referenced TBXN files the notice builder never created."""
    from pathlib import Path

    from tools.vbdlis_excel_builder.core import BuilderService
    from tools.vbdlis_excel_builder.models import MappingProfile

    path = _cross_household_source(tmp_path / "le-vu.xlsx")
    notices = inspect_workbook(path, "Nguồn", 1, 1, ColumnMapping(
        owner="B", sheet="E", parcel="F", area="G", location="H", identity="C",
        household_index="A", birth_date="D"))
    tbxn = {(r.sheet, r.parcel) for r in notices.valid_records}
    # Same owner listed twice keeps one notice; one parcel under two owners is blocked.
    assert tbxn == {("53", "100"), ("57", "235")}

    project = Path(__file__).resolve().parents[1] / "src" / "tools" / "vbdlis_excel_builder"
    service = BuilderService(project / "resources" / "BieuMauThuThapThongTinGiayChungNhan.xlsx",
                             project / "config" / "template_schema.json", diagnostics_dir=tmp_path / "logs")
    profile = MappingProfile(commune_code="10750", address="Lê Vũ", source_mapping={
        "household_stt": "A", "person_name": "B", "cccd": "C", "birth_date": "D",
        "sheet_number": "E", "parcel_number": "F", "area": "G", "land_location": "H"})
    result = service.process(path, "Nguồn", 1, profile)
    vbdlis = {(p.sheet_number, p.parcel_number) for h in result.households for p in h.parcels}
    assert vbdlis == tbxn
    codes = {issue.code for issue in result.issues}
    assert {"PARCEL_CONFLICT_ACROSS_HOUSEHOLDS", "DUPLICATE_PARCEL_ACROSS_HOUSEHOLDS"} <= codes
    assert result.stats["cross_household_conflicts"] == 1


def test_duplicate_means_same_sheet_and_same_parcel(tmp_path):
    """Only an equal tờ AND thửa is a duplicate; the same thửa on another tờ is a different parcel."""
    from pathlib import Path

    from tools.vbdlis_excel_builder.core import BuilderService
    from tools.vbdlis_excel_builder.models import MappingProfile

    path = tmp_path / "rule.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Nguồn"
    ws.append(["STT", "Tên hộ", "CCCD", "Ngày sinh", "Tờ", "Thửa", "Diện tích", "Xứ đồng"])
    ws.append([1, "Nguyễn Văn A", "030063000001", "1963", 53, 521, 400, "Mạ"])
    ws.append([2, "Trần Văn B", "030063000002", "1964", 56, 521, 300, "Gốc Đề"])   # same thửa, other tờ
    ws.append([3, "Lê Thị C", "030163000003", "1965", 53, 600, 200, "Chằm"])
    ws.append([4, "Phạm Văn D", "030063000004", "1966", 57, 600, 250, "Ngo"])       # same thửa, other tờ
    wb.save(path)
    wb.close()
    notices = inspect_workbook(path, "Nguồn", 1, 1, ColumnMapping(
        owner="B", sheet="E", parcel="F", area="G", location="H", identity="C",
        household_index="A", birth_date="D"))
    assert not any(r.duplicate_rows for r in notices.records)
    assert len(notices.valid_records) == 4

    project = Path(__file__).resolve().parents[1] / "src" / "tools" / "vbdlis_excel_builder"
    service = BuilderService(project / "resources" / "BieuMauThuThapThongTinGiayChungNhan.xlsx",
                             project / "config" / "template_schema.json", diagnostics_dir=tmp_path / "logs")
    result = service.process(path, "Nguồn", 1, MappingProfile(commune_code="10750", address="Lê Vũ", source_mapping={
        "household_stt": "A", "person_name": "B", "cccd": "C", "birth_date": "D",
        "sheet_number": "E", "parcel_number": "F", "area": "G", "land_location": "H"}))
    assert result.stats["cross_household_conflicts"] == 0 and result.stats["parcels"] == 4
