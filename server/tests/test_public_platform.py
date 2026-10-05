import base64
import hashlib
import re
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from server.app import public_routes, web_routes
from server.app.database import Base, session_dependency
from server.app.main import app
from server.app.models import (AdminRole, AdminUser, PaymentPlan, Product, SupportSetting,
                               UpdateRelease)
from server.app.security import hash_password


PASSWORD = "VeryStrongPassword!123"
ROOT = Path(__file__).resolve().parents[2]


def test_release_base_url_is_not_forced_to_the_marketing_domain():
    compose = (ROOT / "server" / "compose.yaml").read_text(encoding="utf-8")
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "PUBLIC_BASE_URL: ${PUBLIC_BASE_URL}" in compose
    assert "PUBLIC_BASE_URL=https://license.example.com" in example


def test_release_volume_is_prepared_before_api_drops_root_privileges():
    dockerfile = (ROOT / "server" / "Dockerfile").read_text(encoding="utf-8")
    entrypoint = (ROOT / "server" / "entrypoint.sh").read_text(encoding="utf-8")
    assert "USER hpnet" not in dockerfile
    assert 'chown -R hpnet:hpnet "$release_dir"' in entrypoint
    assert "setpriv --reuid=hpnet --regid=hpnet --init-groups" in entrypoint
    assert entrypoint.index("setpriv --reuid=hpnet") < entrypoint.index("python -m alembic")


def test_backup_waits_for_api_migrations_to_finish():
    compose = (ROOT / "server" / "compose.yaml").read_text(encoding="utf-8")
    backup = compose.split("  backup:", 1)[1]
    assert "depends_on:\n      api:\n        condition: service_healthy" in backup


def test_api_has_outbound_network_without_exposing_database():
    compose = (ROOT / "server" / "compose.yaml").read_text(encoding="utf-8")
    api = compose.split("  api:", 1)[1].split("  caddy:", 1)[0]
    assert "networks: [private, egress]" in api
    assert "  private:\n    internal: true" in compose
    assert "  egress:\n" in compose


def test_proxy_does_not_log_sensitive_query_strings():
    caddy = (ROOT / "server" / "Caddyfile").read_text(encoding="utf-8")
    observability = (ROOT / "server" / "app" / "observability.py").read_text(encoding="utf-8")
    assert "log {" not in caddy
    assert "path=request.url.path" in observability
    assert "query_params" not in observability


def setup_platform(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'platform.db'}",
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(web_routes, "SessionLocal", factory)
    monkeypatch.setattr(public_routes, "SessionLocal", factory)
    monkeypatch.setenv("SESSION_SECRET", "test-session-secret-that-is-longer-than-32-bytes")
    monkeypatch.setenv("RELEASE_STORAGE_DIR", str(tmp_path / "release-files"))
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://testserver")
    update_private = Ed25519PrivateKey.generate()
    raw = update_private.private_bytes(serialization.Encoding.Raw,
                                       serialization.PrivateFormat.Raw,
                                       serialization.NoEncryption())
    monkeypatch.setenv("UPDATE_SIGNING_PRIVATE_KEY_B64", base64.b64encode(raw).decode())

    def override():
        with factory() as session:
            yield session

    app.dependency_overrides[session_dependency] = override
    with factory.begin() as session:
        session.add(AdminUser(username="root-admin", password_hash=hash_password(PASSWORD),
                              role=AdminRole.SUPER_ADMIN))
        session.add(Product(code="HPNET-VBDLIS", name="HPNet VBDLIS"))
    return TestClient(app, base_url="https://testserver"), factory


def login(client):
    response = client.post("/admin/login", data={"username": "root-admin", "password": PASSWORD},
                           follow_redirects=False)
    assert response.status_code == 303
    page = client.get("/admin/releases")
    return re.search(r'name="csrf" value="([a-f0-9]+)"', page.text).group(1)


