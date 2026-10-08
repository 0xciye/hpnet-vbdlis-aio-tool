"""Desktop hub: each tool retains its own data and confirmation gates."""
import subprocess
import sys
import os
import json
import re
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QSettings
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QAbstractItemView, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QMainWindow, QMessageBox, QProgressDialog, QPushButton, QScrollArea, QVBoxLayout, QWidget)
from auto_update import build_info, cleanup_legacy_previous_dirs
from license_client import LicenseClient, LicenseClientError

EXTERNAL_TOOLS = {
    "downloader": ("Downloader/HPNet PDF Downloader - VNEID APP", "HPNet PDF Downloader.exe"),
    "upload": ("Upload/HPNet Upload VB Du Thao - VNEID APP", "HPNet Upload VB Du Thao.exe"),
    "approve": ("Duyet/HPNet Duyet VB Du Thao - VNEID APP", "HPNet Duyet VB Du Thao.exe"),
}

TOOL_FEATURES = {
    "downloader": "hpnet", "upload": "hpnet", "approve": "hpnet",
    "notice": "prepare", "registration": "prepare", "excel": "prepare", "validation": "prepare",
    "duplicate_parcel": "prepare",
    "rename": "prepare", "cleaner": "prepare",
}

def resource_path(relative_path):
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return str(base / relative_path)

from launcher_ui.theme import apply_app_theme, style_for_mode, palette as launcher_palette
from launcher_ui.view import LauncherView, license_remaining_text

