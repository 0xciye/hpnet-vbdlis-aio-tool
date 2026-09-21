import base64
from datetime import datetime, timedelta, timezone
import json

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from license_client import LicenseClient, LicenseClientError, LicenseErrorCode


def signer():
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(serialization.Encoding.Raw,
                                               serialization.PublicFormat.Raw)
    return private, base64.b64encode(public).decode("ascii")


def signed_response(private, device_id, now, *, expires=None, minimum="1.0.0"):
    claims = {
        "schema": 1, "license_id": "license-id", "organization_id": "organization-id",
        "organization_name": "TEST UBND Xã", "product_id": "product-id",
        "device_id": device_id, "activation_id": "activation-id",
        "seat_used": 1, "seat_limit": 3, "issued_at": now.isoformat(),
        "server_time": now.isoformat(),
        "expires_at": (expires or now + timedelta(days=3)).isoformat(),
        "license_expiration": (now + timedelta(days=7)).isoformat(),
        "license_type": "TERM", "minimum_app_version": "1.0.0",
        "minimum_launcher_version": minimum, "features": {},
    }
    payload = json.dumps(claims, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
    token = ".".join((base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii"),
                      base64.urlsafe_b64encode(private.sign(payload)).rstrip(b"=").decode("ascii")))
    return {"lease": token, "claims": {"untrusted": True}, "license_key_hint": "••••-TEST"}


def protected(value):
    return b"protected:" + value[::-1]


def unprotected(value):
    assert value.startswith(b"protected:")
    return value[len(b"protected:"):][::-1]


def make_client(tmp_path, private, public, clock, response_factory=None):
    client = LicenseClient(
        config={"enabled": True, "server_url": "https://license.example.test",
                "public_key": public, "product_code": "HPNET-VBDLIS", "timeout_seconds": 3},
        data_dir=tmp_path, app_version="1.0.0", launcher_version="1.0.0",
        protect=protected, unprotect=unprotected, now=lambda: clock[0],
        transport=lambda url, payload, timeout: response_factory(payload) if response_factory else {},
    )
    return client


def test_online_activation_encrypts_key_and_accepts_signed_server_claims(tmp_path):
    private, public = signer()
    clock = [datetime(2026, 9, 21, 10, tzinfo=timezone.utc)]
    client = make_client(tmp_path, private, public, clock)
    client.transport = lambda url, payload, timeout: signed_response(
        private, payload["device_id"], clock[0])
    result = client.activate("HPNET-CUSTOM-KEY")
    assert result.valid and result.source == "ONLINE"
    assert result.claims["organization_name"] == "TEST UBND Xã"
    assert result.claims.get("untrusted") is None
    assert b"HPNET-CUSTOM-KEY" not in client.cache_path.read_bytes()
    assert client.stored_key() == "HPNET-CUSTOM-KEY"
    assert client.device_id() == result.claims["device_id"]


def test_network_outage_uses_valid_offline_lease_but_not_after_expiration(tmp_path):
    private, public = signer()
    clock = [datetime(2026, 9, 21, 10, tzinfo=timezone.utc)]
    client = make_client(tmp_path, private, public, clock)
    client.transport = lambda url, payload, timeout: signed_response(
        private, payload["device_id"], clock[0], expires=clock[0] + timedelta(hours=2))
    client.activate("KEY")
    client.transport = lambda *args: (_ for _ in ()).throw(
        LicenseClientError(LicenseErrorCode.NETWORK_ERROR, "offline", network=True))
    assert client.activate().source == "OFFLINE"
    clock[0] += timedelta(hours=3)
    with pytest.raises(LicenseClientError) as error:
        client.activate()
    assert error.value.code == LicenseErrorCode.NETWORK_ERROR


def test_server_denial_invalidates_cached_lease_instead_of_allowing_offline(tmp_path):
    private, public = signer()
    clock = [datetime(2026, 9, 21, 10, tzinfo=timezone.utc)]
    client = make_client(tmp_path, private, public, clock)
    client.transport = lambda url, payload, timeout: signed_response(private, payload["device_id"], clock[0])
    client.activate("KEY")
    client.transport = lambda *args: (_ for _ in ()).throw(
        LicenseClientError("LICENSE_REVOKED", "License đã bị thu hồi."))
    with pytest.raises(LicenseClientError) as error:
        client.activate()
    assert error.value.code == "LICENSE_REVOKED"
    with pytest.raises(LicenseClientError) as cached:
        client.cached_status()
    assert cached.value.code == LicenseErrorCode.REQUIRED


def test_tampered_lease_and_clock_rollback_are_rejected(tmp_path):
    private, public = signer()
    clock = [datetime(2026, 9, 21, 10, tzinfo=timezone.utc)]
    client = make_client(tmp_path, private, public, clock)
    client.transport = lambda url, payload, timeout: signed_response(private, payload["device_id"], clock[0])
    client.activate("KEY")
    clock[0] -= timedelta(hours=1)
    with pytest.raises(LicenseClientError) as rollback:
        client.cached_status()
    assert rollback.value.code == LicenseErrorCode.CLOCK_ROLLBACK
    clock[0] += timedelta(hours=1)
    record = client._read_cache()
    payload, signature = record["lease"].split(".")
    signature_bytes = bytearray(base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4)))
    signature_bytes[0] ^= 1
    record["lease"] = payload + "." + base64.urlsafe_b64encode(signature_bytes).rstrip(b"=").decode()
    client._write_cache(record)
    with pytest.raises(LicenseClientError) as tampered:
        client.cached_status()
    assert tampered.value.code == LicenseErrorCode.LEASE_INVALID


def test_minimum_launcher_version_is_enforced_semantically(tmp_path):
    private, public = signer()
    clock = [datetime(2026, 9, 21, 10, tzinfo=timezone.utc)]
    client = make_client(tmp_path, private, public, clock)
    client.transport = lambda url, payload, timeout: signed_response(
        private, payload["device_id"], clock[0], minimum="1.10.0")
    with pytest.raises(LicenseClientError) as error:
        client.activate("KEY")
    assert error.value.code == LicenseErrorCode.VERSION_UNSUPPORTED


def test_disabled_config_preserves_existing_unlicensed_development_build(tmp_path):
    client = LicenseClient(config={"enabled": False}, data_dir=tmp_path,
                           protect=protected, unprotect=unprotected)
    assert client.activate().source == "DISABLED"
    assert not client.cache_path.exists()


def test_update_telemetry_uses_verified_cached_lease(tmp_path):
    private, public = signer()
    clock = [datetime(2026, 9, 21, 10, tzinfo=timezone.utc)]
    client = make_client(tmp_path, private, public, clock)
    client.transport = lambda url, payload, timeout: signed_response(
        private, payload["device_id"], clock[0])
    client.activate("KEY")
    sent = []
    client.transport = lambda url, payload, timeout: sent.append((url, payload, timeout)) or {}

    assert client.report_update_status(
        "FAILED_DOWNLOAD", old_version="1.0.0", target_version="1.1.0",
        error_code="UPDATE_NETWORK_ERROR")
    assert sent[0][0].endswith("/api/v1/updates/status")
    assert sent[0][1]["lease"] == client._read_cache()["lease"]
    assert sent[0][1]["error_code"] == "UPDATE_NETWORK_ERROR"
    with pytest.raises(ValueError):
        client.report_update_status("not valid!")
