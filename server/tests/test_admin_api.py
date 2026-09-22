from datetime import datetime, timedelta, timezone

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from server.app.database import Base, session_dependency
from server.app.main import app
from server.app.models import (AdminRole, AdminUser, AuditLog, Device, DeviceStatus,
                               License, LicenseActivation, Organization, PaymentOrder,
                               PaymentTransaction, PaymentTransactionStatus)
from server.app.licensing import decrypt_license_key
from server.app.security import hash_password


PASSWORD = "VeryStrongPassword!123"


def setup_admin_api(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'admin.db'}",
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setenv("SESSION_SECRET", "test-session-secret-that-is-longer-than-32-bytes")

    def override():
        with factory() as session:
            yield session

    app.dependency_overrides[session_dependency] = override
    with factory() as session:
        session.add_all([
            AdminUser(username="root-admin", password_hash=hash_password(PASSWORD),
                      role=AdminRole.SUPER_ADMIN),
            AdminUser(username="viewer", password_hash=hash_password(PASSWORD),
                      role=AdminRole.READ_ONLY),
        ])
        session.commit()
    return TestClient(app), factory


def login(client, username="root-admin"):
    response = client.post("/api/v1/admin/login", json={"username": username, "password": PASSWORD})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_admin_end_to_end_create_custom_license_and_manage_it(tmp_path, monkeypatch):
    client, factory = setup_admin_api(tmp_path, monkeypatch)
    headers = login(client)
    organization = client.post("/api/v1/admin/organizations", headers=headers, json={
        "organization_code": "UBND-TEST", "organization_name": "TEST UBND Xã",
        "province": "Hải Phòng", "commune": "Xã kiểm thử",
    })
    assert organization.status_code == 201
    product = client.post("/api/v1/admin/products", headers=headers, json={
        "code": "HPNET", "name": "HPNet VBDLIS", "minimum_supported_version": "1.0.0",
        "minimum_launcher_version": "1.0.0",
    })
    assert product.status_code == 201
    created = client.post("/api/v1/admin/licenses", headers=headers, json={
        "organization_id": organization.json()["id"], "product_id": product.json()["id"],
        "seats": 3, "starts_at": datetime.now(timezone.utc).isoformat(),
        "duration_days": 7, "custom_key": "XA-TANPHU-2026",
    })
    assert created.status_code == 201
    assert created.json()["license_key"] == "XA-TANPHU-2026"
    assert created.json()["device_policy"] == "SEAT_LIMITED"
    license_id = created.json()["id"]

    listing = client.get("/api/v1/admin/licenses", headers=headers).json()
    assert listing[0]["key_hint"].endswith("2026")
    assert listing[0]["license_key"] == "XA-TANPHU-2026"

    seats = client.post(f"/api/v1/admin/licenses/{license_id}/seats", headers=headers,
                        json={"seats": 5})
    assert seats.status_code == 200 and seats.json()["seat_limit"] == 5
    suspended = client.post(f"/api/v1/admin/licenses/{license_id}/status", headers=headers,
                            json={"status": "SUSPENDED"})
    assert suspended.json()["status"] == "SUSPENDED"
    permanent = client.post(f"/api/v1/admin/licenses/{license_id}/renew", headers=headers,
                            json={"perpetual": True})
    assert permanent.status_code == 200
    assert permanent.json()["license_type"] == "PERPETUAL"
    assert permanent.json()["expires_at"] is None

    with factory() as session:
        license = session.get(License, license_id)
        assert license.license_key_hash != "XA-TANPHU-2026"
        assert session.scalars(select(AuditLog).where(AuditLog.target_id == license_id)).all()
    app.dependency_overrides.clear()


