from __future__ import annotations

import base64
from datetime import datetime, timezone
import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


class LeaseSigner:
    def __init__(self, private_key_base64: str):
        try:
            raw = base64.b64decode(private_key_base64, validate=True)
            self.private_key = Ed25519PrivateKey.from_private_bytes(raw)
        except (ValueError, TypeError) as error:
            raise ValueError("LICENSE_SIGNING_PRIVATE_KEY_B64 không hợp lệ.") from error

    def sign(self, claims: dict) -> str:
        payload = json.dumps(claims, ensure_ascii=False, sort_keys=True,
                             separators=(",", ":")).encode("utf-8")
        return f"{_b64encode(payload)}.{_b64encode(self.private_key.sign(payload))}"

    def public_key_base64(self) -> str:
        from cryptography.hazmat.primitives import serialization
        raw = self.private_key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        return base64.b64encode(raw).decode("ascii")


def verify_lease(token: str, public_key_base64: str, *, now: datetime | None = None) -> dict:
    try:
        payload_text, signature_text = token.split(".", 1)
        payload = _b64decode(payload_text)
        signature = _b64decode(signature_text)
        public = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_base64, validate=True))
        public.verify(signature, payload)
        claims = json.loads(payload)
        expires = datetime.fromisoformat(claims["expires_at"].replace("Z", "+00:00"))
    except (ValueError, KeyError, TypeError, json.JSONDecodeError, InvalidSignature) as error:
        raise ValueError("Lease không hợp lệ hoặc chữ ký đã bị thay đổi.") from error
    trusted_now = now or datetime.now(timezone.utc)
    if expires <= trusted_now:
        raise ValueError("Lease đã hết hạn; cần kết nối máy chủ để xác minh lại.")
    return claims