def test_release_publish_drives_website_download_manifest_and_changelog(tmp_path, monkeypatch):
    client, factory = setup_platform(tmp_path, monkeypatch)
    assert client.get("/").status_code == 200
    home = client.get("/").text
    assert "Biến dữ liệu rời rạc thành hồ sơ hoàn chỉnh" in home
    assert 'href="/pricing"' in home
    assert "/auth/google" not in home and 'href="/buy"' not in home
    assert 'href="/download"' in home
    assert 'href="/support"' in home
    assert "/admin/login" not in home
    assert client.get("/download/latest").status_code == 404
    csrf = login(client)
    with factory() as session:
        product = session.scalar(select(Product))
    exe = b"MZ" + b"installer" * 20
    package = b"PK" + b"update" * 30
    created = client.post("/admin/releases", data={
        "csrf": csrf, "product_id": product.id, "version": "1.5.0",
        "channel": "stable", "minimum_supported_version": "1.3.0",
        "minimum_launcher_version": "1.2.0", "release_notes": "Sửa lỗi.\nDễ sử dụng hơn.",
        "action": "publish",
    }, files={
        "installer": ("HPNet-Setup-1.5.0-x64.exe", exe, "application/octet-stream"),
        "update_package": ("HPNet-Update-1.5.0.zip", package, "application/zip"),
    }, follow_redirects=False)
    assert created.status_code == 303
    with factory() as session:
        release = session.scalar(select(UpdateRelease))
        assert release.status == "PUBLISHED"
        assert release.installer_sha256 == hashlib.sha256(exe).hexdigest()
        assert release.sha256 == hashlib.sha256(package).hexdigest()
        release_id = release.id

    latest = client.get("/download/latest", follow_redirects=False)
    assert latest.status_code == 307
    assert latest.headers["location"] == f"/releases/{release_id}/installer"
    downloaded = client.get(latest.headers["location"])
    assert downloaded.content == exe
    assert "HPNet-Setup-1.5.0-x64.exe" in downloaded.headers["content-disposition"]
    assert "Phiên bản 1.5.0" in client.get("/download").text
    assert "Sửa lỗi" in client.get("/changelog").text
    manifest = client.get("/api/v1/updates/HPNET-VBDLIS/stable/manifest")
    assert manifest.status_code == 200
    assert manifest.json()["version"] == "1.5.0"
    assert manifest.json()["package_url"].endswith(f"/releases/{release_id}/update")
    version_route = client.get("/releases/by-version/HPNET-VBDLIS/stable/1.5.0/update")
    assert version_route.status_code == 200
    assert version_route.content == package
    app.dependency_overrides.clear()


def test_internal_release_does_not_replace_stable_product_versions(tmp_path, monkeypatch):
    client, factory = setup_platform(tmp_path, monkeypatch)
    csrf = login(client)
    with factory.begin() as session:
        product = session.scalar(select(Product))
        product.latest_version = "1.4.0"
        product.minimum_supported_version = "1.2.0"
        product.minimum_launcher_version = "1.1.0"
        product_id = product.id
    response = client.post("/admin/releases", data={
        "csrf": csrf, "product_id": product_id, "version": "1.5.0-preview.1",
        "channel": "internal", "minimum_supported_version": "1.3.0",
        "minimum_launcher_version": "1.2.0", "action": "publish",
    }, files={
        "installer": ("HPNet-Setup.exe", b"MZinternal", "application/octet-stream"),
        "update_package": ("HPNet-Update.zip", b"PKinternal", "application/zip"),
    }, follow_redirects=False)
    assert response.status_code == 303
    with factory() as session:
        product = session.get(Product, product_id)
        assert (product.latest_version, product.minimum_supported_version,
                product.minimum_launcher_version) == ("1.4.0", "1.2.0", "1.1.0")
    assert client.get("/api/v1/updates/HPNET-VBDLIS/stable/manifest").status_code == 404
    assert client.get("/api/v1/updates/HPNET-VBDLIS/internal/manifest").status_code == 200
    assert "1.5.0-preview.1" not in client.get("/download").text
    app.dependency_overrides.clear()


def test_release_storage_error_is_reported_without_server_error(tmp_path, monkeypatch):
    client, factory = setup_platform(tmp_path, monkeypatch)
    csrf = login(client)
    with factory() as session:
        product_id = session.scalar(select(Product)).id

    def storage_denied(*_args, **_kwargs):
        raise PermissionError("release storage is not writable")

    monkeypatch.setattr(web_routes, "save_upload", storage_denied)
    response = client.post("/admin/releases", data={
        "csrf": csrf, "product_id": product_id, "version": "1.5.1",
        "channel": "internal", "minimum_supported_version": "1.3.0",
        "minimum_launcher_version": "1.2.0", "action": "draft",
    }, files={"installer": ("setup.exe", b"MZtest", "application/octet-stream")},
       follow_redirects=False)
    assert response.status_code == 303
    assert "release%20storage%20is%20not%20writable" in response.headers["location"]
    app.dependency_overrides.clear()


