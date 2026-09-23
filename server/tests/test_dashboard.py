import re
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from server.app.database import Base
from server.app.main import app
from server.app.models import (AdminRole, AdminUser, AuditLog, Device, DevicePolicy,
                               DeviceStatus, DeviceUpdateStatus, License, LicenseActivation,
                               LicenseStatus, LicenseType, Organization, Product)
from server.app.security import hash_password
from server.app import web_routes


PASSWORD = "VeryStrongPassword!123"


def setup_dashboard(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'dashboard.db'}",
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(web_routes, "SessionLocal", factory)
    monkeypatch.setenv("SESSION_SECRET", "test-session-secret-that-is-longer-than-32-bytes")
    with factory.begin() as session:
        session.add_all([
            AdminUser(username="root-admin", password_hash=hash_password(PASSWORD),
                      role=AdminRole.SUPER_ADMIN),
            AdminUser(username="viewer", password_hash=hash_password(PASSWORD),
                      role=AdminRole.READ_ONLY),
        ])
    return TestClient(app, base_url="https://testserver"), factory


def web_login(client, username="root-admin"):
    response = client.post("/admin/login", data={"username": username, "password": PASSWORD},
                           follow_redirects=False)
    assert response.status_code == 303
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=strict" in cookie
    page = client.get("/admin")
    assert page.status_code == 200
    match = re.search(r'name="csrf" value="([a-f0-9]+)"', page.text)
    assert match
    return page, match.group(1)


def test_dashboard_secures_mutations_and_never_exports_plaintext_key(tmp_path, monkeypatch):
    client, factory = setup_dashboard(tmp_path, monkeypatch)
    page, csrf = web_login(client)
    assert "Bảng quản trị HPNet" in page.text
    assert "Mã tự động theo tiền tố" in page.text
    assert "1 key / 1 máy" in page.text
    assert 'placeholder="Ví dụ: MAODIEN…"' in page.text
    assert 'value="trial_1day"' in page.text
    assert page.headers["Cache-Control"] == "no-store"
    assert "frame-ancestors 'none'" in page.headers["Content-Security-Policy"]

    denied = client.post("/admin/organizations", data={
        "csrf": "invalid", "organization_code": "DENIED", "organization_name": "Denied",
    })
    assert denied.status_code == 403

    assert client.post("/admin/products", data={
        "csrf": csrf, "code": "HPNET", "name": "HPNet VBDLIS",
    }, follow_redirects=False).status_code == 303
    assert client.post("/admin/organizations", data={
        "csrf": csrf, "organization_code": "UBND-TEST", "organization_name": "TEST UBND Xã",
        "province": "Hải Phòng", "district": "", "commune": "Xã kiểm thử",
    }, follow_redirects=False).status_code == 303

    with factory() as session:
        organization = session.scalar(select(Organization))
        product = session.scalar(select(Product))
    created = client.post("/admin/licenses", data={
        "csrf": csrf, "organization_id": organization.id, "product_id": product.id,
        "seats": "1", "duration_days": "7", "custom_key": "CUSTOM-COMMERCIAL-KEY",
        "device_policy": "UNLIMITED",
    })
    assert created.status_code == 200
    assert "CUSTOM-COMMERCIAL-KEY" in created.text
    assert "CUSTOM-COMMERCIAL-KEY" not in str(created.url)

    exported = client.get("/admin/export/licenses.csv")
    assert exported.status_code == 200
    assert "CUSTOM-COMMERCIAL-KEY" not in exported.text
    assert "organization" not in exported.text.splitlines()[0]
    with factory() as session:
        item = session.scalar(select(License))
        assert item.license_key_hash != "CUSTOM-COMMERCIAL-KEY"
        assert session.scalars(select(AuditLog)).all()
        license_id = item.id
    with factory.begin() as session:
        device = Device(device_id="dashboard-device", device_name="PC Dashboard")
        session.add(device)
        session.flush()
        session.add(LicenseActivation(license_id=license_id, device_id=device.id,
                                      status=DeviceStatus.ACTIVE))
        device_id = device.id

    page = client.get("/admin")
    assert "Tổ chức / khách hàng" not in page.text
    assert "Xóa vĩnh viễn" in page.text
    assert "Nhật ký quản trị gần đây" in page.text
    assert "PC Dashboard" in page.text
    assert '<code class="license-key" translate="no">CUSTOM-COMMERCIAL-KEY</code>' in page.text
    assert "Reset HWID" in page.text
    updated = client.post(f"/admin/organizations/{organization.id}", data={
        "csrf": csrf, "organization_name": "TEST UBND Xã cập nhật",
        "province": "Hải Phòng", "district": "", "commune": "Xã kiểm thử",
        "contact_name": "Hỗ trợ", "contact_phone": "0900000000",
        "contact_email": "support@example.test", "status_value": "DISABLED",
    }, follow_redirects=False)
    assert updated.status_code == 303
    blocked = client.post(f"/admin/devices/{device_id}/status", data={
        "csrf": csrf, "new_status": "BLOCKED",
    }, follow_redirects=False)
    assert blocked.status_code == 303
    with factory() as session:
        assert session.get(Organization, organization.id).status == "DISABLED"
    assert session.get(Device, device_id).status == DeviceStatus.BLOCKED

    deleted = client.post(f"/admin/licenses/{license_id}/delete", data={
        "csrf": csrf,
    }, follow_redirects=False)
    assert deleted.status_code == 303
    assert "Đã xóa vĩnh viễn key" in unquote(deleted.headers["location"])
    page = client.get("/admin")
    assert "CUSTOM-COMMERCIAL-KEY" not in page.text
    with factory() as session:
        assert session.get(License, license_id) is None
        assert any(log.action == "LICENSE_DELETED" and log.target_id == license_id
                   for log in session.scalars(select(AuditLog)))


