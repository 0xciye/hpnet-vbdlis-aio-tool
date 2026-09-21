import base64
from datetime import datetime, timedelta, timezone

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from server.app.database import Base, session_dependency
from server.app.licensing import license_key_hash, mask_license_key
from server.app.main import app
from server.app.models import License, LicenseStatus, LicenseType, Organization, Product


def setup_api(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'api.db'}",
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    private = Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    monkeypatch.setenv("LICENSE_SIGNING_PRIVATE_KEY_B64", base64.b64encode(private).decode())

    def override():
        with factory() as session:
            yield session

    app.dependency_overrides[session_dependency] = override
    with factory() as session:
        organization = Organization(organization_code="API-TEST", organization_name="UBND Xã API")
        product = Product(code="APP", name="Ứng dụng", minimum_supported_version="1.0.0",
                          minimum_launcher_version="1.0.0")
        key = "APP-API-TEST-KEY"
        session.add(License(
            organization=organization, product=product,
            license_key_hash=license_key_hash(key), license_key_hint=mask_license_key(key),
            license_type=LicenseType.TERM, status=LicenseStatus.ACTIVE,
            starts_at=datetime.now(timezone.utc) - timedelta(minutes=1),
            expires_at=datetime.now(timezone.utc) + timedelta(days=7), seat_limit=1,
        ))
        session.commit()
    return TestClient(app), key


def request(key, device):
    return {
        "license_key": key,
        "product_code": "APP",
        "device_id": device * 64,
        "device_name": f"PC{device}",
        "os_version": "Windows 11",
        "architecture": "AMD64",
        "app_version": "1.0.0",
        "launcher_version": "1.0.0",
    }


def test_health_is_minimal_and_does_not_disclose_infrastructure(tmp_path, monkeypatch):
    client, _ = setup_api(tmp_path, monkeypatch)
    response = client.get("/health", headers={"X-Request-ID": "test-request-123"})
    assert response.json() == {"status": "ok"}
    assert response.headers["X-Request-ID"] == "test-request-123"
    app.dependency_overrides.clear()


def test_activation_api_returns_signed_lease_and_structured_seat_error(tmp_path, monkeypatch):
    client, key = setup_api(tmp_path, monkeypatch)
    first = client.post("/api/v1/license/activate", json=request(key, "A"))
    assert first.status_code == 200
    assert first.json()["claims"]["seat_used"] == 1
    second = client.post("/api/v1/license/activate", json=request(key, "B"))
    assert second.status_code == 403
    assert second.json()["detail"]["code"] == "SEAT_LIMIT_REACHED"
    app.dependency_overrides.clear()


def test_activation_api_rejects_license_for_another_product(tmp_path, monkeypatch):
    client, key = setup_api(tmp_path, monkeypatch)
    payload = request(key, "A")
    payload["product_code"] = "ANOTHER-APP"

    response = client.post("/api/v1/license/activate", json=payload)

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "LICENSE_PRODUCT_MISMATCH"
    app.dependency_overrides.clear()


def test_api_rejects_unhashed_raw_hardware_identifiers(tmp_path, monkeypatch):
    client, key = setup_api(tmp_path, monkeypatch)
    response = client.post("/api/v1/license/activate", json=request(key, "raw serial number!"))
    assert response.status_code == 422
    app.dependency_overrides.clear()


def test_license_status_keeps_license_key_out_of_the_url(tmp_path, monkeypatch):
    client, key = setup_api(tmp_path, monkeypatch)
    response = client.post("/api/v1/license/status", json={"license_key": key})
    assert response.status_code == 200
    assert response.json()["license_key_hint"].endswith(key[-4:])
    assert key not in response.text
    assert client.get("/api/v1/license/status", params={"license_key": key}).status_code == 405
    app.dependency_overrides.clear()
