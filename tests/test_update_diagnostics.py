import json
import ssl
from pathlib import Path
from urllib.error import HTTPError
from zipfile import ZipFile

from update_diagnostics import (
    UpdateErrorCode,
    UpdaterDiagnostics,
    classify_update_error,
    create_diagnostic_bundle,
    safe_url,
)


def test_safe_url_removes_credentials_query_and_fragment():
    assert safe_url("https://user:pass@example.test:8443/update.zip?token=secret#x") == (
        "https://example.test:8443/update.zip"
    )


def test_structured_log_is_per_day_and_redacts_sensitive_fields(tmp_path):
    diagnostics = UpdaterDiagnostics("run-1", tmp_path)
    diagnostics.event(
        "request_start",
        url="https://example.test/manifest.json?token=secret",
        license_key="CUSTOM-LICENSE",
        nested={"password": "do-not-log"},
    )
    payload = json.loads(diagnostics.log_path.read_text(encoding="utf-8"))
    assert diagnostics.log_path.name.startswith("updater-")
    assert payload["run_id"] == "run-1"
    assert payload["url"] == "https://example.test/manifest.json"
    assert payload["license_key"] == "<redacted>"
    assert payload["nested"]["password"] == "<redacted>"
    assert "secret" not in diagnostics.log_path.read_text(encoding="utf-8")


def test_error_classifier_produces_stable_support_codes():
    assert classify_update_error(TimeoutError("slow"), phase="download").code == UpdateErrorCode.TIMEOUT
    assert classify_update_error(PermissionError("denied"), phase="replace").code == UpdateErrorCode.PERMISSION_DENIED
    assert classify_update_error(ssl.SSLError("certificate"), phase="manifest").code == UpdateErrorCode.TLS_ERROR
    proxy = HTTPError("https://example.test", 407, "proxy", {}, None)
    assert classify_update_error(proxy, phase="manifest").code == UpdateErrorCode.PROXY_ERROR
    assert classify_update_error(ValueError("Mã SHA-256 không khớp"), phase="download").code == UpdateErrorCode.CHECKSUM_MISMATCH
    assert "Mã lỗi: UPDATE_TIMEOUT" in str(classify_update_error(TimeoutError("slow"), phase="download"))
    locked = PermissionError("The process cannot access the file because it is being used by another process")
    locked.winerror = 32
    assert classify_update_error(locked, phase="replace").code == UpdateErrorCode.FILE_LOCKED


def test_support_bundle_contains_only_diagnostic_log_and_state_folders(tmp_path):
    diagnostics = UpdaterDiagnostics("bundle-run", tmp_path)
    diagnostics.event("started")
    state = tmp_path / "state"
    state.mkdir()
    (state / "transaction.json").write_text('{"state":"FAILED","token":"secret"}', encoding="utf-8")
    (tmp_path / "private-user-file.txt").write_text("never include", encoding="utf-8")

    bundle = create_diagnostic_bundle(tmp_path / "bundle.zip", base_dir=tmp_path)
    with ZipFile(bundle) as archive:
        names = set(archive.namelist())
        state_payload = archive.read("state/transaction.json").decode("utf-8")
    assert "system.json" in names
    assert f"logs/{diagnostics.log_path.name}" in names
    assert "state/transaction.json" in names
    assert "private-user-file.txt" not in names
    assert "secret" not in state_payload
