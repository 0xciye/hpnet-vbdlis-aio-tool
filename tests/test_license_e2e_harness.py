from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_production_license_harness_covers_customer_scenario_without_printing_key():
    script = (ROOT / "tools/run_license_e2e.py").read_text(encoding="utf-8")
    for requirement in (
        'used != [1, 2, 3]', '"SEAT_LIMIT_REACHED"', 'api/v1/license/deactivate',
        'offline_status.source != "OFFLINE"', 'report_update_status("CHECK"',
        'launcher.ensure_license()', '"launcher_gate": "SUCCESS"',
        '"license_key": "REDACTED"', "HPNET_E2E_LICENSE_KEY",
    ):
        assert requirement in script
    assert 'print(license_key)' not in script


def test_production_fixture_is_disposable_audited_and_redacts_key():
    script = (ROOT / "server/ops/license_e2e_fixture.py").read_text(encoding="utf-8")
    for requirement in (
        'seats=3', 'timedelta(days=7)', 'offline_grace_seconds=72 * 3600',
        'days=30', 'LicenseStatus.SUSPENDED', 'LicenseStatus.ACTIVE',
        'LicenseStatus.REVOKED', 'LicenseType.PERPETUAL', '"license_key": "REDACTED"',
    ):
        assert requirement in script
    assert "sys.stdin.readline()" in script
    assert 'print(key)' not in script
