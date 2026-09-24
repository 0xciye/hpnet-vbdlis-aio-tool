import base64
from datetime import datetime, timedelta, timezone
import json

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from server.app.database import Base, session_dependency
from server.app.licensing import license_key_hash, mask_license_key
from server.app.main import app
from server.app.models import (DeviceUpdateStatus, License, LicenseStatus, LicenseType,
                               Organization, Product, UpdateRelease)
from update_manifest import UpdateManifest


def setup_update_api(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'updates.db'}",
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    license_private = Ed25519PrivateKey.generate()
    update_private = Ed25519PrivateKey.generate()
    raw = lambda key: key.private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
        serialization.NoEncryption())
    monkeypatch.setenv("LICENSE_SIGNING_PRIVATE_KEY_B64",
                       base64.b64encode(raw(license_private)).decode())
    monkeypatch.setenv("UPDATE_SIGNING_PRIVATE_KEY_B64",
                       base64.b64encode(raw(update_private)).decode())
    monkeypatch.setenv("RELEASE_PUBLISH_TOKEN", "release-publish-token-for-tests-123456789")

    def override():
        with factory() as session:
            yield session

    app.dependency_overrides[session_dependency] = override
    key = "APP-UPDATE-TEST-KEY"
    with factory.begin() as session:
        organization = Organization(organization_code="UPDATE-TEST", organization_name="UBND Test")
        product = Product(code="HPNET-VBDLIS", name="HPNet VBDLIS")
        session.add_all((organization, product))
        session.flush()
        session.add(License(
            organization=organization, product=product,
            license_key_hash=license_key_hash(key), license_key_hint=mask_license_key(key),
            license_type=LicenseType.TERM, status=LicenseStatus.ACTIVE,
            starts_at=datetime.now(timezone.utc) - timedelta(minutes=1),
            expires_at=datetime.now(timezone.utc) + timedelta(days=7), seat_limit=1,
        ))
        session.add(UpdateRelease(
            product_id=product.id, channel="stable", version="1.10.0", mandatory=False,
            minimum_launcher_version="1.5.0", minimum_supported_version="1.3.0",
            package_url="https://github.com/example/releases/download/v1.10.0/app.zip",
            package_size=100, required_disk_space=400, sha256="a" * 64,
            architecture="win-x64", release_notes="Đã ký.", status="ACTIVE",
        ))
    public = update_private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return TestClient(app), factory, key, base64.b64encode(public).decode(), update_private


def activation_payload(key):
    return {
        "license_key": key, "product_code": "HPNET-VBDLIS", "device_id": "A" * 64,
        "device_name": "PC01", "os_version": "Windows 11", "architecture": "AMD64",
        "app_version": "1.0.0", "launcher_version": "1.0.0",
    }


def test_update_manifest_is_signed_and_cache_revalidated(tmp_path, monkeypatch):
    client, _, _, public, _ = setup_update_api(tmp_path, monkeypatch)
    response = client.get("/api/v1/updates/HPNET-VBDLIS/stable/manifest")

    assert response.status_code == 200
    manifest = UpdateManifest.from_dict(response.json())
    manifest.verify(public)
    assert manifest.version == "1.10.0"
    assert response.headers["cache-control"] == "no-cache, max-age=60"
    app.dependency_overrides.clear()


def test_product_force_update_turns_manifest_mandatory(tmp_path, monkeypatch):
    client, factory, _, _, _ = setup_update_api(tmp_path, monkeypatch)
    with factory.begin() as session:
        product = session.scalar(select(Product).where(Product.code == "HPNET-VBDLIS"))
        product.force_update = True
    response = client.get("/api/v1/updates/HPNET-VBDLIS/stable/manifest")
    assert response.status_code == 200
    assert response.json()["mandatory"] is True
    app.dependency_overrides.clear()


def test_update_package_sizes_use_bigint_columns():
    assert isinstance(UpdateRelease.__table__.c.package_size.type, BigInteger)
    assert isinstance(UpdateRelease.__table__.c.required_disk_space.type, BigInteger)


