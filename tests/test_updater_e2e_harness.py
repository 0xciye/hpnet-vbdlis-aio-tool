from pathlib import Path


def test_packaged_updater_e2e_harness_covers_real_health_and_rollback():
    script = (Path(__file__).parents[1] / "tools/run_updater_e2e.py").read_text(encoding="utf-8")
    assert "install_staged_update" in script
    assert "health_check=" not in script
    assert "launcher_help" in script
    assert "ROLLBACK_TRIGGERED" in script and "ROLLED_BACK" in script
    assert "Ứng Dụng HPNet" in script
    assert "ExclusiveWindowsFile" in script
    assert "UpdateErrorCode.FILE_LOCKED" in script
    assert '"retry_after_unlock": TransactionState.SUCCESS.value' in script
    assert '"frozen_bootstrapper": TransactionState.SUCCESS.value' in script
    assert "HPNET_UPDATER_HEADLESS" in script and "--skip-launch" in script
