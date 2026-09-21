from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_release_e2e_is_internal_redacted_and_always_cleans_up():
    harness = (ROOT / "tools" / "run_release_e2e.py").read_text(encoding="utf-8")
    fixture = (ROOT / "server" / "ops" / "release_e2e_fixture.py").read_text(encoding="utf-8")
    for requirement in ('"channel": "internal"', 'finally:', 'fixture(ssh_key, "cleanup"',
                        '"temporary_admin": "REMOVED"', 'input=json.dumps'):
        assert requirement in harness
    assert 'print(password)' not in harness
    assert 'username": "REDACTED"' in fixture
    assert 'Refusing non-E2E username.' in fixture


def test_network_update_e2e_covers_signed_download_staging_install_and_rollback():
    harness = (ROOT / "tools" / "run_network_update_e2e.py").read_text(encoding="utf-8")
    for requirement in ("_check_signed_manifest", "download_update", "sha256(archive)",
                        '"manifest_signature": "VALID"', '"staging": "SUCCESS"',
                        'install["failed_health_check"]', 'install["locked_file"]',
                        'install["frozen_bootstrapper"]', '"--channel"',
                        'channel: str = "internal"'):
        assert requirement in harness
