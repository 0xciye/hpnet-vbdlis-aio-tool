"""Privacy-conscious diagnostics and stable error codes for desktop updates."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
import json
import os
import platform
from pathlib import Path
import re
import shutil
import ssl
import threading
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile


PRODUCT_DIR = "HPNet VBDLIS AIO Tool"
SENSITIVE_KEY = re.compile(r"password|secret|token|authorization|cookie|license.?key", re.IGNORECASE)
MAX_FIELD_CHARS = 4_000


class UpdateErrorCode(StrEnum):
    MANIFEST_UNAVAILABLE = "UPDATE_MANIFEST_UNAVAILABLE"
    NETWORK_ERROR = "UPDATE_NETWORK_ERROR"
    TIMEOUT = "UPDATE_TIMEOUT"
    TLS_ERROR = "UPDATE_TLS_ERROR"
    PROXY_ERROR = "UPDATE_PROXY_ERROR"
    PERMISSION_DENIED = "UPDATE_PERMISSION_DENIED"
    FILE_LOCKED = "UPDATE_FILE_LOCKED"
    DISK_FULL = "UPDATE_DISK_FULL"
    DOWNLOAD_CORRUPTED = "UPDATE_DOWNLOAD_CORRUPTED"
    CHECKSUM_MISMATCH = "UPDATE_CHECKSUM_MISMATCH"
    EXTRACTION_FAILED = "UPDATE_EXTRACTION_FAILED"
    REPLACEMENT_FAILED = "UPDATE_REPLACEMENT_FAILED"
    RESTART_FAILED = "UPDATE_RESTART_FAILED"
    ROLLBACK_TRIGGERED = "UPDATE_ROLLBACK_TRIGGERED"
    UNSUPPORTED_OS = "UPDATE_UNSUPPORTED_OS"
    REQUIRED_RUNTIME_MISSING = "UPDATE_REQUIRED_RUNTIME_MISSING"
    ARCHITECTURE_MISMATCH = "UPDATE_ARCHITECTURE_MISMATCH"
    UNKNOWN_ERROR = "UPDATE_UNKNOWN_ERROR"


VI_MESSAGES = {
    UpdateErrorCode.MANIFEST_UNAVAILABLE: "Không thể lấy thông tin bản cập nhật.",
    UpdateErrorCode.NETWORK_ERROR: "Không thể kết nối để tải bản cập nhật.",
    UpdateErrorCode.TIMEOUT: "Kết nối cập nhật quá thời gian chờ.",
    UpdateErrorCode.TLS_ERROR: "Không thể thiết lập kết nối HTTPS an toàn.",
    UpdateErrorCode.PROXY_ERROR: "Mạng proxy không cho phép kết nối cập nhật.",
    UpdateErrorCode.PERMISSION_DENIED: "Không có quyền ghi vào thư mục cài đặt.",
    UpdateErrorCode.FILE_LOCKED: "Một file ứng dụng đang được tiến trình khác sử dụng.",
    UpdateErrorCode.DISK_FULL: "Không đủ dung lượng trống để cập nhật.",
    UpdateErrorCode.DOWNLOAD_CORRUPTED: "Gói cập nhật tải xuống không hoàn chỉnh hoặc bị hỏng.",
    UpdateErrorCode.CHECKSUM_MISMATCH: "Mã kiểm tra SHA-256 của gói cập nhật không khớp.",
    UpdateErrorCode.EXTRACTION_FAILED: "Không thể giải nén gói cập nhật.",
    UpdateErrorCode.REPLACEMENT_FAILED: "Không thể thay thế các file ứng dụng.",
    UpdateErrorCode.RESTART_FAILED: "Không thể khởi động phiên bản mới.",
    UpdateErrorCode.ROLLBACK_TRIGGERED: "Bản cập nhật lỗi; hệ thống đã khôi phục bản trước.",
    UpdateErrorCode.UNSUPPORTED_OS: "Phiên bản Windows này không được hỗ trợ.",
    UpdateErrorCode.REQUIRED_RUNTIME_MISSING: "Máy tính thiếu thành phần hệ thống bắt buộc.",
    UpdateErrorCode.ARCHITECTURE_MISMATCH: "Gói cập nhật không phù hợp kiến trúc máy tính.",
    UpdateErrorCode.UNKNOWN_ERROR: "Đã xảy ra lỗi cập nhật chưa xác định.",
}


@dataclass(slots=True)
class UpdaterError(RuntimeError):
    code: UpdateErrorCode
    detail: str = ""

    def __str__(self) -> str:
        message = VI_MESSAGES[self.code]
        suffix = f"\nChi tiết: {self.detail}" if self.detail else ""
        return f"{message}\nMã lỗi: {self.code.value}{suffix}"


def safe_url(value: object) -> str:
    """Keep a useful destination while removing credentials, query and fragment."""
    try:
        parsed = urlsplit(str(value))
    except ValueError:
        return "<invalid-url>"
    host = parsed.hostname or ""
    if parsed.port:
        host = f"{host}:{parsed.port}"
    return urlunsplit((parsed.scheme, host, parsed.path, "", ""))


def _sanitize(value: object, key: str = "") -> object:
    if SENSITIVE_KEY.search(key):
        return "<redacted>"
    if isinstance(value, dict):
        return {str(k): _sanitize(v, str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize(item) for item in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, str):
        if value.lower().startswith(("http://", "https://")):
            value = safe_url(value)
        return value[:MAX_FIELD_CHARS]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)[:MAX_FIELD_CHARS]


def updater_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / PRODUCT_DIR / "Updater"
    return Path.home() / "AppData" / "Local" / PRODUCT_DIR / "Updater"


def _is_admin() -> bool:
    if os.name != "nt":
        return os.geteuid() == 0 if hasattr(os, "geteuid") else False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


class UpdaterDiagnostics:
    _lock = threading.Lock()

    def __init__(self, run_id: str | None = None, base_dir: Path | None = None):
        self.run_id = run_id or uuid4().hex
        self.base_dir = Path(base_dir) if base_dir else updater_data_dir()
        self.log_dir = self.base_dir / "logs"
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.log_path = self.log_dir / f"updater-{datetime.now():%Y-%m-%d}.log"

    def event(self, event: str, **fields: object) -> None:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "run_id": self.run_id,
            "event": event,
            **fields,
        }
        line = json.dumps(_sanitize(payload), ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            with self.log_path.open("a", encoding="utf-8", newline="\n") as stream:
                stream.write(line + "\n")

    def environment(self, *, launcher_version: str, application_version: str,
                    launcher_dir: Path | None = None, application_dir: Path | None = None) -> None:
        target = application_dir or launcher_dir or self.base_dir
        try:
            disk = shutil.disk_usage(target if Path(target).exists() else self.base_dir.parent)
            disk_info = {"free": disk.free, "total": disk.total}
        except OSError as error:
            disk_info = {"error": type(error).__name__}
        self.event(
            "environment",
            launcher_version=launcher_version,
            application_version=application_version,
            os=platform.platform(),
            os_version=platform.version(),
            architecture=platform.machine(),
            python_architecture=platform.architecture()[0],
            launcher_dir=launcher_dir,
            application_dir=application_dir,
            is_admin=_is_admin(),
            disk=disk_info,
        )

    def failure(self, error: BaseException, *, phase: str) -> UpdaterError:
        converted = classify_update_error(error, phase=phase)
        self.event("failure", phase=phase, code=converted.code.value,
                   exception=type(error).__name__, detail=converted.detail)
        return converted


def classify_update_error(error: BaseException, *, phase: str = "") -> UpdaterError:
    if isinstance(error, UpdaterError):
        return error
    detail = str(error).strip()[:1_000]
    lowered = detail.casefold()
    if isinstance(error, ssl.SSLError):
        code = UpdateErrorCode.TLS_ERROR
    elif isinstance(error, HTTPError) and error.code == 407:
        code = UpdateErrorCode.PROXY_ERROR
    elif isinstance(error, (TimeoutError,)) or "timed out" in lowered or "quá 20 phút" in lowered:
        code = UpdateErrorCode.TIMEOUT
    elif getattr(error, "winerror", None) in {32, 33} or "being used by another process" in lowered:
        code = UpdateErrorCode.FILE_LOCKED
    elif isinstance(error, PermissionError) or getattr(error, "winerror", None) == 5:
        code = UpdateErrorCode.PERMISSION_DENIED
    elif getattr(error, "winerror", None) == 112 or "no space left" in lowered or "disk full" in lowered:
        code = UpdateErrorCode.DISK_FULL
    elif "sha-256" in lowered or "checksum" in lowered:
        code = UpdateErrorCode.CHECKSUM_MISMATCH
    elif isinstance(error, BadZipFile) or "zip" in lowered and phase in {"extract", "download"}:
        code = UpdateErrorCode.EXTRACTION_FAILED
    elif isinstance(error, HTTPError) and phase == "manifest":
        code = UpdateErrorCode.MANIFEST_UNAVAILABLE
    elif isinstance(error, URLError) and isinstance(getattr(error, "reason", None), ssl.SSLError):
        code = UpdateErrorCode.TLS_ERROR
    elif isinstance(error, (URLError, ConnectionError, IncompleteReadError, OSError)) and phase in {"manifest", "download"}:
        code = UpdateErrorCode.NETWORK_ERROR
    elif phase == "manifest":
        code = UpdateErrorCode.MANIFEST_UNAVAILABLE
    elif phase == "extract":
        code = UpdateErrorCode.EXTRACTION_FAILED
    elif phase == "replace":
        code = UpdateErrorCode.REPLACEMENT_FAILED
    elif phase == "restart":
        code = UpdateErrorCode.RESTART_FAILED
    else:
        code = UpdateErrorCode.UNKNOWN_ERROR
    return UpdaterError(code, detail)


# Avoid importing http.client solely in callers that only need classification.
try:
    from http.client import IncompleteRead as IncompleteReadError
except ImportError:  # pragma: no cover
    IncompleteReadError = ConnectionError


def create_diagnostic_bundle(destination: Path | None = None, *, base_dir: Path | None = None) -> Path:
    root = Path(base_dir) if base_dir else updater_data_dir()
    root.mkdir(parents=True, exist_ok=True)
    destination = Path(destination) if destination else root / f"UpdateDiagnostics-{datetime.now():%Y%m%d-%H%M%S}.zip"
    destination.parent.mkdir(parents=True, exist_ok=True)
    summary = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "os": platform.platform(),
        "architecture": platform.machine(),
    }
    with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
        archive.writestr("system.json", json.dumps(summary, ensure_ascii=False, indent=2))
        for folder in (root / "logs", root / "state"):
            if not folder.is_dir():
                continue
            for path in sorted(folder.glob("*")):
                if path.is_file() and path.stat().st_size <= 10_000_000:
                    target = f"{folder.name}/{path.name}"
                    if folder.name == "state" and path.suffix.casefold() == ".json":
                        try:
                            payload = json.loads(path.read_text(encoding="utf-8-sig"))
                            archive.writestr(target, json.dumps(_sanitize(payload), ensure_ascii=False, indent=2))
                            continue
                        except (OSError, ValueError):
                            pass
                    archive.write(path, target)
    return destination