def test_admin_creates_prefixed_locked_and_unlimited_custom_keys(tmp_path, monkeypatch):
    client, _ = setup_admin_api(tmp_path, monkeypatch)
    headers = login(client)
    organization = client.post("/api/v1/admin/organizations", headers=headers, json={
        "organization_code": "MAODIEN", "organization_name": "Mao Điền",
    }).json()
    product = client.post("/api/v1/admin/products", headers=headers, json={
        "code": "HPNET", "name": "HPNet",
    }).json()
    base = {
        "organization_id": organization["id"], "product_id": product["id"],
        "seats": 1, "starts_at": datetime.now(timezone.utc).isoformat(), "duration_days": 30,
    }
    locked = client.post("/api/v1/admin/licenses", headers=headers, json={
        **base, "key_prefix": "MAODIEN", "device_policy": "DEVICE_LOCKED",
    })
    assert locked.status_code == 201
    assert locked.json()["device_policy"] == "DEVICE_LOCKED"
    assert locked.json()["license_key"].startswith("MAODIEN-")
    assert len(locked.json()["license_key"].removeprefix("MAODIEN-")) == 9
    unlimited = client.post("/api/v1/admin/licenses", headers=headers, json={
        **base, "custom_key": "CIYE", "device_policy": "UNLIMITED",
    })
    assert unlimited.status_code == 201
    assert unlimited.json()["license_key"] == "CIYE"
    assert unlimited.json()["device_policy"] == "UNLIMITED"
    app.dependency_overrides.clear()


def test_admin_can_create_key_without_organization(tmp_path, monkeypatch):
    client, factory = setup_admin_api(tmp_path, monkeypatch)
    headers = login(client)
    product = client.post("/api/v1/admin/products", headers=headers, json={
        "code": "NOORG", "name": "Không gắn tổ chức",
    }).json()
    created = client.post("/api/v1/admin/licenses", headers=headers, json={
        "product_id": product["id"], "starts_at": datetime.now(timezone.utc).isoformat(),
        "duration_days": 30, "custom_key": "CIYE",
    })
    assert created.status_code == 201
    with factory() as session:
        item = session.get(License, created.json()["id"])
        assert item.organization.organization_code == "NO-ORGANIZATION"
        assert item.encrypted_license_key and item.encrypted_license_key != "CIYE"
    assert client.get("/api/v1/admin/licenses", headers=headers).json()[0]["license_key"] == "CIYE"
    app.dependency_overrides.clear()


def test_invalid_license_key_cipher_returns_service_unavailable_not_500(tmp_path, monkeypatch):
    client, _ = setup_admin_api(tmp_path, monkeypatch)
    headers = login(client)
    product = client.post("/api/v1/admin/products", headers=headers, json={
        "code": "BAD-CIPHER", "name": "Bad cipher test",
    }).json()
    monkeypatch.setenv("LICENSE_KEY_ENCRYPTION_KEY", "not-a-fernet-key")
    monkeypatch.delenv("PAYMENT_KEY_ENCRYPTION_KEY", raising=False)
    response = client.post("/api/v1/admin/licenses", headers=headers, json={
        "product_id": product["id"], "starts_at": datetime.now(timezone.utc).isoformat(),
        "duration_days": 30, "custom_key": "CIYE",
    })
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "LICENSE_KEY_STORAGE_UNAVAILABLE"
    app.dependency_overrides.clear()


def test_invalid_license_cipher_falls_back_to_valid_payment_cipher(tmp_path, monkeypatch):
    client, _ = setup_admin_api(tmp_path, monkeypatch)
    headers = login(client)
    product = client.post("/api/v1/admin/products", headers=headers, json={
        "code": "FALLBACK-CIPHER", "name": "Fallback cipher test",
    }).json()
    monkeypatch.setenv("LICENSE_KEY_ENCRYPTION_KEY", "not-a-fernet-key")
    monkeypatch.setenv("PAYMENT_KEY_ENCRYPTION_KEY", Fernet.generate_key().decode())
    created = client.post("/api/v1/admin/licenses", headers=headers, json={
        "product_id": product["id"], "starts_at": datetime.now(timezone.utc).isoformat(),
        "duration_days": 30, "custom_key": "CIYE-FALLBACK",
    })
    assert created.status_code == 201
    assert created.json()["license_key"] == "CIYE-FALLBACK"
    assert client.get("/api/v1/admin/licenses", headers=headers).json()[0]["license_key"] == "CIYE-FALLBACK"
    app.dependency_overrides.clear()