def test_admin_can_create_multiple_generated_keys(tmp_path, monkeypatch):
    client, factory = setup_dashboard(tmp_path, monkeypatch)
    _, csrf = web_login(client)
    product = Product(code="MULTI", name="Multi product")
    with factory.begin() as session:
        session.add(product)
        session.flush()
        product_id = product.id
    response = client.post("/admin/licenses", data={
        "csrf": csrf, "product_id": product_id, "duration_days": "30",
        "key_prefix": "MAODIEN", "quantity": "3", "device_policy": "DEVICE_LOCKED",
    })
    assert response.status_code == 200
    assert response.text.count('value="MAODIEN-') == 3
    with factory() as session:
        assert session.query(License).count() == 3
        assert all(item.device_policy == DevicePolicy.DEVICE_LOCKED
                   for item in session.scalars(select(License)))


def test_admin_can_choose_unlimited_hwid_policy(tmp_path, monkeypatch):
    client, factory = setup_dashboard(tmp_path, monkeypatch)
    _, csrf = web_login(client)
    product = Product(code="POLICY", name="Policy product")
    with factory.begin() as session:
        session.add(product)
        session.flush()
        product_id = product.id
    response = client.post("/admin/licenses", data={
        "csrf": csrf, "product_id": product_id, "duration_days": "30",
        "custom_key": "CIYE-UNLIMITED", "device_policy": "UNLIMITED",
    })
    assert response.status_code == 200
    with factory() as session:
        item = session.scalar(select(License))
        assert item.device_policy == DevicePolicy.UNLIMITED
    assert "Không khóa HWID" in client.get("/admin").text


