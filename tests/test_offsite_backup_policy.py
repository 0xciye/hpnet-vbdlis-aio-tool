from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_offsite_backup_export_validates_dump_and_limits_cleanup_target():
    script = (ROOT / "server/ops/export_backup.sh").read_text(encoding="utf-8")
    assert "pg_restore --list" in script
    assert "sha256sum" in script and "chmod 0600" in script
    assert 'rm -f -- "/tmp/offsite-$name"' in script
    assert "valid_name" in script


def test_windows_pull_encrypts_verifies_and_retains_without_plaintext():
    script = (ROOT / "server/ops/pull_verified_backup.ps1").read_text(encoding="utf-8-sig")
    assert script.isascii()  # Windows PowerShell 5.1 treats UTF-8 without BOM as ANSI.
    for requirement in (
        "ProtectedData", "DataProtectionScope]::CurrentUser", "AES-256-CBC+HMAC-SHA256",
        "HMACSHA256", "Get-FileHash", "Unprotect-Backup $partial", "OFFSITE_BACKUP_PASS",
        "Remove-OldSnapshots $daily 7", "weekly') 4", "monthly') 3",
    ):
        assert requirement in script
    assert "OFFSITE_RESTORE_PASS" in script
    assert "password" not in script.casefold()
