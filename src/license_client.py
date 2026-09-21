"""Server-authoritative desktop licensing with a signed offline lease cache."""
from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import os
import platform
from pathlib import Path
import re
import secrets
import socket
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


class LicenseErrorCode:
    NOT_CONFIGURED = "LICENSE_NOT_CONFIGURED"
    REQUIRED = "LICENSE_REQUIRED"
    NETWORK_ERROR = "LICENSE_NETWORK_ERROR"
    SERVER_ERROR = "LICENSE_SERVER_ERROR"
    RESPONSE_INVALID = "LICENSE_RESPONSE_INVALID"
    LEASE_INVALID = "LICENSE_LEASE_INVALID"
    LEASE_EXPIRED = "LICENSE_LEASE_EXPIRED"
    DEVICE_MISMATCH = "LICENSE_DEVICE_MISMATCH"
    CLOCK_ROLLBACK = "LICENSE_CLOCK_ROLLBACK"
    VERSION_UNSUPPORTED = "LICENSE_VERSION_UNSUPPORTED"


MESSAGES = {
    LicenseErrorCode.NOT_CONFIGURED: "Hệ thống license chưa được cấu hình cho bản phát hành này.",
    LicenseErrorCode.REQUIRED: "Chưa có license trên máy này. Hãy nhập license key để kích hoạt.",
    LicenseErrorCode.NETWORK_ERROR: "Không thể kết nối máy chủ license và không có lease offline còn hạn.",
    LicenseErrorCode.SERVER_ERROR: "Máy chủ license tạm thời không thể xử lý yêu cầu.",
    LicenseErrorCode.RESPONSE_INVALID: "Máy chủ license trả về dữ liệu không hợp lệ.",
    LicenseErrorCode.LEASE_INVALID: "Lease license không hợp lệ hoặc chữ ký đã bị thay đổi.",
    LicenseErrorCode.LEASE_EXPIRED: "Thời gian dùng offline đã hết; cần kết nối máy chủ để xác minh.",
    LicenseErrorCode.DEVICE_MISMATCH: "Lease license không thuộc thiết bị này.",
    LicenseErrorCode.CLOCK_ROLLBACK: "Đồng hồ hệ thống có dấu hiệu bị lùi; cần kết nối máy chủ để xác minh.",
    LicenseErrorCode.VERSION_UNSUPPORTED: "Phiên bản ứng dụng hiện tại không còn được license server hỗ trợ.",
}


@dataclass(slots=True)
class LicenseClientError(RuntimeError):
    code: str
    message: str
    network: bool = False

    def __str__(self) -> str:
        return f"{self.message}\nMã lỗi: {self.code}"


@dataclass(slots=True)
class LicenseStatus:
    valid: bool
    source: str
    claims: dict
    key_hint: str = ""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _semantic_version(value: str) -> tuple[int, int, int] | None:
    import re
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:[-+][0-9A-Za-z.-]+)?", str(value).strip())
    return tuple(map(int, match.groups())) if match else None


class _DataBlob(ctypes.Structure):
    _fields_ = (("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte)))


def _blob(value: bytes):
    buffer = ctypes.create_string_buffer(value)
    return _DataBlob(len(value), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte))), buffer