def test_support_stays_empty_until_admin_explicitly_publishes_channel(tmp_path, monkeypatch):
    client, factory = setup_platform(tmp_path, monkeypatch)
    page = client.get("/support")
    assert "Thông tin liên hệ chưa được công khai" in page.text
    assert "0900000000" not in page.text
    csrf = login(client)
    updated = client.post("/admin/settings/support", data={
        "csrf": csrf, "display_name": "Người hỗ trợ kiểm thử",
        "phone": "0900000000", "zalo": "", "email": "", "facebook": "",
        "support_hours": "", "preferred_channel": "phone", "show_phone": "true",
    }, follow_redirects=False)
    assert updated.status_code == 303
    page = client.get("/support")
    assert "0900000000" in page.text
    assert "Kênh ưu tiên" in page.text
    with factory() as session:
        setting = session.scalar(select(SupportSetting))
        assert setting.show_phone and not setting.show_email
    app.dependency_overrides.clear()


def test_public_support_uses_configured_zalo_contact(tmp_path, monkeypatch):
    client, _ = setup_platform(tmp_path, monkeypatch)
    csrf = login(client)
    updated = client.post("/admin/settings/support", data={
        "csrf": csrf, "display_name": "Người hỗ trợ", "phone": "0901234567",
        "zalo": "https://zalo.me/0901234567", "email": "", "facebook": "",
        "support_hours": "", "preferred_channel": "zalo", "show_phone": "true",
        "show_zalo": "true",
    }, follow_redirects=False)
    assert updated.status_code == 303
    page = client.get("/support")
    assert "0901234567" in page.text
    assert "0325616882" not in page.text
    app.dependency_overrides.clear()


def test_pricing_page_lists_plans_and_seller_contact(tmp_path, monkeypatch):
    client, factory = setup_platform(tmp_path, monkeypatch)
    with factory.begin() as session:
        product = session.scalar(select(Product).where(Product.code == "HPNET-VBDLIS"))
        session.add(PaymentPlan(product_id=product.id, code="MONTH", name="Gói 1 tháng",
                                amount=2_000_000, duration_days=30, active=True))
    csrf = login(client)
    client.post("/admin/settings/support", data={
        "csrf": csrf, "display_name": "Người bán", "phone": "0901234567",
        "zalo": "https://zalo.me/0901234567", "email": "", "facebook": "",
        "support_hours": "", "preferred_channel": "zalo", "show_phone": "true",
        "show_zalo": "true",
    }, follow_redirects=False)
    page = client.get("/pricing")
    assert page.status_code == 200
    assert "2.000.000 đ" in page.text
    assert 'href="/pricing#contact"' in page.text
    assert 'id="contact"' in page.text and "https://zalo.me/0901234567" in page.text
    assert "QR" not in page.text and "Google" not in page.text
    legacy = client.get("/buy", follow_redirects=False)
    assert legacy.status_code == 301 and legacy.headers["location"] == "/pricing"
    app.dependency_overrides.clear()


def test_checkout_and_customer_account_routes_are_gone(tmp_path, monkeypatch):
    client, _ = setup_platform(tmp_path, monkeypatch)
    for path in ("/account", "/auth/google/start", "/pay/token", "/admin/referrals"):
        assert client.get(path, follow_redirects=False).status_code == 404, path
    assert client.post("/api/v1/payments/sepay/webhook", json={}).status_code == 404
    app.dependency_overrides.clear()


def test_admin_edits_public_prices(tmp_path, monkeypatch):
    client, factory = setup_platform(tmp_path, monkeypatch)
    csrf = login(client)
    assert client.get("/admin/payments", follow_redirects=False).headers["location"] == "/admin/pricing"
    page = client.get("/admin/pricing")
    assert page.status_code == 200 and 'action="/admin/pricing"' in page.text
    with factory() as session:
        product_id = session.scalar(select(Product.id).where(Product.code == "HPNET-VBDLIS"))
    saved = client.post("/admin/pricing", data={
        "csrf": csrf, "product_id": product_id, "month_amount": "1800000",
        "month_2_amount": "3400000", "month_3_amount": "",
    }, follow_redirects=False)
    assert saved.status_code == 303
    with factory() as session:
        plans = {plan.code: plan for plan in session.scalars(select(PaymentPlan))}
    assert plans["MONTH"].amount == 1_800_000 and plans["MONTH"].active
    assert plans["MONTH_2"].amount == 3_400_000 and plans["MONTH_2"].active
    assert not plans["MONTH_3"].active
    public = client.get("/pricing").text
    assert "1.800.000 đ" in public and "3.400.000 đ" in public
    app.dependency_overrides.clear()
