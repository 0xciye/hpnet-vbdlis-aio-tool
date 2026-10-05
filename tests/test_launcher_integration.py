import json
import logging
import os
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from PySide6.QtGui import QColor, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication, QComboBox, QMessageBox, QTableWidget

from launcher import EXTERNAL_TOOLS, ToolLauncher, resource_path
from tools.runtime_paths import tool_settings_path


@pytest.fixture(scope="module")
def app():
    app = QApplication.instance() or QApplication(["integration", "-platform", "offscreen"])
    app.setStyle("Fusion")
    fonts = Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts"
    for filename in ("segoeui.ttf", "segoeuib.ttf", "seguisym.ttf"):
        if (fonts / filename).exists():
            QFontDatabase.addApplicationFont(str(fonts / filename))
    palette = QPalette()
    for role in (QPalette.Window, QPalette.Base, QPalette.Button):
        palette.setColor(role, QColor("#202020"))
    for role in (QPalette.Text, QPalette.WindowText, QPalette.ButtonText):
        palette.setColor(role, QColor("#ffffff"))
    app.setPalette(palette)
    return app


@pytest.fixture
def hub(app, monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.chdir(tmp_path)
    window = ToolLauncher()
    def fail_dialog(*args):
        raise AssertionError(f"Tool startup failed: {args[-1]}")
    with patch("launcher.QMessageBox.critical", side_effect=fail_dialog):
        yield window
    for tool in window.open_tools:
        tool.close()
    window.close()
    for logger in [logging.getLogger(), logging.getLogger("SignedPdfCleaner")]:
        for handler in logger.handlers[:]:
            filename = getattr(handler, "baseFilename", "")
            if filename and str(tmp_path) in filename:
                handler.close()
                logger.removeHandler(handler)
    app.processEvents()


def test_ten_cards_and_resource_paths_independent_of_cwd(hub):
    assert set(hub.tool_buttons) == {"excel", "registration", "validation", "rename", "cleaner", "downloader", "upload", "approve", "notice", "duplicate_parcel"}
    assert Path(resource_path("tools/vbdlis_excel_builder/config/template_schema.json")).is_file()
    assert not hub.windowIcon().isNull()
    assert hub.repair_button.text() == "Sửa chữa"
    assert hub.repair_button.accessibleName() == "Sửa chữa cài đặt"


def test_validation_tool_opens_as_independent_window(hub):
    hub.launch_excel_builder()
    hub.launch_vbdlis_validation()
    window = hub.tool_windows["validation"]
    assert window.windowTitle() == "VBDLIS Upload Data Validation"
    assert not window.windowIcon().isNull()
    assert window.windowIcon().cacheKey() != hub.tool_windows["excel"].windowIcon().cacheKey()


def test_registration_builder_opens_from_launcher(hub):
    hub.launch_registration_builder()
    window = hub.tool_windows["registration"]
    assert window.windowTitle() == "Tạo DDK đất đai"
    assert not window.windowIcon().isNull()
    assert window.template.text().endswith("Mau_so_21.docx")
    assert window.placeholder_table.rowCount() == 11
    assert window.status.text().startswith("Đã nạp sẵn mẫu Word")


def test_new_excel_utilities_open_as_independent_windows(hub):
    hub.launch_duplicate_parcel()
    assert hub.tool_windows["duplicate_parcel"].windowTitle() == "Kiểm tra & Làm sạch thửa trùng"
    assert "data_normalizer" not in hub.tool_windows


def test_excel_utilities_show_real_worker_completion_and_error_states(hub, app):
    for launch, key in ((hub.launch_duplicate_parcel, "duplicate_parcel"),):
        launch(); window = hub.tool_windows[key]
        gate = threading.Event()
        window._run(
            lambda current_gate=gate: current_gate.wait(2) or "done",
            lambda _, current_window=window: current_window.statusBar().showMessage("Hoàn tất kiểm thử."),
        )
        app.processEvents()
        assert window.progress.isVisible() and not window.isEnabled()
        gate.set()
        deadline = time.monotonic() + 3
        while window.worker and time.monotonic() < deadline:
            app.processEvents(); time.sleep(0.01)
        assert window.worker is None and window.isEnabled() and not window.progress.isVisible()
        assert window.statusBar().currentMessage().startswith("Hoàn tất")
        with patch.object(QMessageBox, "warning"):
            window._run(lambda: (_ for _ in ()).throw(ValueError("synthetic failure")), lambda _: None)
            deadline = time.monotonic() + 3
            while window.worker and time.monotonic() < deadline:
                app.processEvents(); time.sleep(0.01)
        assert "thất bại" in window.statusBar().currentMessage()


def test_notice_builder_reuse_theme_and_offline_service(hub,app):
    from tools.notice_builder.smoke import run
    original=app.palette().color(QPalette.Base)
    hub.tool_buttons["notice"].click(); app.processEvents(); window=hub.tool_windows["notice"]
    window.inputs["village"].setText("Thôn đang nhập")
    hub.launch_notice_builder()
    assert hub.tool_windows["notice"] is window and window.inputs["village"].text()=="Thôn đang nhập"
    assert app.palette().color(QPalette.Base)==original
    assert window.palette().color(QPalette.Base).lightness()>220
    assert run(window)["status"]=="PASS"


def test_excel_direct_from_launcher_has_light_theme_without_changing_app(hub, app):
    original = app.palette().color(QPalette.Base)
    hub.tool_buttons["excel"].click()
    app.processEvents()
    window = hub.tool_windows["excel"]
    app.processEvents()
    assert app.palette().color(QPalette.Base) == original
    assert window.palette().color(QPalette.Base).lightness() > 220
    assert window.palette().color(QPalette.WindowText).lightness() < 100
    assert window.styleSheet() and not window.windowIcon().isNull()
    assert window.tabs.count() == 5
    for combo in window.findChildren(QComboBox):
        assert combo.view().palette().color(QPalette.Base).lightness() > 200
    # The fixture's dark system palette must not leak into the light builder
    # (regression: dark settings page behind white inputs and unreadable labels).
    window.resize(1200, 800)
    window.tabs.setCurrentWidget(window.settings_page)
    app.processEvents()
    image = window.settings_page.grab().toImage()
    assert image.pixelColor(4, image.height() // 2).lightness() > 200
    assert window.palette().color(QPalette.Mid).lightness() > 60
    assert (Path(os.environ["APPDATA"]) / "VBDLIS Excel Builder/logs/app.log").exists()


def test_opening_twice_reuses_window_and_preserves_unsaved_fields(hub):
    hub.launch_excel_builder()
    first = hub.tool_windows["excel"]
    first.settings_page.commune_code.setText("10930")
    hub.launch_excel_builder()
    assert hub.tool_windows["excel"] is first
    assert len(hub.open_tools) == 1
    assert first.settings_page.commune_code.text() == "10930"


def test_reopen_after_qt_window_was_destroyed_creates_a_fresh_window(hub):
    class ClosedWindow:
        def windowTitle(self):
            raise RuntimeError("wrapped C/C++ object has been deleted")

    closed = ClosedWindow()
    hub.tool_windows["notice"] = closed
    hub.open_tools.append(closed)
    hub._open_python("notice", lambda: __import__("tools.notice_builder.ui", fromlist=["MainWindow"]).MainWindow())
    assert hub.tool_windows["notice"] is not closed
    assert closed not in hub.open_tools
    hub.tool_windows["notice"].close()


def test_search_muc29_does_not_change_hidden_rules_and_fixed_value_is_saved(hub, app):
    hub.launch_excel_builder()
    page = hub.tool_windows["excel"].advanced_page
    before = page.rules()
    page.search.setText("thoi han su dung")
    app.processEvents()
    row = next(i for i, schema in enumerate(page.schemas) if schema.field_id == "MUC_29")
    assert not page.table.isRowHidden(row)
    assert page.rules() == before
    page.table.setCurrentCell(row, 6)
    assert "Thời hạn sử dụng" in page.field_details.text()
    mode = page.table.cellWidget(row, 4)
    mode.setCurrentIndex(mode.findData("fixed"))
    page.table.cellWidget(row, 6).setText("Không xác định")
    assert page.rules()["MUC_29"]["default"] == "Không xác định"
    assert page.rules()["MUC_29"]["mode"] == "fixed"
    page.search.clear()
    assert all(not page.table.isRowHidden(i) for i in range(page.table.rowCount()))
    for key in before.keys() - {"MUC_29"}:
        assert page.rules()[key] == before[key]


def test_other_python_tools_open_and_persist_separate_settings(hub, app, tmp_path):
    hub.launch_auto_rename()
    hub.launch_pdf_cleaner()
    rename, cleaner = hub.tool_windows["rename"], hub.tool_windows["cleaner"]
    assert rename.settings_file != cleaner.settings_file
    rename.txt_excel.setText("C:/Dữ liệu/nguồn.xlsx")
    cleaner.txt_folder.setText("C:/Dữ liệu/PDF")
    rename.close(); cleaner.close()
    assert json.loads(rename.settings_file.read_text(encoding="utf-8"))["excel"].endswith("nguồn.xlsx")
    assert json.loads(cleaner.settings_file.read_text(encoding="utf-8"))["folder"].endswith("PDF")
    assert not (tmp_path / "settings.json").exists()
    assert not (tmp_path / "config.json").exists()
    assert cleaner.logger.log_dir.is_relative_to(Path(os.environ["APPDATA"]))


def test_legacy_settings_migration_is_non_destructive(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    monkeypatch.chdir(tmp_path)
    old = tmp_path / "settings.json"
    old.write_text(json.dumps({"excel":"gốc.xlsx", "source":"files", "output":"out"}), encoding="utf-8")
    snapshot = old.read_bytes()
    target = tool_settings_path("Auto Rename", "settings.json", tmp_path, {"excel", "source", "output"})
    assert target.read_bytes() == snapshot == old.read_bytes()
    target.write_text('{"keep":"new settings"}', encoding="utf-8")
    tool_settings_path("Auto Rename", "settings.json", tmp_path, {"excel", "source", "output"})
    assert json.loads(target.read_text())["keep"] == "new settings"
    assert old.read_bytes() == snapshot


def test_external_tools_route_to_own_exe_and_working_folder_without_running(hub,app):
    with patch("launcher.subprocess.Popen") as popen:
        for key, (folder, executable) in EXTERNAL_TOOLS.items():
            hub.tool_buttons[key].click()
            app.processEvents()
            args, kwargs = popen.call_args
            target = Path(resource_path(f"nodes_tools/{folder}")) / executable
            assert target.is_file()
            assert args[0] == [str(target)]
            assert kwargs["cwd"] == str(target.parent)
    assert popen.call_count == 3


def test_successful_update_handoff_uses_pending_version_without_crashing(hub, tmp_path):
    staged = tmp_path / "staged app"
    staged.mkdir()
    hub.pending_update_version = "1.10.0"
    with (patch("auto_update.launch_installer") as launch,
          patch.object(hub, "set_latest_version") as show_version,
          patch("launcher.QApplication.quit") as quit_app,
          patch("launcher.QTimer.singleShot") as delayed_exit):
        hub._install_update(staged)
    launch.assert_called_once_with(staged, "1.10.0")
    show_version.assert_called_once_with("1.10.0")
    quit_app.assert_called_once_with()
    delayed_exit.assert_called_once()


def test_repair_handoff_uses_verified_package_version(hub, tmp_path):
    staged = tmp_path / "official staged app"
    with patch.object(hub, "_install_update") as install:
        hub._repair_ready({"app": staged, "version": "1.10.0"})
    assert hub.pending_update_version == "1.10.0"
    install.assert_called_once_with(staged)


def test_terminal_update_transaction_is_reported_only_once(hub, app, tmp_path, monkeypatch):
    state_dir = tmp_path / "updater/state"
    state_dir.mkdir(parents=True)
    (state_dir / "transaction.json").write_text(json.dumps({
        "transaction_id": "a" * 32, "state": "ROLLED_BACK",
        "current_version": "1.9.0", "target_version": "1.10.0",
    }), encoding="utf-8")
    monkeypatch.setattr("update_diagnostics.updater_data_dir", lambda: tmp_path / "updater")
    sent = []
    hub.license_client = SimpleNamespace(
        enabled=True,
        report_update_status=lambda *args, **kwargs: sent.append((args, kwargs)) or True,
    )
    hub._report_pending_update_transaction()
    deadline = time.monotonic() + 2
    marker = state_dir / f"telemetry-{'a' * 32}.sent"
    while not marker.exists() and time.monotonic() < deadline:
        app.processEvents(); time.sleep(.01)
    assert marker.is_file()
    assert sent == [(("ROLLED_BACK",), {
        "old_version": "1.9.0", "target_version": "1.10.0",
        "error_code": "UPDATE_ROLLBACK_TRIGGERED",
    })]
    hub._report_pending_update_transaction()
    assert len(sent) == 1


def test_invalid_license_configuration_blocks_tools_instead_of_bypassing(hub):
    hub.license_client = None
    hub.license_error = "Cấu hình license không hợp lệ."
    with patch("launcher.QMessageBox.warning") as warning:
        assert hub.ensure_license() is False
    warning.assert_called_once()


def test_packaged_smoke_test_bypasses_interactive_license_gate(hub):
    hub.license_client = None
    with patch.object(sys, "argv", ["launcher.exe", "--smoke-test"]):
        assert hub.ensure_license() is True


def test_all_tabs_editor_heights_under_dark_desktop(hub, app):
    hub.launch_excel_builder()
    window = hub.tool_windows["excel"]
    checked = 0
    for width, height in ((1100,700),(1450,900)):
        window.resize(width,height)
        for index in range(window.tabs.count()):
            window.tabs.setCurrentIndex(index)
            app.processEvents()
            for table in window.tabs.currentWidget().findChildren(QTableWidget):
                for row in range(table.rowCount()):
                    for col in range(table.columnCount()):
                        editor = table.cellWidget(row,col)
                        if editor:
                            assert editor.minimumSizeHint().height() <= table.rowHeight(row)
                            checked += 1
    assert checked >= 646