def test_read_only_api_never_returns_plaintext_license_key(tmp_path, monkeypatch):
    client, _ = setup_admin_api(tmp_path, monkeypatch)
    headers = login(client)
    product = client.post("/api/v1/admin/products", headers=headers, json={
        "code": "ROLE-KEY", "name": "Role key test",
    }).json()
    client.post("/api/v1/admin/licenses", headers=headers, json={
        "product_id": product["id"], "starts_at": datetime.now(timezone.utc).isoformat(),
        "duration_days": 30, "custom_key": "CIYE-ROLE-SECRET",
    })

    listing = client.get("/api/v1/admin/licenses", headers=login(client, "viewer"))
    assert listing.status_code == 200
    assert listing.json()[0]["license_key"] is None
    assert listing.json()[0]["key_hint"].endswith("CRET")
    assert "CIYE-ROLE-SECRET" not in listing.text
    app.dependency_overrides.clear()


def test_license_listing_reports_invalid_cipher_without_500(tmp_path, monkeypatch):
    client, _ = setup_admin_api(tmp_path, monkeypatch)
    headers = login(client)
    product = client.post("/api/v1/admin/products", headers=headers, json={
        "code": "LIST-CIPHER", "name": "List cipher test",
    }).json()
    created = client.post("/api/v1/admin/licenses", headers=headers, json={
        "product_id": product["id"], "starts_at": datetime.now(timezone.utc).isoformat(),
        "duration_days": 30, "custom_key": "LIST-CIPHER-KEY",
    })
    assert created.status_code == 201
    monkeypatch.setenv("LICENSE_KEY_ENCRYPTION_KEY", "not-a-fernet-key")
    monkeypatch.delenv("PAYMENT_KEY_ENCRYPTION_KEY", raising=False)
    response = client.get("/api/v1/admin/licenses", headers=headers)
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "LICENSE_KEY_STORAGE_UNAVAILABLE"
    app.dependency_overrides.clear()


def test_license_listing_reads_legacy_payment_cipher_after_key_rotation(tmp_path, monkeypatch):
    client, _ = setup_admin_api(tmp_path, monkeypatch)
    legacy = Fernet.generate_key().decode()
    current = Fernet.generate_key().decode()
    monkeypatch.setenv("LICENSE_KEY_ENCRYPTION_KEY", current)
    monkeypatch.setenv("PAYMENT_KEY_ENCRYPTION_KEY", legacy)
    encrypted = Fernet(legacy.encode()).encrypt(b"CIYE").decode()
    assert decrypt_license_key(encrypted) == "CIYE"
    app.dependency_overrides.clear()


