"""Crash-recoverable directory swap used by the external Windows updater."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import StrEnum
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from uuid import uuid4

from update_diagnostics import (UpdateErrorCode, UpdaterDiagnostics, UpdaterError,
                                classify_update_error, updater_data_dir)


APP_FOLDER = "HPNET & VBDLIS Tools"
EXE_NAME = f"{APP_FOLDER}.exe"
UPDATER_VERSION = "1.0.1"


class TransactionState(StrEnum):
    PREPARING = "PREPARING"
    READY_TO_INSTALL = "READY_TO_INSTALL"
    INSTALLING = "INSTALLING"
    VERIFYING = "VERIFYING"
    SUCCESS = "SUCCESS"
    ROLLBACK = "ROLLBACK"
    ROLLED_BACK = "ROLLED_BACK"
    FAILED = "FAILED"


@dataclass(slots=True)
class UpdateTransaction:
    transaction_id: str
    current_version: str
    target_version: str
    state: str
    current_path: str
    staged_path: str
    prepared_path: str
    backup_path: str
    started_at: str
    last_step: str

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8", newline="\n") as stream:
            json.dump(asdict(self), stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)

    @classmethod
    def load(cls, path: Path) -> "UpdateTransaction":
        return cls(**json.loads(path.read_text(encoding="utf-8-sig")))

    def transition(self, state: TransactionState, step: str, path: Path) -> None:
        self.state = state.value
        self.last_step = step
        self.save(path)


class UpdateLock:
    def __init__(self, path: Path):
        self.path = path
        self.acquired = False

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = None
        for attempt in range(2):
            try:
                descriptor = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                break
            except FileExistsError as error:
                try:
                    owner = int(self.path.read_text(encoding="ascii").strip())
                except (OSError, ValueError):
                    owner = 0
                if attempt == 0 and not _pid_exists(owner):
                    self.path.unlink(missing_ok=True)
                    continue
                raise UpdaterError(UpdateErrorCode.REPLACEMENT_FAILED,
                                   "Ứng dụng đang được cập nhật bởi một tiến trình khác.") from error
        assert descriptor is not None
        with os.fdopen(descriptor, "w", encoding="ascii") as stream:
            stream.write(str(os.getpid()))
            stream.flush()
            os.fsync(stream.fileno())
        self.acquired = True
        return self

    def __exit__(self, *_):
        if self.acquired:
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass
        self.acquired = False


def _pid_exists(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    try:
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        ctypes.windll.kernel32.CloseHandle(handle)
        return True
    except (AttributeError, OSError):
        return False


def _metadata(app: Path) -> dict:
    try:
        return json.loads((app / "_internal" / "build_info.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise ValueError("Bản cập nhật thiếu build_info.json hợp lệ.") from error


def validate_app(app: Path, expected_version: str) -> None:
    if not app.is_dir() or not (app / EXE_NAME).is_file():
        raise ValueError("Bản cập nhật thiếu launcher.")
    metadata = _metadata(app)
    if metadata.get("version") != expected_version:
        raise ValueError(f"Sai phiên bản package: {metadata.get('version')!r}.")


def default_health_check(app: Path, expected_version: str, timeout: int = 30) -> bool:
    report = updater_data_dir() / "state" / f"health-{uuid4().hex}.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    try:
        result = subprocess.run(
            [str(app / EXE_NAME), "--health-check", "--health-report", str(report)],
            cwd=app, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode != 0 or not report.is_file():
            return False
        payload = json.loads(report.read_text(encoding="utf-8-sig"))
        return payload.get("status") == "PASS" and payload.get("version") == expected_version
    except (OSError, ValueError, subprocess.SubprocessError):
        return False
    finally:
        report.unlink(missing_ok=True)


def can_write_directory(path: Path) -> bool:
    probe = path / f".hpnet-updater-permission-{os.getpid()}"
    try:
        probe.write_bytes(b"ok")
        probe.unlink()
        return True
    except OSError:
        probe.unlink(missing_ok=True)
        return False


def find_locked_files(root: Path, limit: int = 10) -> list[Path]:
    if os.name != "nt" or not root.is_dir():
        return []
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create_file = kernel32.CreateFileW
    create_file.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                            wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                            wintypes.HANDLE)
    create_file.restype = wintypes.HANDLE
    close_handle = kernel32.CloseHandle
    close_handle.argtypes = (wintypes.HANDLE,)
    close_handle.restype = wintypes.BOOL
    invalid = wintypes.HANDLE(-1).value
    locked = []
    for path in root.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        ctypes.set_last_error(0)
        handle = create_file(str(path), 0x80000000, 0, None, 3, 0x80, None)
        if handle == invalid:
            if ctypes.get_last_error() in {5, 32, 33}:
                locked.append(path)
                if len(locked) >= limit:
                    break
        else:
            close_handle(handle)
    return locked


def locking_processes(paths: list[Path]) -> list[str]:
    if os.name != "nt" or not paths:
        return []
    import ctypes
    from ctypes import wintypes

    class UniqueProcess(ctypes.Structure):
        _fields_ = (("pid", wintypes.DWORD), ("started", wintypes.FILETIME))

    class ProcessInfo(ctypes.Structure):
        _fields_ = (("process", UniqueProcess), ("app_name", wintypes.WCHAR * 256),
                    ("service_name", wintypes.WCHAR * 64), ("app_type", wintypes.DWORD),
                    ("status", wintypes.ULONG), ("session_id", wintypes.DWORD),
                    ("restartable", wintypes.BOOL))

    restart = ctypes.WinDLL("Rstrtmgr", use_last_error=True)
    restart.RmStartSession.argtypes = (ctypes.POINTER(wintypes.DWORD), wintypes.DWORD,
                                       wintypes.LPWSTR)
    restart.RmStartSession.restype = wintypes.DWORD
    restart.RmRegisterResources.argtypes = (wintypes.DWORD, wintypes.UINT,
                                            ctypes.POINTER(wintypes.LPCWSTR), wintypes.UINT,
                                            ctypes.POINTER(UniqueProcess), wintypes.UINT,
                                            ctypes.POINTER(wintypes.LPCWSTR))
    restart.RmRegisterResources.restype = wintypes.DWORD
    restart.RmGetList.argtypes = (wintypes.DWORD, ctypes.POINTER(wintypes.UINT),
                                  ctypes.POINTER(wintypes.UINT), ctypes.POINTER(ProcessInfo),
                                  ctypes.POINTER(wintypes.DWORD))
    restart.RmGetList.restype = wintypes.DWORD
    restart.RmEndSession.argtypes = (wintypes.DWORD,)
    restart.RmEndSession.restype = wintypes.DWORD
    session = wintypes.DWORD()
    key = ctypes.create_unicode_buffer(33)
    if restart.RmStartSession(ctypes.byref(session), 0, key) != 0:
        return []
    try:
        resources = (wintypes.LPCWSTR * len(paths))(*(str(path) for path in paths))
        if restart.RmRegisterResources(session, len(paths), resources, 0, None, 0, None) != 0:
            return []
        needed = wintypes.UINT()
        count = wintypes.UINT()
        reasons = wintypes.DWORD()
        result = restart.RmGetList(session, ctypes.byref(needed), ctypes.byref(count),
                                   None, ctypes.byref(reasons))
        if result == 0:
            return []
        if result != 234 or not needed.value:  # ERROR_MORE_DATA
            return []
        records = (ProcessInfo * needed.value)()
        count.value = needed.value
        if restart.RmGetList(session, ctypes.byref(needed), ctypes.byref(count),
                             records, ctypes.byref(reasons)) != 0:
            return []
        return [f"{record.app_name or 'Unknown'} PID {record.process.pid}"
                for record in records[:count.value]]
    finally:
        restart.RmEndSession(session)


def relaunch_elevated(arguments: list[str]) -> int | None:
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return None
    import ctypes
    from ctypes import wintypes

    class ShellExecuteInfo(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD), ("fMask", wintypes.ULONG),
            ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int),
            ("hInstApp", ctypes.c_void_p), ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
            ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE),
            ("hProcess", wintypes.HANDLE),
        ]

    child_arguments = list(arguments)
    if "--elevated" not in child_arguments:
        child_arguments.append("--elevated")
    if "--skip-launch" not in child_arguments:
        child_arguments.append("--skip-launch")
    info = ShellExecuteInfo(cbSize=ctypes.sizeof(ShellExecuteInfo), fMask=0x40,
                            lpVerb="runas", lpFile=sys.executable,
                            lpParameters=subprocess.list2cmdline(child_arguments), nShow=1)
    shell_execute = ctypes.windll.shell32.ShellExecuteExW
    shell_execute.argtypes = [ctypes.POINTER(ShellExecuteInfo)]
    shell_execute.restype = wintypes.BOOL
    if not shell_execute(ctypes.byref(info)):
        return None
    wait_for_process = ctypes.windll.kernel32.WaitForSingleObject
    wait_for_process.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    wait_for_process.restype = wintypes.DWORD
    get_exit_code = ctypes.windll.kernel32.GetExitCodeProcess
    get_exit_code.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    get_exit_code.restype = wintypes.BOOL
    close_handle = ctypes.windll.kernel32.CloseHandle
    close_handle.argtypes = [wintypes.HANDLE]
    close_handle.restype = wintypes.BOOL
    try:
        if wait_for_process(info.hProcess, 0xFFFFFFFF) != 0:
            raise ctypes.WinError()
        exit_code = wintypes.DWORD()
        if not get_exit_code(info.hProcess, ctypes.byref(exit_code)):
            raise ctypes.WinError()
        return int(exit_code.value)
    finally:
        close_handle(info.hProcess)


def recover_incomplete_transaction(state_path: Path, diagnostics: UpdaterDiagnostics | None = None) -> bool:
    if not state_path.is_file():
        return False
    transaction = UpdateTransaction.load(state_path)
    if transaction.state in {TransactionState.SUCCESS.value, TransactionState.ROLLED_BACK.value,
                             TransactionState.FAILED.value}:
        return False
    diagnostics = diagnostics or UpdaterDiagnostics(transaction.transaction_id)
    current = Path(transaction.current_path)
    backup = Path(transaction.backup_path)
    prepared = Path(transaction.prepared_path)
    diagnostics.event("recovery_started", state=transaction.state, current=current, backup=backup)
    if backup.is_dir():
        if current.exists():
            failed = current.with_name(f"{current.name}.failed-{transaction.transaction_id}")
            os.replace(current, failed)
            shutil.rmtree(failed, ignore_errors=True)
        os.replace(backup, current)
        transaction.transition(TransactionState.ROLLED_BACK, "startup recovery restored backup", state_path)
        diagnostics.event("recovery_complete", result="ROLLED_BACK")
        shutil.rmtree(prepared, ignore_errors=True)
        return True
    if not current.is_dir():
        transaction.transition(TransactionState.FAILED, "recovery found no current or backup", state_path)
        diagnostics.event("recovery_failed", reason="NO_CURRENT_OR_BACKUP")
        raise UpdaterError(UpdateErrorCode.REPLACEMENT_FAILED,
                           "Không còn bản hiện tại hoặc bản sao để tự phục hồi.")
    shutil.rmtree(prepared, ignore_errors=True)
    transaction.transition(TransactionState.ROLLED_BACK, "current installation remained intact", state_path)
    diagnostics.event("recovery_complete", result="CURRENT_INTACT")
    return True


def install_staged_update(current: Path, staged: Path, expected_version: str, *,
                          current_version: str = "unknown", state_path: Path | None = None,
                          required_disk_space: int = 0, health_check=default_health_check,
                          move=os.replace) -> UpdateTransaction:
    current = current.resolve()
    staged = staged.resolve()
    available = shutil.disk_usage(current.parent).free
    if required_disk_space and available < required_disk_space:
        raise UpdaterError(
            UpdateErrorCode.DISK_FULL,
            f"Ổ cài đặt cần {required_disk_space / 1024 / 1024:.0f} MB, "
            f"hiện còn {available / 1024 / 1024:.0f} MB.",
        )
    state_path = state_path or updater_data_dir() / "state" / "transaction.json"
    transaction_id = uuid4().hex
    prepared = current.parent / f"{current.name}.new-{transaction_id}"
    backup = current.parent / f"{current.name}.backup-{transaction_id}"
    transaction = UpdateTransaction(
        transaction_id, current_version, expected_version, TransactionState.PREPARING.value,
        str(current), str(staged), str(prepared), str(backup),
        datetime.now(timezone.utc).isoformat(), "transaction created",
    )
    diagnostics = UpdaterDiagnostics(transaction_id)
    lock_path = state_path.parent / "update.lock"
    with UpdateLock(lock_path):
        recover_incomplete_transaction(state_path, diagnostics)
        transaction.save(state_path)
        validate_app(staged, expected_version)
        shutil.copytree(staged, prepared, copy_function=shutil.copy2)
        validate_app(prepared, expected_version)
        transaction.transition(TransactionState.READY_TO_INSTALL, "prepared copy validated", state_path)
        swapped_old = False
        installed_new = False
        try:
            move(current, backup)
            swapped_old = True
            transaction.transition(TransactionState.INSTALLING, "current moved to backup", state_path)
            move(prepared, current)
            installed_new = True
            transaction.transition(TransactionState.VERIFYING, "new version moved into place", state_path)
            validate_app(current, expected_version)
            if health_check and not health_check(current, expected_version):
                raise UpdaterError(UpdateErrorCode.RESTART_FAILED, "Health check của phiên bản mới thất bại.")
            transaction.transition(TransactionState.SUCCESS, "health check passed", state_path)
            diagnostics.event("install_complete", old_version=current_version, target_version=expected_version,
                              backup=backup)
            for old_backup in current.parent.glob(f"{current.name}.backup-*"):
                if old_backup != backup and old_backup.is_dir() and not old_backup.is_symlink():
                    suffix = old_backup.name.removeprefix(f"{current.name}.backup-")
                    if len(suffix) == 32 and all(character in "0123456789abcdefABCDEF" for character in suffix):
                        shutil.rmtree(old_backup, ignore_errors=True)
            return transaction
        except Exception as error:
            locked = find_locked_files(current) if getattr(error, "winerror", None) in {5, 32, 33} else []
            if locked:
                owners = locking_processes(locked)
                detail = "File: " + ", ".join(str(path) for path in locked)
                detail += "; Tiến trình: " + (", ".join(owners) if owners else "không xác định")
                original = UpdaterError(UpdateErrorCode.FILE_LOCKED, detail)
                diagnostics.event("locked_files", files=locked, processes=owners)
            else:
                original = error if isinstance(error, UpdaterError) else classify_update_error(
                    error, phase="replace")
            transaction.transition(TransactionState.ROLLBACK, str(error)[:500], state_path)
            try:
                if installed_new and current.exists():
                    failed = current.with_name(f"{current.name}.failed-{transaction_id}")
                    move(current, failed)
                    shutil.rmtree(failed, ignore_errors=True)
                if swapped_old and backup.exists():
                    move(backup, current)
                transaction.transition(TransactionState.ROLLED_BACK, "previous version restored", state_path)
                diagnostics.event("rollback_complete", target_version=expected_version,
                                  code=(UpdateErrorCode.ROLLBACK_TRIGGERED.value if swapped_old
                                        else original.code.value))
                if not swapped_old:
                    shutil.rmtree(prepared, ignore_errors=True)
                    raise original
                raise UpdaterError(
                    UpdateErrorCode.ROLLBACK_TRIGGERED,
                    f"{original.code.value}: {original.detail or str(error)}",
                ) from error
            except UpdaterError:
                raise
            except Exception as rollback_error:
                transaction.transition(TransactionState.FAILED, str(rollback_error)[:500], state_path)
                diagnostics.event("rollback_failed", detail=str(rollback_error))
                raise UpdaterError(UpdateErrorCode.REPLACEMENT_FAILED, str(rollback_error)) from rollback_error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument("--staged", type=Path, required=True)
    parser.add_argument("--current-version", default="unknown")
    parser.add_argument("--target-version", required=True)
    parser.add_argument("--required-disk-space", type=int, default=0)
    parser.add_argument("--wait-pid", type=int, default=0)
    parser.add_argument("--elevated", action="store_true")
    parser.add_argument("--skip-launch", action="store_true",
                        help="Do not relaunch the application after validation/install.")
    arguments = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(arguments)
    if args.wait_pid:
        for _ in range(120):
            try:
                os.kill(args.wait_pid, 0)
            except OSError:
                break
            time.sleep(.25)
    diagnostics = UpdaterDiagnostics()
    diagnostics.event("bootstrapper_started", updater_version=UPDATER_VERSION,
                      current=args.current, staged=args.staged, elevated=args.elevated)
    if not can_write_directory(args.current.parent) and not args.elevated:
        elevated_result = relaunch_elevated(arguments)
        if elevated_result is not None:
            diagnostics.event("elevation_completed", result=elevated_result)
            if not args.skip_launch and (args.current / EXE_NAME).is_file():
                subprocess.Popen([str(args.current / EXE_NAME)], cwd=args.current)
            return elevated_result
        error = UpdaterError(UpdateErrorCode.PERMISSION_DENIED, "Người dùng không cấp quyền UAC.")
        diagnostics.event("elevation_requested", result="DENIED")
        _show_error(error)
        return 1
    try:
        install_staged_update(args.current, args.staged, args.target_version,
                              current_version=args.current_version,
                              required_disk_space=args.required_disk_space)
        if not args.skip_launch:
            subprocess.Popen([str(args.current / EXE_NAME)], cwd=args.current)
        return 0
    except Exception as error:
        converted = error if isinstance(error, UpdaterError) else diagnostics.failure(error, phase="replace")
        _show_error(converted)
        if not args.skip_launch and (args.current / EXE_NAME).is_file():
            try:
                subprocess.Popen([str(args.current / EXE_NAME)], cwd=args.current)
            except OSError as restart_error:
                diagnostics.event("rollback_restart_failed", detail=str(restart_error))
        return 1


def _show_error(error: BaseException) -> None:
    if os.name != "nt" or os.environ.get("HPNET_UPDATER_HEADLESS") == "1":
        return
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(
            None, str(error) + "\n\nHãy mở launcher và chọn Tạo gói chẩn đoán để gửi hỗ trợ.",
            "HPNet Updater", 0x10,
        )
    except (AttributeError, OSError):
        pass


if __name__ == "__main__":
    raise SystemExit(main())
