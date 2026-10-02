import json
import os
from pathlib import Path

import pytest
from unittest.mock import patch

import updater_bootstrapper
from update_diagnostics import UpdateErrorCode, UpdaterError
from updater_bootstrapper import (
    EXE_NAME,
    TransactionState,
    UpdateLock,
    UpdateTransaction,
    can_write_directory,
    install_staged_update,
    recover_incomplete_transaction,
)


def app(path: Path, version: str, marker: str) -> Path:
    (path / "_internal").mkdir(parents=True)
    (path / EXE_NAME).write_bytes(b"exe")
    (path / "marker.txt").write_text(marker, encoding="ascii")
    (path / "_internal/build_info.json").write_text(
        json.dumps({"version": version, "repository": "0xciye/hpnet-vbdlis-aio-tool"}),
        encoding="utf-8",
    )
    return path


def test_transaction_installs_validated_copy_and_retains_working_backup(tmp_path):
    current = app(tmp_path / "install" / "app", "v1.0.0", "old")
    staged = app(tmp_path / "download" / "app", "v1.1.0", "new")
    state = tmp_path / "state/transaction.json"

    transaction = install_staged_update(
        current, staged, "v1.1.0", current_version="v1.0.0", state_path=state,
        health_check=lambda *_: True,
    )

    assert transaction.state == TransactionState.SUCCESS
    assert (current / "marker.txt").read_text() == "new"
    assert (Path(transaction.backup_path) / "marker.txt").read_text() == "old"
    assert UpdateTransaction.load(state).state == TransactionState.SUCCESS


def test_failed_health_check_rolls_back_previous_version(tmp_path):
    current = app(tmp_path / "install" / "app", "v1.0.0", "old")
    staged = app(tmp_path / "download" / "app", "v1.1.0", "new")
    state = tmp_path / "state/transaction.json"

    with pytest.raises(UpdaterError) as caught:
        install_staged_update(current, staged, "v1.1.0", state_path=state,
                              health_check=lambda *_: False)

    assert caught.value.code == UpdateErrorCode.ROLLBACK_TRIGGERED
    assert (current / "marker.txt").read_text() == "old"
    assert UpdateTransaction.load(state).state == TransactionState.ROLLED_BACK


def test_move_failure_after_backup_restores_previous_version(tmp_path):
    current = app(tmp_path / "Cài đặt có dấu" / "Ứng Dụng", "v1.0.0", "old")
    staged = app(tmp_path / "Tải xuống" / "Ứng Dụng", "v1.1.0", "new")
    state = tmp_path / "state/transaction.json"
    real_move = os.replace

    def fail_prepared_move(source, destination):
        if Path(source).name.startswith("Ứng Dụng.new-"):
            raise PermissionError("simulated locked destination")
        real_move(source, destination)

    with pytest.raises(UpdaterError) as caught:
        install_staged_update(current, staged, "v1.1.0", state_path=state,
                              health_check=lambda *_: True, move=fail_prepared_move)

    assert caught.value.code == UpdateErrorCode.ROLLBACK_TRIGGERED
    assert (current / "marker.txt").read_text() == "old"
    assert UpdateTransaction.load(state).state == TransactionState.ROLLED_BACK


def test_locked_file_before_swap_keeps_current_and_preserves_specific_error(tmp_path):
    current = app(tmp_path / "install/app", "v1.0.0", "old")
    staged = app(tmp_path / "download/app", "v1.1.0", "new")
    state = tmp_path / "state/transaction.json"

    def locked_move(_source, _destination):
        error = PermissionError("The process cannot access the file because it is being used")
        error.winerror = 32
        raise error

    with pytest.raises(UpdaterError) as caught:
        install_staged_update(current, staged, "v1.1.0", state_path=state,
                              health_check=lambda *_: True, move=locked_move)

    assert caught.value.code == UpdateErrorCode.FILE_LOCKED
    assert (current / "marker.txt").read_text() == "old"
    transaction = UpdateTransaction.load(state)
    assert transaction.state == TransactionState.ROLLED_BACK
    assert not Path(transaction.prepared_path).exists()


def test_access_denied_with_detected_locked_file_reports_file_and_process(tmp_path, monkeypatch):
    current = app(tmp_path / "install/app", "v1.0.0", "old")
    staged = app(tmp_path / "download/app", "v1.1.0", "new")
    locked = current / "marker.txt"
    monkeypatch.setattr(updater_bootstrapper, "find_locked_files", lambda _root: [locked])
    monkeypatch.setattr(updater_bootstrapper, "locking_processes",
                        lambda _paths: ["Example.exe PID 42"])

    def denied(_source, _destination):
        error = PermissionError("Access denied")
        error.winerror = 5
        raise error

    with pytest.raises(UpdaterError) as caught:
        install_staged_update(current, staged, "v1.1.0",
                              state_path=tmp_path / "state/transaction.json",
                              health_check=lambda *_: True, move=denied)

    assert caught.value.code == UpdateErrorCode.FILE_LOCKED
    assert str(locked) in caught.value.detail
    assert "Example.exe PID 42" in caught.value.detail


