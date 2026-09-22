import pytest
from PySide6.QtWidgets import QApplication, QLineEdit, QMainWindow, QPushButton, QTableWidget

from launcher import ToolLauncher
from launcher_ui.components import polish_window


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["ui-v2-shell", "-platform", "offscreen"])


def test_launcher_exposes_v2_shell_actions_and_compact_license_status(app):
    window = ToolLauncher()
    view = window.launcher_view
    assert view.findChild(object, "appHeader") is not None
    assert view.findChild(object, "headerLicense") is not None
    assert view.findChild(object, "headerUpdate") is not None
    assert view.findChild(object, "headerHelp") is not None
    assert view.findChild(object, "licenseExpiryBanner") is not None
    assert view.header_license.text()
    window.close()


def test_shared_component_polish_sets_roles_and_table_defaults(app):
    window = QMainWindow()
    body = QMainWindow()
    button = QPushButton("Xuất báo cáo", body)
    danger = QPushButton("Xóa dữ liệu", body)
    field = QLineEdit(body)
    table = QTableWidget(0, 1, body)
    polish_window(body)
    assert button.property("role") == "primary"
    assert danger.property("role") == "danger"
    assert field.isClearButtonEnabled()
    assert table.alternatingRowColors() and table.selectionBehavior() == QTableWidget.SelectRows
    window.close(); body.close()