def test_read_only_dashboard_hides_controls_and_server_rejects_forged_form(tmp_path, monkeypatch):
    client, factory = setup_dashboard(tmp_path, monkeypatch)
    _, root_csrf = web_login(client)
    assert client.post("/admin/products", data={
        "csrf": root_csrf, "code": "VIEWER-KEY", "name": "Viewer key test",
    }, follow_redirects=False).status_code == 303
    with factory() as session:
        product = session.scalar(select(Product))
    assert client.post("/admin/licenses", data={
        "csrf": root_csrf, "organization_id": "", "product_id": product.id,
        "duration_days": "30", "custom_key": "CIYE-VIEWER-SECRET",
        "device_policy": "DEVICE_LOCKED",
    }).status_code == 200

    page, csrf = web_login(client, "viewer")
    assert "Tạo tổ chức" not in page.text
    assert "CIYE-VIEWER-SECRET" not in page.text
    assert "••••-CRET" in page.text
    forged = client.post("/admin/organizations", data={
        "csrf": csrf, "organization_code": "FORGED", "organization_name": "Forged",
    })
    assert forged.status_code == 403
    with factory() as session:
        assert session.scalar(select(Organization).where(
            Organization.organization_code == "FORGED")) is None


def test_web_license_creation_reports_invalid_key_storage_without_500(tmp_path, monkeypatch):
    client, factory = setup_dashboard(tmp_path, monkeypatch)
    _, csrf = web_login(client)
    product_response = client.post("/admin/products", data={
        "csrf": csrf, "code": "BAD-CIPHER", "name": "Bad cipher test",
    }, follow_redirects=False)
    assert product_response.status_code == 303
    with factory() as session:
        product = session.scalar(select(Product))
    monkeypatch.setenv("LICENSE_KEY_ENCRYPTION_KEY", "not-a-fernet-key")
    monkeypatch.delenv("PAYMENT_KEY_ENCRYPTION_KEY", raising=False)
    response = client.post("/admin/licenses", data={
        "csrf": csrf, "organization_id": "", "product_id": product.id,
        "duration_days": "30", "custom_key": "CIYE", "device_policy": "DEVICE_LOCKED",
    }, follow_redirects=False)
    assert response.status_code == 303
    assert "kh%C3%B3a%20m%C3%A3%20h%C3%B3a" in response.headers["location"]


def test_web_dashboard_reports_invalid_key_storage_without_500(tmp_path, monkeypatch):
    client, factory = setup_dashboard(tmp_path, monkeypatch)
    _, csrf = web_login(client)
    assert client.post("/admin/products", data={
        "csrf": csrf, "code": "LIST-CIPHER", "name": "List cipher test",
    }, follow_redirects=False).status_code == 303
    with factory() as session:
        product = session.scalar(select(Product))
    created = client.post("/admin/licenses", data={
        "csrf": csrf, "organization_id": "", "product_id": product.id,
        "duration_days": "30", "custom_key": "LIST-CIPHER-KEY",
        "device_policy": "UNLIMITED",
    })
    assert created.status_code == 200
    monkeypatch.setenv("LICENSE_KEY_ENCRYPTION_KEY", "not-a-fernet-key")
    monkeypatch.delenv("PAYMENT_KEY_ENCRYPTION_KEY", raising=False)
    response = client.get("/admin")
    assert response.status_code == 200
    assert "Không thể đọc license key" in response.text


def test_web_admin_sees_short_custom_key_in_full(tmp_path, monkeypatch):
    client, factory = setup_dashboard(tmp_path, monkeypatch)
    _, csrf = web_login(client)
    assert client.post("/admin/products", data={
        "csrf": csrf, "code": "SHORT-KEY", "name": "Short key test",
    }, follow_redirects=False).status_code == 303
    with factory() as session:
        product = session.scalar(select(Product))
    created = client.post("/admin/licenses", data={
        "csrf": csrf, "organization_id": "", "product_id": product.id,
        "duration_days": "30", "custom_key": "CIYE", "device_policy": "UNLIMITED",
    })
    assert created.status_code == 200
    assert 'value="CIYE"' in created.text
    dashboard = client.get("/admin")
    assert '<code class="license-key" translate="no">CIYE</code>' in dashboard.text
    assert "••••-CIYE" not in dashboard.text