def test_admin_can_hide_license_and_history_is_retained(tmp_path, monkeypatch):
    client, factory = setup_admin_api(tmp_path, monkeypatch)
    headers = login(client)
    product = client.post("/api/v1/admin/products", headers=headers, json={
        "code": "HIDE", "name": "Hide test",
    }).json()
    created = client.post("/api/v1/admin/licenses", headers=headers, json={
        "product_id": product["id"], "starts_at": datetime.now(timezone.utc).isoformat(),
        "duration_days": 30, "custom_key": "HIDE-ME",
    }).json()
    license_id = created["id"]
    deleted = client.post(f"/api/v1/admin/licenses/{license_id}/delete", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json() == {"id": license_id, "status": "REVOKED", "deleted": True}
    assert client.get("/api/v1/admin/licenses", headers=headers).json() == []
    assert client.post(f"/api/v1/admin/licenses/{license_id}/delete", headers=headers).status_code == 404
    with factory() as session:
        item = session.get(License, license_id)
        assert item.status == "REVOKED" and item.deleted_at is not None
        assert session.scalar(select(AuditLog).where(
            AuditLog.target_id == license_id, AuditLog.action == "LICENSE_HIDDEN"))
    app.dependency_overrides.clear()


def test_admin_api_matches_unmatched_payment_once(tmp_path, monkeypatch):
    client, factory = setup_admin_api(tmp_path, monkeypatch)
    monkeypatch.setenv("SEPAY_BANK_ACCOUNT", "0123456789")
    headers = login(client)
    organization = client.post("/api/v1/admin/organizations", headers=headers, json={
        "organization_code": "PAY-MATCH", "organization_name": "Payment match",
    }).json()
    product = client.post("/api/v1/admin/products", headers=headers, json={
        "code": "PAY-MATCH", "name": "Payment match",
    }).json()
    starts_at = datetime.now(timezone.utc)
    created = client.post("/api/v1/admin/licenses", headers=headers, json={
        "organization_id": organization["id"], "product_id": product["id"],
        "starts_at": starts_at.isoformat(), "duration_days": 30,
        "custom_key": "PAY-MATCH-KEY",
    }).json()
    with factory.begin() as session:
        order = PaymentOrder(
            public_token="payment-match-token", order_code="HPNMATCHORDER1",
            organization_id=organization["id"], product_id=product["id"],
            license_id=created["id"], purpose="RENEWAL", amount=120_000,
            duration_days=30, status="PENDING", expires_at=starts_at + timedelta(minutes=10),
        )
        session.add(order)
        session.flush()
        raw_payload = {
            "id": "tx-api-unmatched", "gateway": "MBBank",
            "transactionDate": starts_at.isoformat(), "accountNumber": "0123456789",
            "code": "HPNWRONGCODE0", "content": "HPNWRONGCODE0",
            "transferType": "in", "transferAmount": 120_000, "currency": "VND",
            "referenceCode": "REF-API-MATCH",
        }
        transaction = PaymentTransaction(
            sepay_transaction_id="tx-api-unmatched", payment_code="HPNWRONGCODE0",
            account_number="0123456789", transfer_amount=120_000,
            raw_payload=raw_payload, status=PaymentTransactionStatus.UNMATCHED,
            rejection_reason="PAYMENT_ORDER_NOT_FOUND",
        )
        session.add(transaction)
        session.flush()
        order_id, transaction_id = order.id, transaction.id
    matched = client.post(
        f"/api/v1/admin/payment-transactions/{transaction_id}/match",
        headers=headers,
        json={"order_id": order_id, "note": "Đã xác minh đúng khách hàng."},
    )
    assert matched.status_code == 200 and matched.json()["processed"] is True
    repeated = client.post(
        f"/api/v1/admin/payment-transactions/{transaction_id}/match",
        headers=headers,
        json={"order_id": order_id, "note": "Không xử lý lần hai."},
    )
    assert repeated.status_code == 409
    refunded = client.post(
        f"/api/v1/admin/payment-transactions/{transaction_id}/refund",
        headers=headers, json={"note": "Đã hoàn tiền ngoài hệ thống."},
    )
    assert refunded.status_code == 200
    assert refunded.json()["status"] == "REFUNDED"
    assert refunded.json()["already_refunded"] is False
    repeated_refund = client.post(
        f"/api/v1/admin/payment-transactions/{transaction_id}/refund",
        headers=headers, json={"note": "Không ghi nhận hoàn tiền hai lần."},
    )
    assert repeated_refund.status_code == 200
    assert repeated_refund.json()["already_refunded"] is True
    with factory() as session:
        assert session.get(PaymentTransaction, transaction_id).status == PaymentTransactionStatus.REFUNDED
        assert session.get(PaymentOrder, order_id).status == "REFUNDED"
        assert session.scalar(select(AuditLog).where(
            AuditLog.action == "PAYMENT_MATCHED_MANUALLY",
            AuditLog.target_id == transaction_id,
        ))
        assert session.scalar(select(AuditLog).where(
            AuditLog.action == "PAYMENT_REFUND_RECORDED",
            AuditLog.target_id == transaction_id,
        ))
    app.dependency_overrides.clear()


def test_duplicate_custom_key_is_rejected_and_read_only_role_cannot_mutate(tmp_path, monkeypatch):
    client, _ = setup_admin_api(tmp_path, monkeypatch)
    root = login(client)
    organization = client.post("/api/v1/admin/organizations", headers=root,
                               json={"organization_code": "ORG", "organization_name": "Org"}).json()
    product = client.post("/api/v1/admin/products", headers=root,
                          json={"code": "APP", "name": "App"}).json()
    payload = {"organization_id": organization["id"], "product_id": product["id"], "seats": 1,
               "starts_at": datetime.now(timezone.utc).isoformat(), "duration_days": 1,
               "custom_key": "CUSTOM-LICENSE"}
    assert client.post("/api/v1/admin/licenses", headers=root, json=payload).status_code == 201
    assert client.post("/api/v1/admin/licenses", headers=root, json=payload).status_code == 409

    viewer = login(client, "viewer")
    denied = client.post("/api/v1/admin/organizations", headers=viewer,
                         json={"organization_code": "DENIED", "organization_name": "Denied"})
    assert denied.status_code == 403
    assert denied.json()["detail"]["code"] == "ADMIN_PERMISSION_DENIED"
    app.dependency_overrides.clear()


def test_logout_revokes_server_side_session(tmp_path, monkeypatch):
    client, _ = setup_admin_api(tmp_path, monkeypatch)
    headers = login(client)
    assert client.post("/api/v1/admin/logout", headers=headers).status_code == 200
    assert client.get("/api/v1/admin/organizations", headers=headers).status_code == 401
    app.dependency_overrides.clear()


def test_super_admin_can_publish_update_release_metadata(tmp_path, monkeypatch):
    client, _ = setup_admin_api(tmp_path, monkeypatch)
    headers = login(client)
    assert client.post("/api/v1/admin/products", headers=headers,
                       json={"code": "HPNET-VBDLIS", "name": "HPNet VBDLIS"}).status_code == 201
    payload = {
        "product_code": "HPNET-VBDLIS", "channel": "stable", "version": "1.10.0",
        "minimum_launcher_version": "1.5.0", "minimum_supported_version": "1.3.0",
        "package_url": "https://github.com/example/releases/download/v1.10.0/app.zip",
        "package_size": 100, "required_disk_space": 400, "sha256": "a" * 64,
        "architecture": "win-x64", "release_notes": "Bản đã ký.",
    }
    created = client.post("/api/v1/admin/update-releases", headers=headers, json=payload)
    assert created.status_code == 201
    assert created.json()["version"] == "1.10.0"
    assert client.post("/api/v1/admin/update-releases", headers=headers,
                       json=payload).status_code == 409
    listing = client.get("/api/v1/admin/update-releases", headers=headers,
                         params={"product_code": "HPNET-VBDLIS"})
    assert listing.status_code == 200
    assert listing.json()[0]["minimum_supported_version"] == "1.3.0"
    app.dependency_overrides.clear()


def test_admin_login_is_rate_limited_by_hashed_identity(tmp_path, monkeypatch):
    client, _ = setup_admin_api(tmp_path, monkeypatch)
    for _ in range(5):
        response = client.post("/api/v1/admin/login",
                               json={"username": "root-admin", "password": "wrong"})
        assert response.status_code == 401
    blocked = client.post("/api/v1/admin/login",
                          json={"username": "root-admin", "password": PASSWORD})
    assert blocked.status_code == 429
    assert blocked.json()["detail"]["code"] == "ADMIN_LOGIN_RATE_LIMITED"
    app.dependency_overrides.clear()


def test_admin_manages_organization_device_blocking_and_audit_history(tmp_path, monkeypatch):
    client, factory = setup_admin_api(tmp_path, monkeypatch)
    headers = login(client)
    organization = client.post("/api/v1/admin/organizations", headers=headers, json={
        "organization_code": "ORG-MANAGED", "organization_name": "Tổ chức quản lý",
    }).json()
    product = client.post("/api/v1/admin/products", headers=headers, json={
        "code": "MANAGED-APP", "name": "Managed App",
    }).json()
    created = client.post("/api/v1/admin/licenses", headers=headers, json={
        "organization_id": organization["id"], "product_id": product["id"],
        "seats": 1, "starts_at": datetime.now(timezone.utc).isoformat(),
        "duration_days": 7,
    }).json()
    with factory.begin() as session:
        device = Device(device_id="hashed-device-01", device_name="PC Kế toán",
                        app_version="1.2.3", launcher_version="1.1.0")
        session.add(device)
        session.flush()
        activation = LicenseActivation(license_id=created["id"], device_id=device.id,
                                       status=DeviceStatus.ACTIVE)
        session.add(activation)
        session.flush()
        device_id = device.id
        activation_id = activation.id

    updated = client.patch(f"/api/v1/admin/organizations/{organization['id']}", headers=headers,
                           json={"contact_phone": "0900000000", "status": "DISABLED"})
    assert updated.status_code == 200 and updated.json()["status"] == "DISABLED"
    assert client.get("/api/v1/admin/organizations", headers=headers,
                      params={"q": "0900000000"}).json()[0]["id"] == organization["id"]

    listed = client.get("/api/v1/admin/devices", headers=headers,
                        params={"q": "1.2.3"}).json()
    assert listed[0]["id"] == device_id and listed[0]["active_licenses"] == 1
    blocked = client.post(f"/api/v1/admin/devices/{device_id}/status", headers=headers,
                          json={"status": "BLOCKED"})
    assert blocked.status_code == 200 and blocked.json()["status"] == "BLOCKED"
    with factory() as session:
        assert session.get(Device, device_id).status == DeviceStatus.BLOCKED
        assert session.get(LicenseActivation, activation_id).status == DeviceStatus.BLOCKED
        assert session.get(Organization, organization["id"]).status == "DISABLED"

    unblocked = client.post(f"/api/v1/admin/devices/{device_id}/status", headers=headers,
                            json={"status": "ACTIVE"})
    assert unblocked.status_code == 200
    with factory() as session:
        assert session.get(Device, device_id).status == DeviceStatus.ACTIVE
        assert session.get(LicenseActivation, activation_id).status == DeviceStatus.BLOCKED

    events = client.get("/api/v1/admin/audit-logs", headers=headers).json()
    assert {event["action"] for event in events} >= {
        "ORGANIZATION_UPDATED", "DEVICE_STATUS_BLOCKED", "DEVICE_STATUS_ACTIVE",
    }
    viewer = login(client, "viewer")
    assert client.post(f"/api/v1/admin/devices/{device_id}/status", headers=viewer,
                       json={"status": "BLOCKED"}).status_code == 403
    app.dependency_overrides.clear()


def test_super_admin_can_create_account_and_reset_password(tmp_path, monkeypatch):
    client, factory = setup_admin_api(tmp_path, monkeypatch)
    headers = login(client)
    created = client.post("/api/v1/admin/users", headers=headers, json={
        "username": "license-support", "password": "FirstStrongPassword!123",
        "role": "SUPPORT",
    })
    assert created.status_code == 201
    assert created.json()["role"] == "SUPPORT"
    duplicate = client.post("/api/v1/admin/users", headers=headers, json={
        "username": "license-support", "password": "AnotherStrongPassword!123",
        "role": "ADMIN",
    })
    assert duplicate.status_code == 409
    support_login = client.post("/api/v1/admin/login", json={
        "username": "license-support", "password": "FirstStrongPassword!123",
    })
    assert support_login.status_code == 200
    support_headers = {"Authorization": f"Bearer {support_login.json()['access_token']}"}
    reset = client.post("/api/v1/admin/users/license-support/password", headers=headers,
                        json={"password": "ChangedStrongPassword!456"})
    assert reset.status_code == 200
    assert client.get("/api/v1/admin/organizations", headers=support_headers).status_code == 401
    old_login = client.post("/api/v1/admin/login", json={
        "username": "license-support", "password": "FirstStrongPassword!123",
    })
    assert old_login.status_code == 401
    new_login = client.post("/api/v1/admin/login", json={
        "username": "license-support", "password": "ChangedStrongPassword!456",
    })
    assert new_login.status_code == 200
    with factory() as session:
        events = session.scalars(select(AuditLog).where(
            AuditLog.target_type == "admin_user")).all()
        assert {item.action for item in events} >= {"ADMIN_USER_CREATED", "ADMIN_PASSWORD_RESET"}
    app.dependency_overrides.clear()