def test_update_telemetry_requires_valid_lease_and_updates_device(tmp_path, monkeypatch):
    client, factory, key, _, _ = setup_update_api(tmp_path, monkeypatch)
    activated = client.post("/api/v1/license/activate", json=activation_payload(key))
    assert activated.status_code == 200

    response = client.post("/api/v1/updates/status", json={
        "lease": activated.json()["lease"], "old_version": "1.0.0",
        "target_version": "1.10.0", "result": "FAILED_DOWNLOAD",
        "error_code": "UPDATE_NETWORK_ERROR",
    })

    assert response.status_code == 202
    with factory() as session:
        record = session.scalar(select(DeviceUpdateStatus))
        assert record.result == "FAILED_DOWNLOAD"
        assert record.error_code == "UPDATE_NETWORK_ERROR"
        assert record.last_update_attempt is not None
    denied = client.post("/api/v1/updates/status", json={
        "lease": activated.json()["lease"] + "tampered", "result": "SUCCESS",
    })
    assert denied.status_code == 403
    app.dependency_overrides.clear()


def test_ci_publish_requires_token_and_signed_manifest_and_is_idempotent(tmp_path, monkeypatch):
    client, factory, _, _, private = setup_update_api(tmp_path, monkeypatch)
    payload = {
        "product": "HPNET-VBDLIS", "channel": "stable", "version": "1.11.0",
        "minimum_launcher_version": "1.5.0", "minimum_supported_version": "1.3.0",
        "mandatory": False, "release_date": "2026-09-21T10:00:00+00:00",
        "package_url": "https://github.com/example/releases/download/v1.11.0/app.zip",
        "package_size": 100, "sha256": "b" * 64, "release_notes": "Signed CI release.",
        "required_disk_space": 400, "architecture": "win-x64",
        "minimum_os": "Windows 10", "required_runtime": "",
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":")).encode()
    payload["signature"] = base64.b64encode(private.sign(canonical)).decode()
    endpoint = "/api/v1/updates/releases/publish"
    assert client.post(endpoint, json=payload).status_code == 401
    headers = {"Authorization": "Bearer release-publish-token-for-tests-123456789"}
    created = client.post(endpoint, headers=headers, json=payload)
    assert created.status_code == 201
    assert client.post(endpoint, headers=headers, json=payload).status_code == 200
    installer = {
        "url": "https://github.com/example/releases/download/v1.11.0/HPNet-Setup-1.11.0-x64.exe",
        "filename": "HPNet-Setup-1.11.0-x64.exe", "size": 1234, "sha256": "c" * 64,
    }
    assert client.post(endpoint, headers=headers, json={
        "manifest": payload, "installer": installer,
    }).status_code == 200
    with factory() as session:
        release = session.scalar(select(UpdateRelease).where(UpdateRelease.version == "1.11.0"))
        assert release.installer_url == installer["url"]
        assert release.installer_filename == installer["filename"]
        assert release.installer_size == installer["size"]
        assert release.installer_sha256 == installer["sha256"]
    invalid = dict(installer, url="http://unsafe.example/setup.exe")
    assert client.post(endpoint, headers=headers, json={
        "manifest": payload, "installer": invalid,
    }).status_code == 422
    payload["package_size"] = 101
    assert client.post(endpoint, headers=headers, json=payload).status_code == 422
    app.dependency_overrides.clear()


