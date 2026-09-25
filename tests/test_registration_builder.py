from tools.registration_builder.core.models import RegistrationRecord
from tools.registration_builder.core.template import TemplateInspector
from tools.registration_builder.paths import default_template_path


def test_bundled_mau_so_21_is_the_default_template():
    path = default_template_path()
    inspection = TemplateInspector().inspect(path)
    assert path.name == "Mau_so_21.docx"
    assert inspection.placeholders == (
        "DIA_CHI", "DIEN_TICH", "HO_TEN", "NGAY_SINH", "NGAY_THANG",
        "SO_CCCD", "SO_THUA", "SO_TO", "TEN_XA", "XA", "XU_DONG",
    )
    assert inspection.required_suggestions["FULL_NAME"] == "HO_TEN"


def test_registration_record_exposes_system_field_aliases_to_word_renderer():
    record = RegistrationRecord(
        source_row=2,
        household_id="1",
        full_name="Nguyễn Văn Kiểm Thử",
        birth_date="15/08/1985",
        identity_number="031080001234",
        map_sheet_number="10",
        parcel_number="300",
        area="125.5",
        field_name="Đồng Mới",
    )
    values = record.as_template_values()
    assert values["IDENTITY_NUMBER"] == values["SO_CCCD"] == "031080001234"
    assert values["PARCEL_NUMBER_PRIMARY"] == values["SO_THUA"] == "300"