def test_startup_recovery_restores_backup_after_power_loss(tmp_path):
    current = tmp_path / "install/app"
    backup = app(tmp_path / "install/app.backup-tx", "v1.0.0", "old")
    prepared = app(tmp_path / "install/app.new-tx", "v1.1.0", "new")
    state = tmp_path / "state/transaction.json"
    transaction = UpdateTransaction(
        "tx", "v1.0.0", "v1.1.0", TransactionState.INSTALLING.value,
        str(current), str(tmp_path / "download/app"), str(prepared), str(backup),
        "2026-09-21T00:00:00+00:00", "current moved to backup",
    )
    transaction.save(state)

    assert recover_incomplete_transaction(state)
    assert (current / "marker.txt").read_text() == "old"
    assert not backup.exists() and not prepared.exists()
    assert UpdateTransaction.load(state).state == TransactionState.ROLLED_BACK


def test_update_lock_rejects_second_installer(tmp_path):
    lock = tmp_path / "state/update.lock"
    with UpdateLock(lock):
        with pytest.raises(UpdaterError, match="tiến trình khác"):
            with UpdateLock(lock):
                pass
    assert not lock.exists()


def test_update_lock_recovers_file_owned_by_dead_process(tmp_path):
    lock = tmp_path / "state/update.lock"
    lock.parent.mkdir()
    lock.write_text("2147483647", encoding="ascii")
    with UpdateLock(lock):
        assert lock.read_text(encoding="ascii") == str(os.getpid())
    assert not lock.exists()


def test_write_permission_probe_cleans_up_after_itself(tmp_path):
    assert can_write_directory(tmp_path)
    assert not list(tmp_path.glob(".hpnet-updater-permission-*"))


def test_install_refuses_low_space_before_copying_files(tmp_path, monkeypatch):
    current = app(tmp_path / "install/app", "v1.0.0", "old")
    staged = app(tmp_path / "download/app", "v1.1.0", "new")
    monkeypatch.setattr(updater_bootstrapper.shutil, "disk_usage",
                        lambda _path: type("Disk", (), {"free": 10})())

    with pytest.raises(UpdaterError) as caught:
        install_staged_update(current, staged, "v1.1.0", required_disk_space=100,
                              health_check=lambda *_: True)
    assert caught.value.code == UpdateErrorCode.DISK_FULL
    assert (current / "marker.txt").read_text() == "old"


def test_bootstrapper_relaunches_restored_app_after_install_failure(tmp_path):
    current = app(tmp_path / "install/app", "v1.0.0", "old")
    staged = app(tmp_path / "download/app", "v1.1.0", "new")
    error = UpdaterError(UpdateErrorCode.ROLLBACK_TRIGGERED, "restored")
    with (patch.object(updater_bootstrapper, "install_staged_update", side_effect=error),
          patch.object(updater_bootstrapper, "_show_error"),
          patch.object(updater_bootstrapper.subprocess, "Popen") as popen):
        result = updater_bootstrapper.main([
            "--current", str(current), "--staged", str(staged),
            "--current-version", "v1.0.0", "--target-version", "v1.1.0",
        ])
    assert result == 1
    popen.assert_called_once_with([str(current / EXE_NAME)], cwd=current)


def test_bootstrapper_skip_launch_supports_headless_validation(tmp_path):
    current = app(tmp_path / "install/app", "v1.0.0", "old")
    staged = app(tmp_path / "download/app", "v1.1.0", "new")
    with (patch.object(updater_bootstrapper, "install_staged_update"),
          patch.object(updater_bootstrapper.subprocess, "Popen") as popen):
        result = updater_bootstrapper.main([
            "--current", str(current), "--staged", str(staged),
            "--target-version", "v1.1.0", "--skip-launch",
        ])
    assert result == 0
    popen.assert_not_called()


def test_non_elevated_parent_relaunches_app_after_elevated_update(tmp_path):
    current = app(tmp_path / "install/app", "v1.0.0", "old")
    staged = app(tmp_path / "download/app", "v1.1.0", "new")
    with (patch.object(updater_bootstrapper, "can_write_directory", return_value=False),
          patch.object(updater_bootstrapper, "relaunch_elevated", return_value=0) as elevate,
          patch.object(updater_bootstrapper, "install_staged_update") as install,
          patch.object(updater_bootstrapper.subprocess, "Popen") as popen):
        result = updater_bootstrapper.main([
            "--current", str(current), "--staged", str(staged),
            "--target-version", "v1.1.0",
        ])
    assert result == 0
    elevate.assert_called_once()
    install.assert_not_called()
    popen.assert_called_once_with([str(current / EXE_NAME)], cwd=current)