def test_ci_upload_publishes_binaries_to_vps_route(tmp_path, monkeypatch):
    client, factory, _, _, private = setup_update_api(tmp_path, monkeypatch)
    monkeypatch.setenv("RELEASE_STORAGE_DIR", str(tmp_path / "releases"))
    package = b"PK" + b"verified update package"
    installer = b"MZ" + b"verified installer"
    payload = {
        "product": "HPNET-VBDLIS", "channel": "stable", "version": "1.12.0",
        "minimum_launcher_version": "1.5.0", "minimum_supported_version": "1.3.0",
        "mandatory": False, "release_date": "2026-09-22T10:00:00+00:00",
        "package_url": "https://ciyetools.me/releases/by-version/HPNET-VBDLIS/stable/1.12.0/update",
        "package_size": len(package), "sha256": __import__("hashlib").sha256(package).hexdigest(),
        "release_notes": "Private CI release.", "required_disk_space": len(package),
        "architecture": "win-x64", "minimum_os": "Windows 10", "required_runtime": "",
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":")).encode()
    payload["signature"] = base64.b64encode(private.sign(canonical)).decode()
    response = client.post("/api/v1/updates/releases/upload",
                           headers={"Authorization": "Bearer release-publish-token-for-tests-123456789"},
                           data={"manifest": json.dumps(payload)},
                           files={
                               "installer": ("HPNet-Setup-1.12.0.exe", installer, "application/octet-stream"),
                               "update_package": ("HPNet.VBDLIS.AIO.Tool.zip", package, "application/zip"),
                           })
    assert response.status_code == 201, response.text
    with factory() as session:
        release = session.scalar(select(UpdateRelease).where(UpdateRelease.version == "1.12.0"))
        assert release.status == "PUBLISHED"
        assert release.installer_size == len(installer)
        assert release.package_size == len(package)
        release_id = release.id
    assert (tmp_path / "releases" / release_id / "installer.exe").is_file()
    assert (tmp_path / "releases" / release_id / "update.zip").is_file()


def test_ci_upload_removes_only_superseded_binary_files(tmp_path, monkeypatch):
    client, factory, _, _, private = setup_update_api(tmp_path, monkeypatch)
    monkeypatch.setenv("RELEASE_STORAGE_DIR", str(tmp_path / "releases"))

    def signed_manifest(version: str, package: bytes) -> dict:
        payload = {
            "product": "HPNET-VBDLIS", "channel": "stable", "version": version,
            "minimum_launcher_version": "1.5.0", "minimum_supported_version": "1.3.0",
            "mandatory": False, "release_date": "2026-09-22T10:00:00+00:00",
            "package_url": f"https://ciyetools.me/releases/by-version/HPNET-VBDLIS/stable/{version}/update",
            "package_size": len(package), "sha256": __import__("hashlib").sha256(package).hexdigest(),
            "release_notes": "Cleanup test.", "required_disk_space": len(package),
            "architecture": "win-x64", "minimum_os": "Windows 10", "required_runtime": "",
        }
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        payload["signature"] = base64.b64encode(private.sign(canonical)).decode()
        return payload

    headers = {"Authorization": "Bearer release-publish-token-for-tests-123456789"}
    first_package = b"PK" + b"old package"
    first = client.post(
        "/api/v1/updates/releases/upload", headers=headers,
        data={"manifest": json.dumps(signed_manifest("1.12.0", first_package))},
        files={"installer": ("old.exe", b"MZold installer", "application/octet-stream"),
               "update_package": ("old.zip", first_package, "application/zip")},
    )
    assert first.status_code == 201, first.text
    with factory() as session:
        old = session.scalar(select(UpdateRelease).where(UpdateRelease.version == "1.12.0"))
        old_id = old.id
    assert (tmp_path / "releases" / old_id / "installer.exe").is_file()
    assert (tmp_path / "releases" / old_id / "update.zip").is_file()

    second_package = b"PK" + b"new package"
    second = client.post(
        "/api/v1/updates/releases/upload", headers=headers,
        data={"manifest": json.dumps(signed_manifest("1.13.0", second_package))},
        files={"installer": ("new.exe", b"MZnew installer", "application/octet-stream"),
               "update_package": ("new.zip", second_package, "application/zip")},
    )
    assert second.status_code == 201, second.text
    with factory() as session:
        old = session.scalar(select(UpdateRelease).where(UpdateRelease.version == "1.12.0"))
        current = session.scalar(select(UpdateRelease).where(UpdateRelease.version == "1.13.0"))
        assert old is not None and current is not None
        current_id = current.id
    assert not (tmp_path / "releases" / old_id).exists()
    assert (tmp_path / "releases" / current_id / "installer.exe").is_file()
    assert (tmp_path / "releases" / current_id / "update.zip").is_file()
    app.dependency_overrides.clear()