class ToolLauncher(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("HPNET & VBDLIS Tools • Trung tâm tác nghiệp hồ sơ")
        self.resize(1240, 860)
        self.setMinimumSize(900, 660)
        self.settings = QSettings("HPNet", "HPNet VBDLIS AIO Tool")
        saved_theme = str(self.settings.value("theme", "")).lower()
        # Use a predictable light default; the user controls the mode explicitly.
        self.dark_mode = saved_theme == "dark" if saved_theme in {"dark", "light"} else False
        os.environ["HPNET_THEME"] = "dark" if self.dark_mode else "light"
        # The chosen mode owns the whole app; otherwise a dark Windows palette
        # leaks into light tool windows (and vice versa).
        apply_app_theme(QApplication.instance(), self.dark_mode)
        self.setStyleSheet(style_for_mode(self.dark_mode))
        self.setPalette(launcher_palette(self.dark_mode))
        self.setWindowIcon(QIcon(resource_path("tools/vbdlis_excel_builder/resources/app_icon.ico")))
        self.open_tools = []
        self.tool_windows = {}
        self.external_processes = {}
        self.external_timers = {}
        self.tool_buttons = {}
        self._excel_logging_ready = False
        self.update_worker = None
        self.latest_worker = None
        self.current_version = str(build_info().get("version", "development"))
        self.license_worker = None
        self.telemetry_workers = set()
        self.license_status = None
        self.license_error = ""
        self.license_client = None
        try:
            self.license_client = LicenseClient(app_version=self.current_version,
                                                launcher_version=self.current_version)
            self.license_status = self.license_client.cached_status()
        except LicenseClientError as error:
            self.license_error = str(error)
        # Remove only backup directories created by legacy updater versions.
        # The current updater replaces the app in place and never creates them.
        cleanup_legacy_previous_dirs()
        self.setup_ui()
        self.statusBar().showMessage("Chọn công cụ để bắt đầu. Việc mở công cụ không tự động tải lên, duyệt hoặc xóa dữ liệu.")
        self._setup_version_status()
        self._update_license_label()

    @staticmethod
    def label(text, name=None):
        widget = QLabel(text)
        widget.setWordWrap(True)
        if name:
            widget.setObjectName(name)
        return widget

    def setup_ui(self):
        self.launcher_view = LauncherView(self)
        self.setCentralWidget(self.launcher_view)

    def set_theme_mode(self, mode):
        self.dark_mode = str(mode).lower() == "dark"
        self.settings.setValue("theme", "dark" if self.dark_mode else "light")
        os.environ["HPNET_THEME"] = "dark" if self.dark_mode else "light"
        app = QApplication.instance()
        apply_app_theme(app, self.dark_mode)
        self.setPalette(launcher_palette(self.dark_mode))
        self.setStyleSheet(style_for_mode(self.dark_mode))
        if hasattr(self, "launcher_view") and hasattr(self.launcher_view, "help_page"):
            self.launcher_view.help_page.apply_theme(self.dark_mode)
        if hasattr(self, "launcher_view"):
            self.launcher_view.apply_icon_theme(self.dark_mode)
        for window in app.topLevelWidgets():
            if window is self:
                continue
            if window.__class__.__module__.startswith("tools."):
                window.setPalette(launcher_palette(self.dark_mode))
                if window.__class__.__module__.startswith("tools.vbdlis_excel_builder"):
                    from tools.vbdlis_excel_builder.main import configure_window_appearance
                    configure_window_appearance(window)
                elif window.__class__.__module__.startswith("tools.notice_builder"):
                    from tools.notice_builder.presentation import apply_theme
                    apply_theme(window, self.dark_mode)
                else:
                    window.setStyleSheet(style_for_mode(self.dark_mode))
                for view in window.findChildren(QAbstractItemView):
                    view.setPalette(launcher_palette(self.dark_mode))
            window.style().unpolish(window); window.style().polish(window); window.update()

    def _setup_version_status(self):
        self.current_version_status = QLabel(f"Đang dùng: {self.current_version}")
        self.current_version_status.setObjectName("versionStatus")
        self.current_version_status.setAccessibleName("Phiên bản hiện tại")
        self.latest_version_status = QLabel("Mới nhất: đang kiểm tra…")
        self.latest_version_status.setObjectName("versionStatus")
        self.latest_version_status.setAccessibleName("Phiên bản mới nhất")
        self.update_now_button = QPushButton("Cập nhật ngay")
        self.update_now_button.setObjectName("updateNow")
        self.update_now_button.setAccessibleName("Cập nhật ngay")
        self.update_now_button.clicked.connect(lambda: self.check_for_updates(manual=True))
        self.repair_button = QPushButton("Sửa chữa")
        self.repair_button.setObjectName("updateNow")
        self.repair_button.setAccessibleName("Sửa chữa cài đặt")
        self.repair_button.clicked.connect(self.repair_installation)
        self.license_status_label = QLabel()
        self.license_status_label.setObjectName("versionStatus")
        self.license_button = QPushButton("Bản quyền")
        self.license_button.setObjectName("updateNow")
        self.license_button.clicked.connect(self.show_license_dialog)
        self.statusBar().addPermanentWidget(self.current_version_status)
        self.statusBar().addPermanentWidget(self.latest_version_status)
        self.statusBar().addPermanentWidget(self.license_status_label)

    def _update_license_label(self):
        if not getattr(self, "license_client", None):
            text = "Bản quyền: lỗi cấu hình"
        elif not self.license_client.enabled:
            text = "Bản quyền: chưa bật"
        elif (self.license_status and self.license_status.valid and
              self.license_status.source != "DISABLED"):
            offline = " · offline" if self.license_status.source == "OFFLINE" else ""
            text = f"Bản quyền · {license_remaining_text(self.license_status.claims)}{offline}"
        else:
            text = "Bản quyền: cần kích hoạt"
        if hasattr(self, "license_status_label"):
            self.license_status_label.setText(text)
        if hasattr(self, "launcher_view"):
            self.launcher_view.refresh_license_card()

    def _license_activated(self, status):
        self.license_status = status
        self.license_error = ""
        self._update_license_label()
        self._report_pending_update_transaction()

    def _send_update_telemetry(self, result, *, old_version=None, target_version="",
                               error_code="", marker=None):
        client = getattr(self, "license_client", None)
        if not client or not client.enabled:
            return
        from tools.qt_worker import Worker
        worker = Worker(lambda: client.report_update_status(
            result, old_version=old_version or self.current_version, target_version=target_version,
            error_code=error_code), self)
        self.telemetry_workers.add(worker)
        if marker is not None:
            def mark_sent(sent):
                if sent:
                    marker.parent.mkdir(parents=True, exist_ok=True)
                    marker.write_text("sent", encoding="ascii")
            worker.succeeded.connect(mark_sent)
        worker.finished.connect(lambda: self.telemetry_workers.discard(worker))
        worker.start()

    def _report_pending_update_transaction(self):
        try:
            from update_diagnostics import updater_data_dir
            state = json.loads((updater_data_dir() / "state" / "transaction.json")
                               .read_text(encoding="utf-8-sig"))
            transaction_id = str(state.get("transaction_id", ""))
            if not re.fullmatch(r"[0-9a-f]{32}", transaction_id):
                return
            result = {"SUCCESS": "SUCCESS", "ROLLED_BACK": "ROLLED_BACK",
                      "FAILED": "FAILED_INSTALL"}.get(str(state.get("state", "")))
            if not result:
                return
            marker = updater_data_dir() / "state" / f"telemetry-{transaction_id}.sent"
            if marker.exists():
                return
            error_code = "" if result == "SUCCESS" else (
                "UPDATE_ROLLBACK_TRIGGERED" if result == "ROLLED_BACK"
                else "UPDATE_REPLACEMENT_FAILED")
            self._send_update_telemetry(
                result, old_version=str(state.get("current_version", "")),
                target_version=str(state.get("target_version", "")),
                error_code=error_code, marker=marker)
        except (OSError, ValueError, TypeError):
            pass

    def show_license_dialog(self):
        if not getattr(self, "license_client", None):
            QMessageBox.warning(self, "Bản quyền", self.license_error or "Không khởi tạo được license client.")
            return False
        from license_ui import LicenseDialog
        dialog = LicenseDialog(self.license_client, self.license_status, self.license_error, self)
        dialog.activated.connect(self._license_activated)
        dialog.exec()
        return bool(self.license_status and self.license_status.valid)

    def ensure_license(self, feature=None):
        # Packaged smoke tests exercise every tool without interactive network/license UI.
        # This branch is only reachable with the explicit build-time smoke flag.
        if "--smoke-test" in sys.argv:
            return True
        if not getattr(self, "license_client", None):
            QMessageBox.warning(self, "Bản quyền", self.license_error or
                                "Không khởi tạo được hệ thống license.")
            return False
        if not self.license_client.enabled:
            return True
        if self.license_status and self.license_status.valid:
            features = self.license_status.claims.get("features") or {}
            if feature and features and not features.get(feature, False):
                label = "HPNet" if feature == "hpnet" else "chuẩn bị dữ liệu VBDLIS"
                QMessageBox.warning(self, "Gói license không phù hợp",
                                    f"Key hiện tại chỉ được phép dùng nhóm công cụ khác; không bao gồm {label}.")
                return False
            return True
        self.statusBar().showMessage("Cần license hợp lệ trước khi mở công cụ.", 5000)
        return self.show_license_dialog()

    def refresh_license_background(self):
        if (not getattr(self, "license_client", None) or not self.license_client.enabled or
                not self.license_client.stored_key() or
                (self.license_worker is not None and self.license_worker.isRunning())):
            return
        from tools.qt_worker import Worker
        self.license_worker = Worker(self.license_client.activate, self)
        self.license_worker.succeeded.connect(self._license_activated)
        self.license_worker.failed.connect(self._license_refresh_failed)
        self.license_worker.start()

    def _license_refresh_failed(self, message):
        self.license_status = None
        self.license_error = str(message)
        self._update_license_label()

    def set_latest_version(self, version, error=False):
        text = f"Mới nhất: {version or 'không xác định'}"
        if error:
            text += " (chưa kiểm tra được)"
        self.latest_version_status.setText(text)

    def _open_python(self, key, factory):
        if not self.ensure_license(TOOL_FEATURES.get(key, "prepare")):
            return False
        window = self.tool_windows.get(key)
        if window is not None:
            try:
                # A window closed just before the next click can still be present
                # in the map until Qt delivers destroyed(); discard that pointer.
                window.windowTitle()
            except RuntimeError:
                self.tool_windows.pop(key, None)
                self.open_tools = [item for item in self.open_tools if item is not window]
                window = None
        if window is None:
            window = factory()
            window.setAttribute(Qt.WA_DeleteOnClose, True)
            window.destroyed.connect(lambda _=None, tool_key=key: self._tool_closed(tool_key))
            self.tool_windows[key] = window
            self.open_tools.append(window)
        self.hide()
        window.showNormal()
        window.raise_()
        window.activateWindow()
        self.statusBar().showMessage(f"Đã mở {window.windowTitle()}. Các bước xử lý được thực hiện trong cửa sổ công cụ.")

    def _tool_closed(self, key):
        closed = self.tool_windows.pop(key, None)
        if closed is not None:
            self.open_tools = [window for window in self.open_tools if window is not closed]
        try:
            self.showNormal()
            self.raise_()
            self.activateWindow()
        except RuntimeError:
            pass  # Qt may destroy child windows after the launcher during shutdown.

    def launch_excel_builder(self):
        try:
            from tools.vbdlis_excel_builder.main import configure_logging
            from tools.vbdlis_excel_builder.ui.main_window import MainWindow
            if not self._excel_logging_ready:
                configure_logging()
                self._excel_logging_ready = True
            self._open_python("excel", MainWindow)
        except Exception as error:
            if "--smoke-test" in sys.argv:
                raise
            QMessageBox.critical(self, "Không thể mở Excel Builder", str(error))

    def launch_registration_builder(self):
        try:
            from tools.registration_builder.ui import RegistrationWindow
            self._open_python("registration", RegistrationWindow)
        except Exception as error:
            if "--smoke-test" in sys.argv:
                raise
            QMessageBox.critical(self, "Không thể mở công cụ Tạo DDK đất đai", str(error))

    def launch_vbdlis_validation(self):
        try:
            from tools.vbdlis_validation.ui import MainWindow
            self._open_python("validation", MainWindow)
        except Exception as error:
            if "--smoke-test" in sys.argv:
                raise
            QMessageBox.critical(self, "Không thể mở VBDLIS Upload Data Validation", str(error))

    def launch_auto_rename(self):
        try:
            from tools.hpnet_file_generator.ui.main_window import MainWindow
            self._open_python("rename", MainWindow)
        except Exception as error:
            if "--smoke-test" in sys.argv:
                raise
            QMessageBox.critical(self, "Không thể mở Auto Rename", str(error))

    def launch_pdf_cleaner(self):
        try:
            from tools.signed_pdf_cleaner.ui.main_window import MainWindow
            self._open_python("cleaner", MainWindow)
        except Exception as error:
            if "--smoke-test" in sys.argv:
                raise
            QMessageBox.critical(self, "Không thể mở PDF Cleaner", str(error))

    def launch_external(self, key):
        folder, executable = EXTERNAL_TOOLS[key]
        self.launch_external_tool(f"nodes_tools/{folder}", executable)

    def launch_notice_builder(self):
        try:
            from tools.notice_builder.ui import MainWindow
            self._open_python("notice", MainWindow)
        except Exception:
            if "--smoke-test" in sys.argv: raise
            QMessageBox.critical(self,"Không thể mở công cụ tạo thông báo",
                "Vui lòng giải nén đầy đủ gói phát hành, giữ thư mục _internal cạnh EXE và kiểm tra quyền đọc/ghi cấu hình người dùng.")

    def launch_duplicate_parcel(self):
        try:
            from tools.duplicate_parcel.ui import MainWindow
            self._open_python("duplicate_parcel", MainWindow)
        except Exception as error:
            if "--smoke-test" in sys.argv: raise
            QMessageBox.critical(self, "Không thể mở công cụ làm sạch thửa trùng", str(error))

    def launch_external_tool(self, tool_dir, tool_exe):
        tool_key = next((key for key, value in EXTERNAL_TOOLS.items() if value[1] == tool_exe), "")
        if not self.ensure_license(TOOL_FEATURES.get(tool_key, "hpnet")):
            return False
        try:
            exe_path = Path(resource_path(tool_dir)) / tool_exe
            if not exe_path.is_file():
                raise FileNotFoundError(f"Không tìm thấy công cụ:\n{exe_path}\nVui lòng giải nén đầy đủ gói phát hành.")
            process = subprocess.Popen([str(exe_path)], cwd=str(exe_path.parent))
            self.external_processes[tool_exe] = process
            timer = QTimer(self)
            timer.timeout.connect(lambda name=tool_exe: self._poll_external(name))
            timer.start(500)
            self.external_timers[tool_exe] = timer
            self.hide()
            self.statusBar().showMessage(f"Đã mở {tool_exe}. Vui lòng kiểm tra cấu hình trong cửa sổ riêng.")
        except Exception as error:
            QMessageBox.critical(self, "Không mở được công cụ", str(error))

    def _poll_external(self, tool_exe):
        process = self.external_processes.get(tool_exe)
        if process is None or process.poll() is None:
            return
        timer = self.external_timers.pop(tool_exe, None)
        if timer:
            timer.stop(); timer.deleteLater()
        self.external_processes.pop(tool_exe, None)
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def open_help(self):
        self.launcher_view.show_help()

    def check_for_updates(self, manual=False):
        self.manual_update_check = manual
        self.update_operation = "update"
        if self.update_worker is not None and self.update_worker.isRunning():
            return
        if not getattr(sys, "frozen", False):
            self.set_latest_version("chỉ có trong bản phát hành")
            self.statusBar().showMessage("Bản phát triển không thể kiểm tra cập nhật tự động.", 5000)
            return
        from auto_update import check_for_update
        from tools.qt_worker import Worker
        self.update_phase = "check"
        self._set_update_actions_enabled(False)
        self.update_worker = Worker(check_for_update, self)
        self.update_worker.succeeded.connect(self._offer_update)
        self.update_worker.failed.connect(self._update_failed)
        self.update_worker.start()

    def _offer_update(self, release):
        self._send_update_telemetry(
            "CHECK", target_version=(release or {}).get("version", self.current_version))
        if not release:
            self.set_latest_version(self.current_version)
            self._set_update_actions_enabled(True)
            self.statusBar().showMessage("Bạn đang sử dụng phiên bản mới nhất.", 5000)
            if getattr(self, "manual_update_check", False):
                QMessageBox.information(self, "Đã là phiên bản mới nhất",
                    f"Bạn đang sử dụng phiên bản mới nhất ({self.current_version}).")
            return
        history = release.get("release_history") or [release]
        note_sections = []
        for item in history:
            notes = str(item.get("release_notes", "")).strip() or "Chưa có ghi chú chi tiết."
            note_sections.append(f"{item.get('version', release['version'])}\n{notes}")
        notes = "\n\n".join(note_sections)
        mandatory = bool(release.get("mandatory"))
        self.mandatory_update_active = mandatory
        message = QMessageBox(self)
        message.setIcon(QMessageBox.Question)
        message.setWindowTitle("Bắt buộc cập nhật" if mandatory else "Có phiên bản mới")
        message.setText(
            f"Phiên bản {release['version']} là bản cập nhật bắt buộc."
            if mandatory else f"Phiên bản {release['version']} đã sẵn sàng."
        )
        message.setInformativeText(
            f"Nội dung cập nhật từ các phiên bản còn thiếu:\n{notes}\n\nBạn có muốn tải xuống và cài đặt ngay không?"
            if not mandatory else
            f"Phiên bản hiện tại không còn được hỗ trợ.\n\nNội dung cập nhật:\n{notes}"
        )
        message.setTextFormat(Qt.PlainText)
        message.setStandardButtons(QMessageBox.Yes if mandatory else QMessageBox.Yes | QMessageBox.No)
        message.setDefaultButton(QMessageBox.Yes)
        answer = message.exec()
        if answer != QMessageBox.Yes:
            if not mandatory:
                self._set_update_actions_enabled(True)
            else:
                QMessageBox.critical(self, "Không thể tiếp tục",
                    "Phiên bản này đã bị ngừng hỗ trợ. Bạn phải cập nhật trước khi sử dụng phần mềm.")
                QApplication.quit()
            return
        from auto_update import download_update
        from tools.qt_worker import Worker
        self.pending_update_version = release.get("version", "")
        self.update_phase = "download"
        self.statusBar().showMessage("Đang tải xuống và kiểm tra bản cập nhật…")
        self.update_progress = QProgressDialog("Đang kết nối để tải bản cập nhật…", "", 0, 0, self)
        self.update_progress.setWindowTitle("Đang cập nhật")
        self.update_progress.setAutoClose(False)
        self.update_progress.setCancelButton(None)
        self.update_progress.setMinimumDuration(0)
        self.update_progress.show()
        self.setEnabled(False)
        self.update_worker = Worker(lambda progress: download_update(release, progress), self, with_progress=True)
        self.update_worker.progress.connect(self._update_download_progress)
        self.update_worker.succeeded.connect(self._install_update)
        self.update_worker.failed.connect(self._update_failed)
        self.update_worker.start()

    def _update_download_progress(self, received, total):
        dialog = getattr(self, "update_progress", None)
        if dialog is None:
            return
        downloaded_mb = received / (1024 * 1024)
        subject = ("gói sửa chữa" if getattr(self, "update_operation", "update") == "repair"
                   else "bản cập nhật")
        if total > 0:
            total_mb = total / (1024 * 1024)
            percent = min(100, round(received * 100 / total))
            dialog.setRange(0, 1000)
            dialog.setValue(min(1000, round(received * 1000 / total)))
            if received >= total:
                dialog.setLabelText("Đã tải xong. Đang kiểm tra và giải nén…")
            else:
                dialog.setLabelText(
                    f"Đang tải {subject}: {percent}% ({downloaded_mb:.1f}/{total_mb:.1f} MB)"
                )
        else:
            dialog.setRange(0, 0)
            dialog.setLabelText(f"Đang tải {subject}: {downloaded_mb:.1f} MB")

    def _update_failed(self, message):
        repairing = getattr(self, "update_operation", "update") == "repair"
        if not repairing:
            self.set_latest_version(None, error=True)
        if getattr(self, "update_progress", None):
            self.update_progress.close()
            self.update_progress = None
        mandatory = bool(getattr(self, "mandatory_update_active", False))
        self.setEnabled(not mandatory)
        self._set_update_actions_enabled(True)
        details = str(message)
        if "Mã lỗi:" not in details:
            from update_diagnostics import classify_update_error
            details = str(classify_update_error(RuntimeError(details)))
        code_match = re.search(r"Mã lỗi:\s*([A-Z0-9_]+)", details)
        phase = getattr(self, "update_phase", "check")
        result = {"check": "FAILED_CHECK", "download": "FAILED_DOWNLOAD",
                  "install": "FAILED_INSTALL"}.get(phase, "FAILED_CHECK")
        self._send_update_telemetry(
            result, target_version=getattr(self, "pending_update_version", ""),
            error_code=code_match.group(1) if code_match else "UPDATE_UNKNOWN_ERROR")
        dialog = QMessageBox(self)
        dialog.setIcon(QMessageBox.Warning)
        dialog.setWindowTitle("Không thể sửa chữa" if repairing else "Không thể cập nhật")
        dialog.setText("Không thể hoàn tất sửa chữa cài đặt." if repairing
                       else "Không thể hoàn tất bản cập nhật.")
        dialog.setInformativeText(details)
        dialog.setTextFormat(Qt.PlainText)
        retry = dialog.addButton("Thử lại", QMessageBox.AcceptRole)
        copy = dialog.addButton("Sao chép thông tin lỗi", QMessageBox.ActionRole)
        bundle = dialog.addButton("Tạo gói chẩn đoán", QMessageBox.ActionRole)
        dialog.addButton(QMessageBox.Close)
        dialog.exec()
        clicked = dialog.clickedButton()
        if clicked is copy:
            QApplication.clipboard().setText(details)
            self.statusBar().showMessage("Đã sao chép thông tin lỗi.", 5000)
        elif clicked is bundle:
            try:
                from update_diagnostics import create_diagnostic_bundle
                path = create_diagnostic_bundle()
                QApplication.clipboard().setText(str(path))
                if sys.platform == "win32":
                    subprocess.Popen(["explorer.exe", "/select,", str(path)])
                self.statusBar().showMessage(f"Đã tạo gói chẩn đoán: {path}", 10000)
            except Exception as error:
                QMessageBox.warning(self, "Không tạo được gói chẩn đoán", str(error))
        elif clicked is retry:
            callback = self.repair_installation if repairing else lambda: self.check_for_updates(manual=True)
            QTimer.singleShot(0, callback)

    def _set_update_actions_enabled(self, enabled):
        self.update_now_button.setEnabled(enabled)
        self.repair_button.setEnabled(enabled)

    def repair_installation(self):
        if self.update_worker is not None and self.update_worker.isRunning():
            return
        if not getattr(sys, "frozen", False):
            QMessageBox.information(
                self, "Sửa chữa cài đặt",
                "Chế độ sửa chữa chỉ chạy trên bản ứng dụng đã đóng gói.")
            return
        answer = QMessageBox.question(
            self, "Sửa chữa cài đặt",
            "Launcher sẽ tải lại gói chính thức đã ký, kiểm tra SHA-256 và thay các file "
            "chương trình. Cấu hình và dữ liệu người dùng được giữ nguyên. Tiếp tục?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        from auto_update import prepare_repair
        from tools.qt_worker import Worker
        self.pending_update_version = ""
        self.update_operation = "repair"
        self.update_phase = "download"
        self.update_progress = QProgressDialog(
            "Đang tải gói sửa chữa chính thức…", "", 0, 0, self)
        self.update_progress.setWindowTitle("Sửa chữa cài đặt")
        self.update_progress.setAutoClose(False)
        self.update_progress.setCancelButton(None)
        self.update_progress.setMinimumDuration(0)
        self.update_progress.show()
        self._set_update_actions_enabled(False)
        self.setEnabled(False)
        self.update_worker = Worker(lambda progress: prepare_repair(progress), self,
                                    with_progress=True)
        self.update_worker.progress.connect(self._update_download_progress)
        self.update_worker.succeeded.connect(self._repair_ready)
        self.update_worker.failed.connect(self._update_failed)
        self.update_worker.start()

    def _repair_ready(self, prepared):
        self.pending_update_version = str(prepared["version"])
        self._install_update(prepared["app"])

    def _install_update(self, new_app):
        self.update_phase = "install"
        if getattr(self, "update_progress", None):
            self.update_progress.setLabelText("Đã tải xong. Đang chuẩn bị cài đặt…")
        try:
            from auto_update import launch_installer
            for tool in list(self.open_tools):
                tool.close()
            launch_installer(new_app, getattr(self, "pending_update_version", None))
        except Exception as error:
            if getattr(self, "update_progress", None):
                self.update_progress.close()
                self.update_progress = None
            self.setEnabled(True)
            self._set_update_actions_enabled(True)
            from update_diagnostics import classify_update_error
            self._update_failed(str(classify_update_error(error, phase="replace")))
            return
        self.set_latest_version(getattr(self, "pending_update_version", None))
        QApplication.quit()
        # Give Qt a short grace period, then guarantee the parent process exits
        # so the detached installer can replace the application directory.
        QTimer.singleShot(500, lambda: os._exit(0))


def main():
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("HPNET.VBDLIS.Tools.Suite")
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("HPNET & VBDLIS Tools")
    app.setWindowIcon(QIcon(resource_path("tools/vbdlis_excel_builder/resources/app_icon.ico")))
    window = ToolLauncher()
    if "--health-check" in sys.argv:
        import json
        info = build_info()
        report = {
            "status": "PASS" if info.get("version") and Path(resource_path("launcher_help/README.txt")).is_file() else "FAIL",
            "version": info.get("version", "development"),
            "commit": info.get("commit", ""),
        }
        if "--health-report" in sys.argv:
            target = Path(sys.argv[sys.argv.index("--health-report") + 1])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        window.close()
        return 0 if report["status"] == "PASS" else 1
    if "--smoke-test" in sys.argv:
        import json
        import traceback
        try:
            from suite_smoke import run
            report = run(window)
        except Exception:
            report = {"status": "FAIL", "error": traceback.format_exc()}
        finally:
            for tool in window.open_tools:
                tool.close()
        if "--smoke-report" in sys.argv:
            target = Path(sys.argv[sys.argv.index("--smoke-report") + 1])
            target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0 if report["status"] == "PASS" else 1
    else:
        window.show()
    QTimer.singleShot(1500, lambda: window.check_for_updates(manual=False))
    QTimer.singleShot(500, window.refresh_license_background)
    return app.exec()

if __name__ == "__main__":
    sys.exit(main())