def test_web_admin_can_disable_hwid_lock_for_existing_key(tmp_path, monkeypatch):
    client, factory = setup_dashboard(tmp_path, monkeypatch)
    _, csrf = web_login(client)
    assert client.post("/admin/products", data={
        "csrf": csrf, "code": "HWID", "name": "HWID policy test",
    }, follow_redirects=False).status_code == 303
    with factory() as session:
        product = session.scalar(select(Product))
    assert client.post("/admin/licenses", data={
        "csrf": csrf, "organization_id": "", "product_id": product.id,
        "duration_days": "30", "custom_key": "HWID-EXISTING",
        "device_policy": "DEVICE_LOCKED",
    }).status_code == 200
    with factory() as session:
        license_id = session.scalar(select(License.id))
    response = client.post(f"/admin/licenses/{license_id}/device-policy", data={
        "csrf": csrf, "device_policy": "UNLIMITED",
    }, follow_redirects=False)
    assert response.status_code == 303
    with factory() as session:
        item = session.get(License, license_id)
        assert item.device_policy == DevicePolicy.UNLIMITED
        assert session.scalar(select(AuditLog).where(
            AuditLog.action == "LICENSE_DEVICE_POLICY_CHANGED"))
    page = client.get("/admin")
    assert 'value="UNLIMITED" selected' in page.text


def test_web_admin_can_create_one_day_trial_key(tmp_path, monkeypatch):
    client, factory = setup_dashboard(tmp_path, monkeypatch)
    page, csrf = web_login(client)
    assert client.post("/admin/products", data={
        "csrf": csrf, "code": "TRIAL", "name": "Trial product",
    }, follow_redirects=False).status_code == 303
    with factory() as session:
        product = session.scalar(select(Product))
    before = datetime.now(timezone.utc)
    created = client.post("/admin/licenses", data={
        "csrf": csrf, "product_id": product.id, "expiration_mode": "trial_1day",
        "key_prefix": "TRIAL", "quantity": "1", "device_policy": "DEVICE_LOCKED",
    })
    assert created.status_code == 200
    assert "TRIAL-1Day-" in created.text
    with factory() as session:
        item = session.scalar(select(License).order_by(License.created_at.desc()))
        assert item is not None
        expires_at = item.expires_at.replace(tzinfo=item.expires_at.tzinfo or timezone.utc)
        assert item.license_type == LicenseType.TERM
        assert timedelta(hours=23, minutes=59) < expires_at - before < timedelta(days=1, minutes=1)


def test_web_admin_manages_exact_and_perpetual_expiration(tmp_path, monkeypatch):
    client, factory = setup_dashboard(tmp_path, monkeypatch)
    page, csrf = web_login(client)
    assert "Ngày giờ hết hạn chính xác" in page.text
    assert client.post("/admin/products", data={
        "csrf": csrf, "code": "EXPIRATION", "name": "Expiration test",
    }, follow_redirects=False).status_code == 303
    with factory() as session:
        product = session.scalar(select(Product))

    created = client.post("/admin/licenses", data={
        "csrf": csrf, "organization_id": "", "product_id": product.id,
        "seats": "1", "expiration_mode": "exact",
        "exact_expiration": "2030-01-02T00:00", "custom_key": "EXACT-WEB",
        "device_policy": "DEVICE_LOCKED",
    })
    assert created.status_code == 200
    assert "Vĩnh viễn (lifetime)" in client.get("/admin").text
    with factory() as session:
        item = session.scalar(select(License).where(License.license_key_hint.endswith("-WEB")))
        license_id = item.id
        assert item.expires_at.replace(tzinfo=item.expires_at.tzinfo or timezone.utc) == \
            datetime(2030, 1, 1, 17, 0, tzinfo=timezone.utc)

    renewed = client.post(f"/admin/licenses/{license_id}/renew", data={
        "csrf": csrf, "renewal_mode": "exact", "exact_expiration": "2031-02-03T04:05",
    }, follow_redirects=False)
    assert renewed.status_code == 303
    with factory() as session:
        item = session.get(License, license_id)
        assert item.expires_at.replace(tzinfo=item.expires_at.tzinfo or timezone.utc) == \
            datetime(2031, 2, 2, 21, 5, tzinfo=timezone.utc)

    permanent = client.post(f"/admin/licenses/{license_id}/renew", data={
        "csrf": csrf, "renewal_mode": "perpetual",
    }, follow_redirects=False)
    assert permanent.status_code == 303
    with factory() as session:
        item = session.get(License, license_id)
        assert item.license_type == "PERPETUAL"
    assert item.expires_at is None

    back_to_term = client.post(f"/admin/licenses/{license_id}/renew", data={
        "csrf": csrf, "renewal_mode": "days", "days": "45",
    }, follow_redirects=False)
    assert back_to_term.status_code == 303
    with factory() as session:
        item = session.get(License, license_id)
        assert item.license_type == "TERM"
        assert item.expires_at is not None


