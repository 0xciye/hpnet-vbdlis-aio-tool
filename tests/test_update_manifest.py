import base64
from dataclasses import asdict

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from update_manifest import SemanticVersion, UpdateManifest


def manifest_payload():
    return {
        "product": "HPNet VBDLIS AIO Tool",
        "channel": "stable",
        "version": "1.10.0",
        "minimum_launcher_version": "1.5.0",
        "minimum_supported_version": "1.3.0",
        "mandatory": False,
        "release_date": "2026-09-21T03:00:00Z",
        "package_url": "https://updates.example.test/stable/1.10.0/app.zip",
        "package_size": 100,
        "sha256": "a" * 64,
        "signature": base64.b64encode(b"0" * 64).decode(),
        "release_notes": "Bản thử nghiệm.",
        "required_disk_space": 400,
        "architecture": "win-x64",
    }


def test_semver_comparison_is_numeric_and_honors_prerelease():
    assert SemanticVersion.parse("1.9.9") < SemanticVersion.parse("1.10.0")
    assert SemanticVersion.parse("2.0.0-beta.2") < SemanticVersion.parse("2.0.0-beta.11")
    assert SemanticVersion.parse("2.0.0-rc.1") < SemanticVersion.parse("2.0.0")
    assert SemanticVersion.parse("v2.0.0+build.8") == SemanticVersion.parse("2.0.0+other")


def test_manifest_validates_schema_channel_https_hash_and_disk_space():
    manifest = UpdateManifest.from_dict(manifest_payload())
    assert manifest.is_newer_than("1.9.9")
    for field, value in (
        ("channel", "customer-secret"),
        ("package_url", "http://example.test/app.zip"),
        ("sha256", "bad"),
        ("required_disk_space", 99),
    ):
        payload = manifest_payload()
        payload[field] = value
        with pytest.raises(ValueError):
            UpdateManifest.from_dict(payload)


def test_manifest_ed25519_signature_detects_any_metadata_change():
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    unsigned = UpdateManifest.from_dict(manifest_payload())
    payload = manifest_payload()
    payload["signature"] = base64.b64encode(private.sign(unsigned.signed_payload())).decode()
    signed = UpdateManifest.from_dict(payload)
    signed.verify(base64.b64encode(public).decode())

    tampered = asdict(signed)
    tampered["package_size"] = 101
    with pytest.raises(ValueError, match="Chữ ký manifest"):
        UpdateManifest.from_dict(tampered).verify(base64.b64encode(public).decode())

