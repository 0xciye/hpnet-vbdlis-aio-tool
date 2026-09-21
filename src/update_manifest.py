"""Validated, signed metadata for staged desktop updates."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import base64
import json
import re
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


SEMVER = re.compile(
    r"^v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$"
)
SHA256 = re.compile(r"^[0-9a-f]{64}$")
CHANNELS = {"stable", "beta", "internal"}


@dataclass(frozen=True, slots=True)
class SemanticVersion:
    major: int
    minor: int
    patch: int
    prerelease: tuple[str, ...] = ()
    build: str = ""

    @classmethod
    def parse(cls, value: object) -> "SemanticVersion":
        match = SEMVER.fullmatch(str(value).strip())
        if not match:
            raise ValueError(f"Phiên bản không đúng SemVer: {value}")
        prerelease = tuple(match.group(4).split(".")) if match.group(4) else ()
        for item in prerelease:
            if item.isdigit() and len(item) > 1 and item.startswith("0"):
                raise ValueError(f"Định danh prerelease không hợp lệ: {item}")
        return cls(int(match.group(1)), int(match.group(2)), int(match.group(3)),
                   prerelease, match.group(5) or "")

    def _compare_prerelease(self, other: "SemanticVersion") -> int:
        if not self.prerelease and not other.prerelease:
            return 0
        if not self.prerelease:
            return 1
        if not other.prerelease:
            return -1
        for left, right in zip(self.prerelease, other.prerelease):
            if left == right:
                continue
            if left.isdigit() and right.isdigit():
                return -1 if int(left) < int(right) else 1
            if left.isdigit() != right.isdigit():
                return -1 if left.isdigit() else 1
            return -1 if left < right else 1
        return (len(self.prerelease) > len(other.prerelease)) - (len(self.prerelease) < len(other.prerelease))

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, SemanticVersion):
            return NotImplemented
        core = (self.major, self.minor, self.patch)
        other_core = (other.major, other.minor, other.patch)
        return core < other_core or core == other_core and self._compare_prerelease(other) < 0

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, SemanticVersion):
            return False
        return ((self.major, self.minor, self.patch), self.prerelease) == (
            (other.major, other.minor, other.patch), other.prerelease
        )


@dataclass(frozen=True, slots=True)
class UpdateManifest:
    product: str
    channel: str
    version: str
    minimum_launcher_version: str
    minimum_supported_version: str
    mandatory: bool
    release_date: str
    package_url: str
    package_size: int
    sha256: str
    signature: str
    release_notes: str
    required_disk_space: int
    architecture: str = "win-x64"
    minimum_os: str = "Windows 10"
    required_runtime: str = ""

    @classmethod
    def from_dict(cls, payload: dict) -> "UpdateManifest":
        if not isinstance(payload, dict):
            raise ValueError("Manifest phải là một JSON object.")
        # List the signed contract explicitly so accidental schema changes cannot
        # silently weaken required release metadata.
        required = {
            "product", "channel", "version", "minimum_launcher_version",
            "minimum_supported_version", "mandatory", "release_date", "package_url",
            "package_size", "sha256", "signature", "release_notes", "required_disk_space",
        }
        missing = sorted(required - payload.keys())
        if missing:
            raise ValueError("Manifest thiếu trường: " + ", ".join(missing))
        values = {field: payload[field] for field in cls.__dataclass_fields__ if field in payload}
        manifest = cls(**values)
        manifest.validate()
        return manifest

    def validate(self) -> None:
        if not self.product.strip():
            raise ValueError("Manifest thiếu tên sản phẩm.")
        if self.channel not in CHANNELS:
            raise ValueError("Kênh phát hành không hợp lệ.")
        for value in (self.version, self.minimum_launcher_version, self.minimum_supported_version):
            SemanticVersion.parse(value)
        try:
            datetime.fromisoformat(self.release_date.replace("Z", "+00:00"))
        except ValueError as error:
            raise ValueError("Ngày phát hành không đúng ISO-8601.") from error
        url = urlsplit(self.package_url)
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            raise ValueError("Package URL phải là HTTPS và không chứa thông tin đăng nhập.")
        if not isinstance(self.package_size, int) or self.package_size <= 0:
            raise ValueError("Kích thước package không hợp lệ.")
        if not isinstance(self.required_disk_space, int) or self.required_disk_space < self.package_size:
            raise ValueError("Dung lượng yêu cầu phải ít nhất bằng kích thước package.")
        if not SHA256.fullmatch(self.sha256.casefold()):
            raise ValueError("SHA-256 trong manifest không hợp lệ.")
        if self.architecture not in {"win-x64", "win-arm64"}:
            raise ValueError("Kiến trúc package không được hỗ trợ.")
        if not isinstance(self.minimum_os, str) or not self.minimum_os.strip():
            raise ValueError("Manifest thiếu phiên bản Windows tối thiểu.")
        if not isinstance(self.required_runtime, str):
            raise ValueError("Yêu cầu runtime trong manifest không hợp lệ.")
        try:
            signature = base64.b64decode(self.signature, validate=True)
        except (ValueError, TypeError) as error:
            raise ValueError("Chữ ký manifest không đúng Base64.") from error
        if len(signature) != 64:
            raise ValueError("Chữ ký Ed25519 phải dài 64 byte.")

    def signed_payload(self) -> bytes:
        payload = {field: getattr(self, field) for field in self.__dataclass_fields__ if field != "signature"}
        return json.dumps(payload, ensure_ascii=False, sort_keys=True,
                          separators=(",", ":")).encode("utf-8")

    def verify(self, public_key_base64: str) -> None:
        try:
            public_bytes = base64.b64decode(public_key_base64, validate=True)
            signature = base64.b64decode(self.signature, validate=True)
            Ed25519PublicKey.from_public_bytes(public_bytes).verify(signature, self.signed_payload())
        except (ValueError, InvalidSignature) as error:
            raise ValueError("Chữ ký manifest không hợp lệ.") from error

    def is_newer_than(self, current_version: str) -> bool:
        return SemanticVersion.parse(current_version) < SemanticVersion.parse(self.version)
