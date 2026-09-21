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
