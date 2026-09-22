"""Small launcher dialog for activation and signed lease status."""
from __future__ import annotations

from datetime import datetime, timezone

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QVBoxLayout)

from tools.qt_worker import Worker
from launcher_ui.theme import apply_shared_theme


def _time(value):
    if not value:
        return None
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def remaining_text(expiration, *, now=None):
    expires = _time(expiration)
    if not expires:
        return "Vĩnh viễn"
    seconds = int((expires - (now or datetime.now(timezone.utc))).total_seconds())
    if seconds <= 0:
        return "Đã hết hạn"
    days, remainder = divmod(seconds, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes = remainder // 60
    if days >= 30:
        return f"{days} ngày"
    if days:
        return f"{days} ngày {hours} giờ"
    if hours:
        return f"{hours} giờ {minutes} phút"
    return f"{max(1, minutes)} phút"


class LicenseDialog(QDialog):
    activated = Signal(object)

    def __init__(self, client, current_status=None, error="", parent=None):
        super().__init__(parent)
        self.client = client
        self.current_status = current_status
        self.worker = None
        self.setWindowTitle("Bản quyền sử dụng")
        self.setMinimumWidth(560)
        self.setObjectName("licenseDialog")
        layout = QVBoxLayout(self)
        heading = QLabel("Bản quyền sử dụng")
        heading.setObjectName("dialogTitle")
        layout.addWidget(heading)
        intro = QLabel("Kích hoạt license để sử dụng các công cụ. Trạng thái offline vẫn được giữ trong thời gian cho phép.")
        intro.setObjectName("muted"); intro.setWordWrap(True); layout.addWidget(intro)
        self.form = QFormLayout()
        self.values = {name: QLabel("—") for name in (
            "holder", "status", "expiration", "remaining", "seats", "device", "validation")}
        for title, name in (("Người dùng", "holder"), ("Trạng thái", "status"),
                            ("Hết hạn", "expiration"), ("Còn lại", "remaining"),
                            ("Thiết bị", "seats"), ("Mã máy", "device"),
                            ("Xác minh gần nhất", "validation")):
            self.form.addRow(title, self.values[name])
        layout.addLayout(self.form)
        self.error = QLabel(error)
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color:#C53D45")
        layout.addWidget(self.error)
        row = QHBoxLayout()
        self.key = QLineEdit()
        self.key.setPlaceholderText("Nhập license key")
        self.key.setAccessibleName("License key")
        self.activate_button = QPushButton("Kích hoạt / Xác minh")
        self.activate_button.setProperty("role", "primary")
        self.activate_button.clicked.connect(self.activate)
        self.key.returnPressed.connect(self.activate)
        row.addWidget(self.key, 1)
        row.addWidget(self.activate_button)
        layout.addLayout(row)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Close)
        self.buttons.button(QDialogButtonBox.Close).setText("Đóng")
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        apply_shared_theme(self)
        self.show_status(current_status)

    def reject(self):
        if self.worker is not None and self.worker.isRunning():
            self.error.setText("Đang xác minh license. Vui lòng chờ yêu cầu hoàn tất.")
            return
        super().reject()

    def show_status(self, status):
        if not status or not status.valid:
            return
        claims = status.claims
        expiration = claims.get("license_expiration")
        self.values["holder"].setText(claims.get("customer_name") or "Cá nhân")
        self.values["status"].setText("Đang hoạt động" +
                                      (" (offline)" if status.source == "OFFLINE" else ""))
        self.values["expiration"].setText("Vĩnh viễn" if not expiration else
                                           _time(expiration).astimezone().strftime("%d/%m/%Y %H:%M"))
        self.values["remaining"].setText(remaining_text(expiration))
        used = claims.get("seat_used", "—")
        policy = claims.get("device_policy", "SEAT_LIMITED")
        if policy == "UNLIMITED":
            device_text = f"{used} máy · Không khóa HWID"
        elif policy == "DEVICE_LOCKED":
            device_text = f"{used} / 1 · Khóa HWID"
        else:
            device_text = f"{used} / {claims.get('seat_limit', '—')}"
        self.values["seats"].setText(device_text)
        self.values["device"].setText(str(claims.get("device_id", ""))[-8:] or "—")
        issued = _time(claims.get("issued_at"))
        self.values["validation"].setText(issued.astimezone().strftime("%d/%m/%Y %H:%M") if issued else "—")

    def activate(self):
        if self.worker is not None and self.worker.isRunning():
            return
        key = self.key.text().strip() or None
        self.error.clear()
        self.activate_button.setEnabled(False)
        self.activate_button.setText("Đang xác minh…")
        self.buttons.setEnabled(False)
        self.worker = Worker(lambda: self.client.activate(key), self)
        self.worker.succeeded.connect(self._activation_succeeded)
        self.worker.failed.connect(self._activation_failed)
        self.worker.start()

    def _activation_succeeded(self, status):
        self.current_status = status
        self.show_status(status)
        self.key.clear()
        self.activate_button.setEnabled(True)
        self.activate_button.setText("Xác minh lại")
        self.buttons.setEnabled(True)
        self.activated.emit(status)

    def _activation_failed(self, message):
        self.error.setText(str(message))
        self.activate_button.setEnabled(True)
        self.activate_button.setText("Thử lại")
        self.buttons.setEnabled(True)
