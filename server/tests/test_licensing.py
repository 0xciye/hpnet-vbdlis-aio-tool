import base64
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from server.app.database import Base
from server.app.leases import LeaseSigner, verify_lease
from server.app.licensing import (LicenseErrorCode, LicenseServiceError,
                                  activate_license, default_license_prefix, deactivate_device,
                                  generate_license_key, generate_product_license_key,
                                  license_key_hash,
                                  mask_license_key)
from server.app.models import (DevicePolicy, License, LicenseStatus, LicenseType, Organization,
                               Product)


@pytest.fixture
def database(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'licenses.db'}",
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as session:
        yield session


@pytest.fixture
def signer():
    private = Ed25519PrivateKey.generate()
    raw = private.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                serialization.NoEncryption())
    return LeaseSigner(base64.b64encode(raw).decode())


def seed_license(session, *, seats=3, license_type=LicenseType.TERM,
                 expires_at=None, status=LicenseStatus.ACTIVE,
                 device_policy=DevicePolicy.SEAT_LIMITED, product_code="HPNET-VBDLIS"):
    sequence = session.scalar(select(func.count()).select_from(Organization)) or 0
    organization = Organization(organization_code=f"TEST-XA-{sequence}", organization_name="TEST UBND Xã")
    product = session.scalar(select(Product).where(Product.code == product_code))
    if not product:
        product = Product(code=product_code, name=product_code,
                          minimum_supported_version="1.0.0", minimum_launcher_version="1.0.0")
    key = f"HPNET-TEST-{sequence}-7DAY-3SEAT"
    license = License(
        license_key_hash=license_key_hash(key), license_key_hint=mask_license_key(key),
        organization=organization, product=product, status=status,
        license_type=license_type, starts_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        expires_at=expires_at or datetime.now(timezone.utc) + timedelta(days=7),
        seat_limit=seats, offline_grace_seconds=72 * 3600,
        device_policy=device_policy,
    )
    session.add(license)
    session.commit()
    return license, key


def activate(session, signer, key, device):
    return activate_license(
        session, signer, key=key, product_code="HPNET-VBDLIS",
        device_identifier=(device * 64)[:64],
        device_name=device, os_version="Windows 11", architecture="AMD64",
        app_version="1.0.0", launcher_version="1.0.0",
    )


def test_three_seats_reject_fourth_then_allow_transfer(database, signer):
    license, key = seed_license(database, seats=3)
    for device in "123":
        response = activate(database, signer, key, device)
        database.commit()
        assert response["claims"]["seat_used"] == int(device)

    with pytest.raises(LicenseServiceError) as caught:
        activate(database, signer, key, "4")
    assert caught.value.code == LicenseErrorCode.SEAT_LIMIT_REACHED
    database.rollback()

    assert deactivate_device(database, license_id=license.id, device_identifier="2" * 64)
    database.commit()
    response = activate(database, signer, key, "4")
    database.commit()
    assert response["claims"]["seat_used"] == 3


def test_signed_offline_lease_verifies_and_tampering_fails(database, signer):
    _, key = seed_license(database)
    response = activate(database, signer, key, "A")
    claims = verify_lease(response["lease"], signer.public_key_base64())
    assert claims["customer_name"] == "Cá nhân"
    assert claims["expires_at"] < claims["license_expiration"]
    payload, signature = response["lease"].split(".")
    with pytest.raises(ValueError, match="chữ ký"):
        verify_lease(payload[:-1] + ("A" if payload[-1] != "A" else "B") + "." + signature,
                     signer.public_key_base64())


def test_perpetual_license_has_no_fake_expiration_but_short_lease(database, signer):
    license, key = seed_license(database, license_type=LicenseType.PERPETUAL)
    license.expires_at = None
    database.commit()
    claims = activate(database, signer, key, "P")["claims"]
    assert claims["license_expiration"] is None
    assert datetime.fromisoformat(claims["expires_at"]) <= datetime.now(timezone.utc) + timedelta(hours=73)


def test_expired_suspended_and_revoked_licenses_are_rejected(database, signer):
    for index, (status, expiration, expected) in enumerate((
        (LicenseStatus.ACTIVE, datetime.now(timezone.utc) - timedelta(seconds=1), LicenseErrorCode.EXPIRED),
        (LicenseStatus.SUSPENDED, None, LicenseErrorCode.SUSPENDED),
        (LicenseStatus.REVOKED, None, LicenseErrorCode.REVOKED),
    )):
        license, key = seed_license(database, status=status, expires_at=expiration)
        with pytest.raises(LicenseServiceError) as caught:
            activate(database, signer, key, chr(65 + index))
        assert caught.value.code == expected
        database.rollback()


