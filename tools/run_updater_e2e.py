"""Exercise the real packaged launcher through install, health check, and rollback."""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from update_diagnostics import UpdateErrorCode, UpdaterError
from updater_bootstrapper import EXE_NAME, TransactionState, install_staged_update


def metadata(app: Path) -> dict:
    return json.loads((app / "_internal" / "build_info.json").read_text(encoding="utf-8-sig"))


def old_app(path: Path, packaged: Path) -> Path:
    internal = path / "_internal"
    internal.mkdir(parents=True)
    shutil.copy2(packaged / EXE_NAME, path / EXE_NAME)
    (internal / "build_info.json").write_text(
        json.dumps({"version": "e2e-old", "repository": "0xciye/hpnet-vbdlis-aio-tool"}),
        encoding="utf-8",
    )
    (path / "old-version.marker").write_text("keep", encoding="ascii")
    return path


class ExclusiveWindowsFile:
    def __init__(self, path: Path):
        self.path = path
        self.handle = None

    def __enter__(self):
        if os.name != "nt":
            raise RuntimeError("Packaged updater E2E requires Windows.")
        create_file = ctypes.windll.kernel32.CreateFileW
        create_file.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                                wintypes.HANDLE)
        create_file.restype = wintypes.HANDLE
        handle = create_file(
            str(self.path), 0x80000000, 0, None, 3, 0x80, None,
        )
        if handle == wintypes.HANDLE(-1).value:
            raise ctypes.WinError()
        self.handle = handle
        return self

    def __exit__(self, *_):
        if self.handle is not None:
            ctypes.windll.kernel32.CloseHandle(self.handle)
            self.handle = None