def protect_for_current_user(value: bytes) -> bytes:
    """Protect bytes with Windows DPAPI; the packaged launcher is Windows-only."""
    if os.name != "nt":
        raise RuntimeError("Windows DPAPI không khả dụng trên hệ điều hành này.")
    incoming, keepalive = _blob(value)
    outgoing = _DataBlob()
    if not ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(incoming), "HPNet license cache", None, None, None, 0,
            ctypes.byref(outgoing)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(outgoing.pbData, outgoing.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(outgoing.pbData)


def unprotect_for_current_user(value: bytes) -> bytes:
    if os.name != "nt":
        raise RuntimeError("Windows DPAPI không khả dụng trên hệ điều hành này.")
    incoming, keepalive = _blob(value)
    outgoing = _DataBlob()
    if not ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(incoming), None, None, None, None, 0, ctypes.byref(outgoing)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(outgoing.pbData, outgoing.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(outgoing.pbData)


def default_data_dir() -> Path:
    root = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if not root:
        raise RuntimeError("Không tìm thấy thư mục dữ liệu người dùng Windows.")
    return Path(root) / "HPNet VBDLIS AIO Tool" / "license"


def load_license_config() -> dict:
    override_url = os.environ.get("HPNET_LICENSE_SERVER_URL", "").strip()
    override_key = os.environ.get("HPNET_LICENSE_PUBLIC_KEY_B64", "").strip()
    path = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "license_config.json"
    try:
        config = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        config = {}
    # Keep the Qt test suite deterministic without changing the customer build
    # configuration that is bundled into releases.
    if os.environ.get("HPNET_TEST_MODE") == "1":
        config["enabled"] = False
    if override_url:
        config["server_url"] = override_url
        config["enabled"] = True
    if override_key:
        config["public_key"] = override_key
        config["enabled"] = True
    return config


class LicenseClient:
    def __init__(self, *, config: dict | None = None, data_dir: Path | None = None,
                 app_version: str = "development", launcher_version: str = "development",
                 transport=None, protect=protect_for_current_user,
                 unprotect=unprotect_for_current_user, now=_utcnow):
        self.config = config if config is not None else load_license_config()
        self.data_dir = Path(data_dir) if data_dir else default_data_dir()
        self.app_version = app_version
        self.launcher_version = launcher_version
        self.transport = transport or self._http_post
        self.protect = protect
        self.unprotect = unprotect
        self.now = now
        self.cache_path = self.data_dir / "lease.dat"
        self.device_path = self.data_dir / "device.id"
        self._validate_config()

    @property
    def enabled(self) -> bool:
        return bool(self.config.get("enabled"))

    def _validate_config(self) -> None:
        if not self.enabled:
            return
        url = urlsplit(str(self.config.get("server_url", "")))
        local = url.hostname in {"localhost", "127.0.0.1", "::1"}
        if not url.hostname or (url.scheme != "https" and not (local and url.scheme == "http")):
            raise LicenseClientError(LicenseErrorCode.NOT_CONFIGURED,
                                     "Địa chỉ máy chủ license phải dùng HTTPS.")
        try:
            raw = base64.b64decode(self.config.get("public_key", ""), validate=True)
            Ed25519PublicKey.from_public_bytes(raw)
        except (ValueError, TypeError) as error:
            raise LicenseClientError(LicenseErrorCode.NOT_CONFIGURED,
                                     "Public key xác minh license không hợp lệ.") from error
        if not str(self.config.get("product_code", "")).strip():
            raise LicenseClientError(LicenseErrorCode.NOT_CONFIGURED,
                                     "Cấu hình license thiếu mã sản phẩm.")

    def device_id(self) -> str:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        try:
            value = self.device_path.read_text(encoding="ascii").strip()
            if len(value) == 64 and all(character in "0123456789abcdef" for character in value):
                return value
        except OSError:
            pass
        value = secrets.token_hex(32)
        temporary = self.device_path.with_suffix(".copying")
        temporary.write_text(value, encoding="ascii")
        os.replace(temporary, self.device_path)
        return value

    def _read_cache(self) -> dict:
        try:
            encrypted = base64.b64decode(self.cache_path.read_bytes(), validate=True)
            return json.loads(self.unprotect(encrypted))
        except (OSError, ValueError, TypeError, json.JSONDecodeError, UnicodeDecodeError):
            return {}

    def _write_cache(self, record: dict) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(record, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
        payload = base64.b64encode(self.protect(raw))
        temporary = self.cache_path.with_suffix(".copying")
        temporary.write_bytes(payload)
        os.replace(temporary, self.cache_path)

    def _verify_lease(self, token: str, *, record: dict | None = None,
                      trust_server_time: bool = False) -> dict:
        try:
            payload_text, signature_text = token.split(".", 1)
            payload = base64.urlsafe_b64decode(payload_text + "=" * (-len(payload_text) % 4))
            signature = base64.urlsafe_b64decode(signature_text + "=" * (-len(signature_text) % 4))
            public = Ed25519PublicKey.from_public_bytes(
                base64.b64decode(self.config["public_key"], validate=True))
            public.verify(signature, payload)
            claims = json.loads(payload)
        except (ValueError, KeyError, TypeError, json.JSONDecodeError, InvalidSignature) as error:
            raise LicenseClientError(LicenseErrorCode.LEASE_INVALID,
                                     MESSAGES[LicenseErrorCode.LEASE_INVALID]) from error
        if claims.get("schema") != 1 or claims.get("device_id") != self.device_id():
            raise LicenseClientError(LicenseErrorCode.DEVICE_MISMATCH,
                                     MESSAGES[LicenseErrorCode.DEVICE_MISMATCH])
        try:
            now = _parse_time(claims["server_time"]) if trust_server_time else self.now()
        except (ValueError, KeyError, TypeError) as error:
            raise LicenseClientError(LicenseErrorCode.LEASE_INVALID,
                                     MESSAGES[LicenseErrorCode.LEASE_INVALID]) from error
        if record and record.get("last_trusted_time"):
            trusted = _parse_time(record["last_trusted_time"])
            if now + timedelta(minutes=5) < trusted:
                raise LicenseClientError(LicenseErrorCode.CLOCK_ROLLBACK,
                                         MESSAGES[LicenseErrorCode.CLOCK_ROLLBACK])
            now = max(now, trusted)
        try:
            expires = _parse_time(claims["expires_at"])
        except (ValueError, KeyError, TypeError) as error:
            raise LicenseClientError(LicenseErrorCode.LEASE_INVALID,
                                     MESSAGES[LicenseErrorCode.LEASE_INVALID]) from error
        if expires <= now:
            raise LicenseClientError(LicenseErrorCode.LEASE_EXPIRED,
                                     MESSAGES[LicenseErrorCode.LEASE_EXPIRED])
        minimum_launcher = _semantic_version(claims.get("minimum_launcher_version", "0.0.0"))
        current_launcher = _semantic_version(self.launcher_version)
        minimum_app = _semantic_version(claims.get("minimum_app_version", "0.0.0"))
        current_app = _semantic_version(self.app_version)
        if ((minimum_launcher and current_launcher and current_launcher < minimum_launcher) or
                (minimum_app and current_app and current_app < minimum_app)):
            raise LicenseClientError(LicenseErrorCode.VERSION_UNSUPPORTED,
                                     MESSAGES[LicenseErrorCode.VERSION_UNSUPPORTED])
        return claims

    def cached_status(self) -> LicenseStatus:
        if not self.enabled:
            return LicenseStatus(True, "DISABLED", {})
        record = self._read_cache()
        token = record.get("lease", "")
        if not token:
            raise LicenseClientError(LicenseErrorCode.REQUIRED, MESSAGES[LicenseErrorCode.REQUIRED])
        claims = self._verify_lease(token, record=record)
        return LicenseStatus(True, "OFFLINE", claims, record.get("key_hint", ""))

    def stored_key(self) -> str:
        return str(self._read_cache().get("license_key", ""))

    def report_update_status(self, result: str, *, old_version: str = "",
                             target_version: str = "", error_code: str = "") -> bool:
        """Send best-effort updater telemetry using the cached signed lease."""
        if not self.enabled:
            return False
        result = str(result).strip().upper()
        error_code = str(error_code).strip().upper()
        if not re.fullmatch(r"[A-Z0-9_]{2,40}", result) or not re.fullmatch(
                r"[A-Z0-9_]{0,80}", error_code):
            raise ValueError("Trạng thái cập nhật không hợp lệ.")
        record = self._read_cache()
        token = str(record.get("lease", ""))
        if not token:
            return False
        self._verify_lease(token, record=record)
        self.transport(
            urljoin(self.config["server_url"].rstrip("/") + "/", "api/v1/updates/status"),
            {"lease": token, "old_version": str(old_version)[:40],
             "target_version": str(target_version)[:40], "result": result,
             "error_code": error_code},
            float(self.config.get("timeout_seconds", 12)),
        )
        return True

    def activate(self, license_key: str | None = None) -> LicenseStatus:
        if not self.enabled:
            return LicenseStatus(True, "DISABLED", {})
        record = self._read_cache()
        key = (license_key or record.get("license_key", "")).strip()
        if not key:
            raise LicenseClientError(LicenseErrorCode.REQUIRED, MESSAGES[LicenseErrorCode.REQUIRED])
        payload = {
            "license_key": key,
            "product_code": self.config["product_code"],
            "device_id": self.device_id(),
            "device_name": platform.node(),
            "os_version": platform.platform(),
            "architecture": platform.machine(),
            "app_version": self.app_version,
            "launcher_version": self.launcher_version,
        }
        try:
            response = self.transport(urljoin(self.config["server_url"].rstrip("/") + "/",
                                              "api/v1/license/activate"), payload,
                                      float(self.config.get("timeout_seconds", 12)))
        except LicenseClientError as error:
            if not error.network:
                record.pop("lease", None)
                if record:
                    self._write_cache(record)
                raise
            try:
                return self.cached_status()
            except LicenseClientError:
                raise error
        token = response.get("lease", "") if isinstance(response, dict) else ""
        claims = self._verify_lease(token, trust_server_time=True)
        server_time = claims.get("server_time")
        try:
            trusted = _parse_time(server_time).isoformat()
        except (ValueError, TypeError):
            raise LicenseClientError(LicenseErrorCode.RESPONSE_INVALID,
                                     MESSAGES[LicenseErrorCode.RESPONSE_INVALID])
        saved = {"license_key": key, "lease": token, "claims": claims,
                 "key_hint": str(response.get("license_key_hint", "")),
                 "last_trusted_time": trusted}
        self._write_cache(saved)
        return LicenseStatus(True, "ONLINE", claims, saved["key_hint"])

    @staticmethod
    def _http_post(url: str, payload: dict, timeout: float) -> dict:
        request = Request(url, data=json.dumps(payload).encode("utf-8"), method="POST",
                          headers={"Content-Type": "application/json",
                                   "Accept": "application/json",
                                   "User-Agent": "HPNet-License-Client/1"})
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.loads(response.read(2_000_000))
        except HTTPError as error:
            try:
                detail = json.loads(error.read(1_000_000)).get("detail", {})
            except (ValueError, OSError):
                detail = {}
            code = str(detail.get("code") or LicenseErrorCode.SERVER_ERROR)
            message = str(detail.get("message") or MESSAGES[LicenseErrorCode.SERVER_ERROR])
            retryable = error.code >= 500 or error.code in {408, 429}
            raise LicenseClientError(code, message, network=retryable) from error
        except (URLError, TimeoutError, socket.timeout, OSError) as error:
            raise LicenseClientError(LicenseErrorCode.NETWORK_ERROR,
                                     MESSAGES[LicenseErrorCode.NETWORK_ERROR], network=True) from error
        except (ValueError, TypeError) as error:
            raise LicenseClientError(LicenseErrorCode.RESPONSE_INVALID,
                                     MESSAGES[LicenseErrorCode.RESPONSE_INVALID]) from error