def test_web_duplicate_key_returns_admin_message_instead_of_500(tmp_path, monkeypatch):
    client, factory = setup_dashboard(tmp_path, monkeypatch)
    _, csrf = web_login(client)
    assert client.post("/admin/products", data={
        "csrf": csrf, "code": "DUPLICATE", "name": "Duplicate test",
    }, follow_redirects=False).status_code == 303
    with factory() as session:
        product = session.scalar(select(Product))
    payload = {
        "csrf": csrf, "organization_id": "", "product_id": product.id,
        "duration_days": "30", "custom_key": "CIYE", "device_policy": "UNLIMITED",
    }
    first = client.post("/admin/licenses", data=payload, follow_redirects=False)
    assert first.status_code == 200
    second = client.post("/admin/licenses", data=payload, follow_redirects=False)
    assert second.status_code == 303
    assert "key%20%C4%91%C3%A3%20t%E1%BB%93n%20t%E1%BA%A1i" in second.headers["location"]


def test_dashboard_paginates_all_license_keys(tmp_path, monkeypatch):
    client, factory = setup_dashboard(tmp_path, monkeypatch)
    now = datetime.now(timezone.utc)
    with factory.begin() as session:
        organization = Organization(organization_code="PAGING", organization_name="Paging test")
        product = Product(code="PAGING-PRODUCT", name="Paging product")
        session.add_all([organization, product])
        session.flush()
        for index in range(101):
            session.add(License(
                license_key_hash=f"{index + 1:064x}", license_key_hint=f"••••-{index + 1:04d}",
                organization_id=organization.id, product_id=product.id,
                license_type=LicenseType.TERM, status=LicenseStatus.ACTIVE,
                starts_at=now, expires_at=now + timedelta(days=30), seat_limit=1,
                device_policy=DevicePolicy.DEVICE_LOCKED,
            ))
    web_login(client)
    first = client.get("/admin")
    assert first.status_code == 200
    assert "Hiển thị 1–100 / 101 mã" in first.text
    assert "Trang 1 / 2" in first.text
    second = client.get("/admin?page=2")
    assert second.status_code == 200
    assert "Hiển thị 101–101 / 101 mã" in second.text
    assert "Trang 2 / 2" in second.text


def test_update_checks_are_not_counted_as_failures(tmp_path, monkeypatch):
    client, factory = setup_dashboard(tmp_path, monkeypatch)
    with factory.begin() as session:
        session.add(DeviceUpdateStatus(device_id="device-check", result="CHECK"))
    page, _ = web_login(client)
    assert re.search(r"Lỗi cập nhật</span><div class=\"metric\">0</div>", page.text)
    with factory.begin() as session:
        session.get(DeviceUpdateStatus, "device-check").result = "FAILED_DOWNLOAD"
    page = client.get("/admin")
    assert re.search(r"Lỗi cập nhật</span><div class=\"metric bad\">1</div>", page.text)