def run(packaged: Path, work_root: Path | None = None) -> dict:
    packaged = packaged.resolve()
    version = str(metadata(packaged)["version"])
    if not (packaged / EXE_NAME).is_file():
        raise ValueError("Gói kiểm thử thiếu launcher.")
    with tempfile.TemporaryDirectory(prefix="hpnet-updater-e2e-", dir=work_root) as temporary:
        root = Path(temporary)

        current = old_app(root / "success" / "Ứng Dụng HPNet", packaged)
        success_state = root / "success-state" / "transaction.json"
        transaction = install_staged_update(
            current, packaged, version, current_version="e2e-old", state_path=success_state)
        if transaction.state != TransactionState.SUCCESS.value or metadata(current)["version"] != version:
            raise AssertionError("Cài đặt E2E không hoàn tất phiên bản đích.")

        broken = root / "broken-staged"
        shutil.copytree(packaged, broken)
        required_health_resource = broken / "_internal" / "launcher_help" / "README.txt"
        if not required_health_resource.is_file():
            raise ValueError("Gói kiểm thử thiếu tài nguyên health-check bắt buộc.")
        required_health_resource.unlink()
        rollback_current = old_app(root / "rollback" / "Ứng Dụng HPNet", packaged)
        rollback_state = root / "rollback-state" / "transaction.json"
        try:
            install_staged_update(
                rollback_current, broken, version, current_version="e2e-old",
                state_path=rollback_state,
            )
        except UpdaterError as error:
            if error.code != UpdateErrorCode.ROLLBACK_TRIGGERED:
                raise
        else:
            raise AssertionError("Gói lỗi không kích hoạt rollback.")
        if not (rollback_current / "old-version.marker").is_file():
            raise AssertionError("Rollback không khôi phục bản cũ.")
        rollback = json.loads(rollback_state.read_text(encoding="utf-8-sig"))
        if rollback["state"] != TransactionState.ROLLED_BACK.value:
            raise AssertionError("Transaction không ghi nhận ROLLED_BACK.")

        locked_current = old_app(root / "locked" / "Ứng Dụng HPNet", packaged)
        locked_state = root / "locked-state" / "transaction.json"
        with ExclusiveWindowsFile(locked_current / EXE_NAME):
            try:
                install_staged_update(
                    locked_current, packaged, version, current_version="e2e-old",
                    state_path=locked_state,
                )
            except UpdaterError as error:
                if error.code != UpdateErrorCode.FILE_LOCKED:
                    raise
                if EXE_NAME not in error.detail:
                    raise AssertionError("Chẩn đoán file khóa không nêu đúng launcher.")
            else:
                raise AssertionError("File launcher bị khóa nhưng updater vẫn thay thế.")
        if not (locked_current / "old-version.marker").is_file():
            raise AssertionError("Lỗi file khóa đã làm hỏng bản đang dùng.")
        retry = install_staged_update(
            locked_current, packaged, version, current_version="e2e-old",
            state_path=locked_state,
        )
        if retry.state != TransactionState.SUCCESS.value:
            raise AssertionError("Updater không chạy lại được sau khi file hết khóa.")

        updater_exe = packaged / "_internal" / "HPNet Updater.exe"
        if not updater_exe.is_file():
            raise AssertionError("Gói kiểm thử thiếu HPNet Updater.exe.")
        frozen_current = old_app(root / "frozen" / "Ứng Dụng HPNet", packaged)
        frozen_data = root / "frozen-localappdata"
        environment = {**os.environ, "LOCALAPPDATA": str(frozen_data),
                       "HPNET_UPDATER_HEADLESS": "1"}
        command = [str(updater_exe), "--current", str(frozen_current),
                   "--staged", str(packaged), "--current-version", "e2e-old",
                   "--target-version", version, "--skip-launch"]
        frozen = subprocess.run(command, env=environment, timeout=120,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if frozen.returncode != 0 or metadata(frozen_current)["version"] != version:
            raise AssertionError("Bootstrapper EXE không cài được package hợp lệ.")

        frozen_locked = old_app(root / "frozen-locked" / "Ứng Dụng HPNet", packaged)
        locked_command = [str(updater_exe), "--current", str(frozen_locked),
                          "--staged", str(packaged), "--current-version", "e2e-old",
                          "--target-version", version, "--skip-launch"]
        with ExclusiveWindowsFile(frozen_locked / EXE_NAME):
            frozen_failure = subprocess.run(
                locked_command, env=environment, timeout=120,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if frozen_failure.returncode == 0 or not (frozen_locked / "old-version.marker").is_file():
            raise AssertionError("Bootstrapper EXE không bảo vệ bản cũ khi launcher bị khóa.")
        logs = frozen_data / "HPNet VBDLIS AIO Tool" / "Updater" / "logs"
        log_text = "\n".join(path.read_text(encoding="utf-8-sig") for path in logs.glob("*.log"))
        if "UPDATE_FILE_LOCKED" not in log_text or EXE_NAME not in log_text:
            raise AssertionError("Bootstrapper EXE không ghi đúng chẩn đoán file khóa.")
        frozen_retry = subprocess.run(
            locked_command, env=environment, timeout=120,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if frozen_retry.returncode != 0 or metadata(frozen_locked)["version"] != version:
            raise AssertionError("Bootstrapper EXE không retry được sau khi mở khóa.")

        return {
            "status": "PASS",
            "version": version,
            "normal_install": TransactionState.SUCCESS.value,
            "failed_health_check": TransactionState.ROLLED_BACK.value,
            "locked_file": UpdateErrorCode.FILE_LOCKED.value,
            "retry_after_unlock": TransactionState.SUCCESS.value,
            "frozen_bootstrapper": TransactionState.SUCCESS.value,
            "frozen_lock_diagnostic": UpdateErrorCode.FILE_LOCKED.value,
            "frozen_retry_after_unlock": TransactionState.SUCCESS.value,
            "unicode_and_space_path": True,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--work-root", type=Path)
    args = parser.parse_args(argv)
    print(json.dumps(run(args.folder, args.work_root), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
