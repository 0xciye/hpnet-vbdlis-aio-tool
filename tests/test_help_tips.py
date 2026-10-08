"""Every "?" explanation must land beside a real field label in its tool."""
import importlib

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QFormLayout, QLabel, QLineEdit, QWidget

from tools.help_tips import HelpTip, help_key, install_help_tips
from tools.help_texts import TOOL_HELP

WINDOWS = {
    "notice": ("tools.notice_builder.ui", "MainWindow"),
    "registration": ("tools.registration_builder.ui", "RegistrationWindow"),
    "excel": ("tools.vbdlis_excel_builder.ui.main_window", "MainWindow"),
    "validation": ("tools.vbdlis_validation.ui", "MainWindow"),
    "duplicate_parcel": ("tools.duplicate_parcel.ui", "MainWindow"),
    "rename": ("tools.hpnet_file_generator.ui.main_window", "MainWindow"),
    "cleaner": ("tools.signed_pdf_cleaner.ui.main_window", "MainWindow"),
}


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["help-tips", "-platform", "offscreen"])


@pytest.mark.parametrize("tool", sorted(WINDOWS))
def test_every_explanation_matches_a_label(app, tool):
    module, name = WINDOWS[tool]
    window = getattr(importlib.import_module(module), name)()
    try:
        expected = set(TOOL_HELP[tool])
        assert window.help_tips == expected, f"Không tìm thấy nhãn cho: {sorted(expected - window.help_tips)}"
        tips = window.findChildren(HelpTip)
        assert len(tips) >= len(expected)
        assert all(tip.toolTip() and tip.accessibleName().startswith("Giải thích: ") for tip in tips)
    finally:
        window.close(); window.deleteLater()


def test_tip_sits_after_label_text_and_follows_visibility(app):
    root = QWidget(); form = QFormLayout(root)
    field = QLineEdit(); form.addRow("Mã xã *", field)
    other = QLineEdit(); form.addRow("Không có giải thích", other)
    matched = install_help_tips(root, {"Mã xã": "Mã đơn vị hành chính gồm 5 chữ số."})
    root.resize(400, 120); root.show(); app.processEvents()
    label = form.labelForField(field)
    tip = label._help_tip
    assert matched == {"Mã xã"} and len(root.findChildren(HelpTip)) == 1
    assert tip.parentWidget() is label.parentWidget()
    assert tip.x() > label.x() and tip.geometry().right() <= label.geometry().right() + 1
    assert field.accessibleDescription() == "Mã đơn vị hành chính gồm 5 chữ số."
    label.hide(); app.processEvents()
    assert not tip.isVisible()
    label.show(); app.processEvents()
    assert tip.isVisible()
    label.setEnabled(False)
    assert tip.isEnabled()  # Help stays readable while the field is locked.
    root.close()


def test_keys_ignore_stars_colons_and_case():
    assert help_key("Mã xã (5 chữ số) *:") == help_key("mã xã (5 chữ số)")
    assert help_key("<b>Thư mục</b>:") == "thư mục"
