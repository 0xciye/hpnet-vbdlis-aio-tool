from datetime import datetime, timedelta, timezone
import time

import pytest
from PySide6.QtWidgets import QApplication

from license_client import LicenseStatus
from license_ui import LicenseDialog, remaining_text


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication(["license-ui-test", "-platform", "offscreen"])


def test_remaining_time_is_human_readable():
    now = datetime(2026, 9, 21, 10, tzinfo=timezone.utc)
    assert remaining_text(None, now=now) == "Vĩnh viễn"
    assert remaining_text((now + timedelta(days=6, hours=14)).isoformat(), now=now) == "6 ngày 14 giờ"
    assert remaining_text((now + timedelta(hours=14, minutes=25)).isoformat(), now=now) == "14 giờ 25 phút"
    assert remaining_text((now + timedelta(minutes=35)).isoformat(), now=now) == "35 phút"
    assert remaining_text((now - timedelta(seconds=1)).isoformat(), now=now) == "Đã hết hạn"


def test_dialog_activates_in_worker_and_never_echoes_stored_key(app):
    now = datetime.now(timezone.utc)
    status = LicenseStatus(True, "ONLINE", {
        "organization_name": "TEST UBND Xã", "license_expiration": None,
        "seat_used": 2, "seat_limit": 3, "device_id": "d" * 64,
        "issued_at": now.isoformat(),
    }, "••••-TEST")

    class Client:
        def activate(self, key):
            assert key == "NEW-KEY"
            return status

    dialog = LicenseDialog(Client())
    emitted = []
    dialog.activated.connect(emitted.append)
    dialog.key.setText("NEW-KEY")
    dialog.activate()
    deadline = time.monotonic() + 3
    while not emitted and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert emitted == [status]
    assert dialog.key.text() == ""
    assert dialog.values["organization"].text() == "TEST UBND Xã"
    assert dialog.values["expiration"].text() == "Vĩnh viễn"
    assert dialog.values["seats"].text() == "2 / 3"
    dialog.close()