def test_generated_keys_use_unambiguous_secure_format():
    keys = {generate_license_key("APP") for _ in range(1000)}
    assert len(keys) == 1000
    assert all(key.startswith("APP-") and not set(key) & set("OIL01") for key in keys)
    assert all(len(key.removeprefix("APP-")) == 9 for key in keys)


def test_default_key_prefixes_follow_product():
    assert default_license_prefix("HPNET") == "HPN"
    assert default_license_prefix("VBDLIS") == "VBDL"
    assert default_license_prefix("HPNET-VBDLIS") == "HPNET"


def test_product_key_includes_term_and_two_random_groups():
    key = generate_product_license_key("HPN", duration_days=30)
    parts = key.split("-")
    assert parts[0:2] == ["HPN", "1Month"]
    assert [len(part) for part in parts[2:]] == [4, 4]
    assert generate_product_license_key("HPNET", perpetual=True).split("-")[1] == "LFT"


def test_device_locked_key_rejects_another_machine_until_reset(database, signer):
    license, key = seed_license(database, seats=1, device_policy=DevicePolicy.DEVICE_LOCKED)
    activate(database, signer, key, "A")
    database.commit()
    with pytest.raises(LicenseServiceError) as caught:
        activate(database, signer, key, "B")
    assert caught.value.code == LicenseErrorCode.DEVICE_MISMATCH
    database.rollback()
    assert deactivate_device(database, license_id=license.id, device_identifier="A" * 64)
    database.commit()
    assert activate(database, signer, key, "B")["claims"]["device_policy"] == "DEVICE_LOCKED"


def test_unlimited_key_tracks_but_does_not_limit_devices(database, signer):
    _, key = seed_license(database, seats=1, device_policy=DevicePolicy.UNLIMITED)
    for device in "ABCD":
        claims = activate(database, signer, key, device)["claims"]
        database.commit()
    assert claims["seat_used"] == 4
    assert claims["device_policy"] == "UNLIMITED"


def test_standalone_product_lease_restricts_tool_features(database, signer):
    _, key = seed_license(database, seats=1, device_policy=DevicePolicy.DEVICE_LOCKED,
                          product_code="HPNET")
    claims = activate_license(
        database, signer, key=key, product_code="HPNET-VBDLIS",
        device_identifier="standalone-hpnet", device_name="PC",
        os_version="Windows", architecture="AMD64", app_version="1.0.0",
        launcher_version="1.0.0",
    )["claims"]
    assert claims["licensed_product"] == "HPNET"
    assert claims["features"] == {"prepare": False, "hpnet": True}
    database.commit()
    with pytest.raises(LicenseServiceError) as caught:
        activate_license(
            database, signer, key=key, product_code="VBDLIS",
            device_identifier="standalone-hpnet", device_name="PC",
            os_version="Windows", architecture="AMD64", app_version="1.0.0",
            launcher_version="1.0.0",
        )
    assert caught.value.code == LicenseErrorCode.PRODUCT_MISMATCH


def test_term_clock_starts_only_on_first_launcher_activation(database, signer):
    license, key = seed_license(database, seats=1, expires_at=datetime.now(timezone.utc) - timedelta(days=2),
                                 device_policy=DevicePolicy.DEVICE_LOCKED)
    license.duration_days = 30
    license.activated_at = None
    database.commit()

    first_now = datetime.now(timezone.utc)
    first = activate_license(
        database, signer, key=key, product_code="HPNET-VBDLIS", device_identifier="deferred-a",
        device_name="PC", os_version="Windows", architecture="AMD64", app_version="1.0.0",
        launcher_version="1.0.0", now=first_now,
    )
    database.commit()
    assert first["claims"]["license_expiration"] == (first_now + timedelta(days=30)).isoformat()
    expiration = license.expires_at

    second = activate_license(
        database, signer, key=key, product_code="HPNET-VBDLIS", device_identifier="deferred-a",
        device_name="PC", os_version="Windows", architecture="AMD64", app_version="1.0.0",
        launcher_version="1.0.0", now=first_now + timedelta(days=1),
    )
    assert second["claims"]["license_expiration"] == expiration.isoformat()
