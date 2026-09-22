from __future__ import annotations

import hashlib
import json
from pathlib import Path
import ssl
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import winreg

from launcher_ui.components import polish_window

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFormLayout,
                               QGroupBox, QHBoxLayout, QLabel, QLineEdit,
                               QMainWindow, QMessageBox, QPushButton, QVBoxLayout,
                               QWidget)


PRODUCT_NAME = "HPNet Admin Account Tool"
DEFAULT_SERVER = "https://license.ciyetools.me"
FINGERPRINT_NAMESPACE = "hpnet-admin-account-tool-v1:"


def machine_fingerprint() -> str:
    access = winreg.KEY_READ | winreg.KEY_WOW64_64KEY
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                        r"SOFTWARE\Microsoft\Cryptography", 0, access) as key:
        machine_guid = str(winreg.QueryValueEx(key, "MachineGuid")[0]).strip()
    return hashlib.sha256((FINGERPRINT_NAMESPACE + machine_guid).encode("utf-8")).hexdigest()


def binding_path() -> Path:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return root / "admin_tool_binding.txt"


def authorized_machine() -> bool:
    try:
        expected = binding_path().read_text(encoding="ascii").strip()
        return len(expected) == 64 and expected == machine_fingerprint()
    except (OSError, ValueError):
        return False


class ApiError(RuntimeError):
    pass


class AdminApi:
    def __init__(self, base_url: str):
        self.base_url = base_url.strip().rstrip("/")
        if not self.base_url.startswith("https://"):
            raise ApiError("Địa chỉ máy chủ phải bắt đầu bằng https://")
        self.context = ssl.create_default_context()

    def request(self, path: str, payload: dict, token: str = "") -> dict:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = Request(f"{self.base_url}{path}",
                          data=json.dumps(payload).encode("utf-8"), headers=headers,
                          method="POST")
        try:
            with urlopen(request, timeout=25, context=self.context) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            try:
                detail = json.loads(error.read().decode("utf-8")).get("detail", {})
                message = detail.get("message") or detail.get("code") or str(detail)
            except (ValueError, AttributeError):
                message = f"Máy chủ trả về lỗi HTTP {error.code}."
            raise ApiError(message) from error
        except (URLError, TimeoutError, OSError) as error:
            raise ApiError(f"Không thể kết nối máy chủ: {error}") from error

    def login(self, username: str, password: str) -> tuple[str, str]:
        result = self.request("/api/v1/admin/login", {
            "username": username, "password": password,
        })
        return result["access_token"], result["role"]

    def create_user(self, token: str, username: str, password: str, role: str) -> None:
        self.request("/api/v1/admin/users", {
            "username": username, "password": password, "role": role,
        }, token)

    def reset_password(self, token: str, username: str, password: str) -> None:
        self.request(f"/api/v1/admin/users/{username}/password",
                     {"password": password}, token)


class AccountWorker(QThread):
    completed = Signal(bool, str)

    def __init__(self, values: dict):
        super().__init__()
        self.values = values

    def run(self) -> None:
        try:
            api = AdminApi(self.values["server"])
            token, role = api.login(self.values["owner_username"],
                                    self.values["owner_password"])
            if role != "SUPER_ADMIN":
                raise ApiError("Tài khoản xác thực phải có quyền SUPER_ADMIN.")
            if self.values["action"] == "create":
                api.create_user(token, self.values["target_username"],
                                self.values["new_password"], self.values["role"])
                message = f"Đã tạo tài khoản {self.values['target_username']}."
            else:
                api.reset_password(token, self.values["target_username"],
                                   self.values["new_password"])
                message = (f"Đã đổi mật khẩu tài khoản {self.values['target_username']}. "
                           "Các phiên đăng nhập cũ đã bị thu hồi.")
            self.completed.emit(True, message)
        except Exception as error:
            self.completed.emit(False, str(error))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.worker: AccountWorker | None = None
        self.setWindowTitle(PRODUCT_NAME)
        self.setMinimumWidth(610)
        self.setStyleSheet("""
            QWidget { font: 10pt 'Segoe UI'; color: #172033; }
            QMainWindow { background: #f4f7fb; }
            QGroupBox { background: white; border: 1px solid #dfe5ee; border-radius: 10px;
                        margin-top: 12px; padding: 18px 12px 12px; font-weight: 700; }
            QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 5px; }
            QLineEdit, QComboBox { min-height: 36px; border: 1px solid #cbd4e1;
                                  border-radius: 7px; padding: 0 9px; background: white; }
            QPushButton { min-height: 40px; border: 0; border-radius: 8px; padding: 0 18px;
                          background: #155eef; color: white; font-weight: 700; }
            QPushButton:disabled { background: #9db7e9; }
            QLabel#heading { font-size: 20px; font-weight: 800; }
            QLabel#note { color: #66738a; }
            QLabel#status { padding: 10px; border-radius: 7px; background: #eef3fa; }
        """)
        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 22, 24, 24)
        layout.setSpacing(14)
        heading = QLabel("Quản lý tài khoản License Admin")
        heading.setObjectName("heading")
        layout.addWidget(heading)
        note = QLabel("Công cụ riêng của chủ hệ thống. Mật khẩu chỉ được gửi qua HTTPS và không được lưu trên máy.")
        note.setObjectName("note")
        note.setWordWrap(True)
        layout.addWidget(note)

        connection = QGroupBox("Xác thực SUPER_ADMIN")
        connection_form = QFormLayout(connection)
        self.server = QLineEdit(DEFAULT_SERVER)
        self.owner_username = QLineEdit()
        self.owner_password = QLineEdit()
        self.owner_password.setEchoMode(QLineEdit.EchoMode.Password)
        connection_form.addRow("Máy chủ", self.server)
        connection_form.addRow("Tài khoản", self.owner_username)
        connection_form.addRow("Mật khẩu", self.owner_password)
        layout.addWidget(connection)

        operation = QGroupBox("Thao tác")
        operation_form = QFormLayout(operation)
        self.action = QComboBox()
        self.action.addItem("Tạo tài khoản mới", "create")
        self.action.addItem("Đổi mật khẩu tài khoản", "reset")
        self.target_username = QLineEdit()
        self.target_username.setPlaceholderText("Ví dụ: license-admin")
        self.role = QComboBox()
        for label, value in (("Quản trị toàn bộ", "SUPER_ADMIN"),
                             ("Quản trị license", "ADMIN"),
                             ("Hỗ trợ thiết bị", "SUPPORT"),
                             ("Chỉ xem", "READ_ONLY")):
            self.role.addItem(label, value)
        self.new_password = QLineEdit()
        self.new_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.confirm_password = QLineEdit()
        self.confirm_password.setEchoMode(QLineEdit.EchoMode.Password)
        operation_form.addRow("Loại thao tác", self.action)
        operation_form.addRow("Tên tài khoản", self.target_username)
        operation_form.addRow("Quyền", self.role)
        operation_form.addRow("Mật khẩu mới", self.new_password)
        operation_form.addRow("Nhập lại mật khẩu", self.confirm_password)
        layout.addWidget(operation)

        controls = QHBoxLayout()
        self.show_passwords = QCheckBox("Hiện mật khẩu")
        self.submit = QPushButton("Tạo tài khoản")
        controls.addWidget(self.show_passwords)
        controls.addStretch()
        controls.addWidget(self.submit)
        layout.addLayout(controls)
        self.status = QLabel("Sẵn sàng.")
        self.status.setObjectName("status")
        layout.addWidget(self.status)
        self.setCentralWidget(root)
        polish_window(self)

        self.action.currentIndexChanged.connect(self.sync_action)
        self.show_passwords.toggled.connect(self.toggle_passwords)
        self.submit.clicked.connect(self.execute)

    def sync_action(self) -> None:
        creating = self.action.currentData() == "create"
        self.role.setEnabled(creating)
        self.submit.setText("Tạo tài khoản" if creating else "Đổi mật khẩu")

    def toggle_passwords(self, visible: bool) -> None:
        mode = QLineEdit.EchoMode.Normal if visible else QLineEdit.EchoMode.Password
        for field in (self.owner_password, self.new_password, self.confirm_password):
            field.setEchoMode(mode)

    def execute(self) -> None:
        target = self.target_username.text().strip()
        password = self.new_password.text()
        if not self.owner_username.text().strip() or not self.owner_password.text():
            QMessageBox.warning(self, PRODUCT_NAME, "Cần nhập tài khoản và mật khẩu SUPER_ADMIN.")
            return
        if len(target) < 3 or not all(char.isalnum() or char in "._-" for char in target):
            QMessageBox.warning(self, PRODUCT_NAME,
                                "Tên tài khoản phải có ít nhất 3 ký tự và chỉ dùng chữ, số, . _ -")
            return
        if len(password) < 12:
            QMessageBox.warning(self, PRODUCT_NAME, "Mật khẩu mới phải có ít nhất 12 ký tự.")
            return
        if password != self.confirm_password.text():
            QMessageBox.warning(self, PRODUCT_NAME, "Hai lần nhập mật khẩu không khớp.")
            return
        values = {
            "server": self.server.text(), "owner_username": self.owner_username.text().strip(),
            "owner_password": self.owner_password.text(), "action": self.action.currentData(),
            "target_username": target, "new_password": password,
            "role": self.role.currentData(),
        }
        self.submit.setEnabled(False)
        self.status.setText("Đang xác thực và thực hiện...")
        self.worker = AccountWorker(values)
        self.worker.completed.connect(self.finished)
        self.worker.start()

    def finished(self, success: bool, message: str) -> None:
        self.submit.setEnabled(True)
        self.owner_password.clear()
        self.new_password.clear()
        self.confirm_password.clear()
        self.status.setText(message)
        box = QMessageBox.information if success else QMessageBox.critical
        box(self, PRODUCT_NAME, message)


def main() -> int:
    if "--smoke-test" in sys.argv:
        return 0 if authorized_machine() else 3
    app = QApplication(sys.argv)
    app.setApplicationName(PRODUCT_NAME)
    if not authorized_machine():
        QMessageBox.critical(None, PRODUCT_NAME,
                             "Công cụ này chỉ được phép chạy trên máy đã tạo bản build.")
        return 3
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
