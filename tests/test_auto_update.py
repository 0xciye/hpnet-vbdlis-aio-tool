import os
import base64
from io import BytesIO
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import auto_update
from auto_update import APP_FOLDER, ASSET_NAME, EXE_NAME, REMOTE_ASSET_NAME, _safe_extract, parse_release, parse_release_history
from update_diagnostics import UpdateErrorCode, UpdaterError
from update_manifest import UpdateManifest


def payload(tag="v1.0.1"):
    return {"tag_name": tag, "draft": False, "prerelease": False, "assets": [
        {"name": REMOTE_ASSET_NAME, "browser_download_url": f"https://github.com/{auto_update.REPOSITORY}/releases/download/{tag}/app.zip"},
        {"name": f"{REMOTE_ASSET_NAME}.sha256", "browser_download_url": f"https://github.com/{auto_update.REPOSITORY}/releases/download/{tag}/app.zip.sha256"},
    ], "body": "## Thay đổi\n- Cải thiện cập nhật."}


def test_release_requires_new_version_and_both_verified_assets():
    release = parse_release(payload(), "v1.0.0")
    assert release["version"] == "v1.0.1"
    assert release["release_notes"] == "## Thay đổi\n- Cải thiện cập nhật."
    assert parse_release(payload(), "v1.0.1") is None
    assert parse_release(payload("v1.0.0"), "v2.0.0") is None
    assert parse_release(payload("auto-2-def456"), "v1.0.0") is None
    incomplete = payload(); incomplete["assets"].pop()
    assert parse_release(incomplete, "v1.0.0") is None


def test_release_notes_are_bounded():
    release_payload = payload()
    release_payload["body"] = "x" * (auto_update.MAX_RELEASE_NOTES_CHARS + 50)
    notes = parse_release(release_payload, "v1.0.0")["release_notes"]
    assert len(notes) <= auto_update.MAX_RELEASE_NOTES_CHARS + len("\n\n[Đã rút gọn]")
    assert notes.endswith("[Đã rút gọn]")


def test_release_history_returns_missing_versions_in_order():
    payloads = [
        {"tag_name": "v1.3.0", "body": "new", "draft": False, "prerelease": False},
        {"tag_name": "v1.2.1", "body": "old", "draft": False, "prerelease": False},
        {"tag_name": "v1.2.0", "body": "current", "draft": False, "prerelease": False},
        {"tag_name": "v1.2.2", "body": "draft", "draft": True, "prerelease": False},
    ]
    history = parse_release_history(payloads, "v1.2.0", "v1.3.0")
    assert [item["version"] for item in history] == ["v1.2.1", "v1.3.0"]


def test_release_rejects_assets_outside_repository():
    untrusted = payload()
    untrusted["assets"][0]["browser_download_url"] = "https://example.test/app.zip"
    assert parse_release(untrusted, "v1.0.0") is None


def test_release_accepts_space_named_assets():
    space_payload = payload()
    space_payload["assets"] = [
        {"name": ASSET_NAME, "browser_download_url": f"https://github.com/{auto_update.REPOSITORY}/releases/download/v1.0.1/space.zip"},
        {"name": f"{ASSET_NAME}.sha256", "browser_download_url": f"https://github.com/{auto_update.REPOSITORY}/releases/download/v1.0.1/space.zip.sha256"},
    ]
    release = parse_release(space_payload, "v1.0.0")
    assert release["zip_url"].endswith("space.zip")


def test_safe_extract_accepts_app_and_rejects_traversal(tmp_path):
    good = tmp_path / "good.zip"
    with ZipFile(good, "w") as archive:
        archive.writestr(f"{APP_FOLDER}/{EXE_NAME}", b"exe")
    assert (_safe_extract(good, tmp_path / "good") / EXE_NAME).read_bytes() == b"exe"

    bad = tmp_path / "bad.zip"
    with ZipFile(bad, "w") as archive:
        archive.writestr("../outside.txt", b"bad")
    with pytest.raises(ValueError, match="không an toàn"):
        _safe_extract(bad, tmp_path / "bad")
    assert not (tmp_path / "outside.txt").exists()


def test_download_verifies_checksum_and_returns_extracted_app(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    package = tmp_path / "source.zip"
    with ZipFile(package, "w") as archive:
        archive.writestr(f"{APP_FOLDER}/{EXE_NAME}", b"exe")
        archive.writestr(f"{APP_FOLDER}/_internal/build_info.json", '{"version":"v1.0.1","repository":"0xciye/hpnet-vbdlis-aio-tool"}')
    checksum = tmp_path / "source.sha256"
    checksum.write_text(f"{auto_update.hashlib.sha256(package.read_bytes()).hexdigest()}  {ASSET_NAME}", encoding="ascii")

    progress_events = []

    def copy_download(url, target, limit=auto_update.MAX_DOWNLOAD_BYTES, progress=None):
        content = package.read_bytes() if url.endswith(".zip") else checksum.read_bytes()
        target.write_bytes(content)
        if progress:
            progress(len(content), len(content))

    monkeypatch.setattr(auto_update, "_download", copy_download)
    app = auto_update.download_update(
        {"version": "v1.0.1", "zip_url": "good.zip", "checksum_url": "good.sha256"},
        lambda received, total: progress_events.append((received, total)),
    )
    assert (app / EXE_NAME).read_bytes() == b"exe"
    assert progress_events and progress_events[-1][0] == progress_events[-1][1]


def test_signed_manifest_uses_verified_fallback_and_enforces_minimum_version(monkeypatch):
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    payload = {
        "product": "HPNET-VBDLIS", "channel": "stable", "version": "1.10.0",
        "minimum_launcher_version": "1.0.0", "minimum_supported_version": "1.9.0",
        "mandatory": False, "release_date": "2026-09-21T03:00:00Z",
        "package_url": "https://github.com/0xciye/hpnet-vbdlis-aio-tool/releases/download/v1.10.0/app.zip",
        "package_size": 100, "sha256": "a" * 64,
        "signature": base64.b64encode(b"0" * 64).decode(),
        "release_notes": "Bản đã ký.", "required_disk_space": 400,
        "architecture": "win-x64",
    }
    unsigned = UpdateManifest.from_dict(payload)
    payload["signature"] = base64.b64encode(private.sign(unsigned.signed_payload())).decode()

    class Response(BytesIO):
        status = 200
        def getcode(self):
            return self.status
        def __enter__(self):
            return self
        def __exit__(self, *_args):
            self.close()

    calls = []
    def open_manifest(request, timeout):
        calls.append((request.full_url, timeout))
        if len(calls) == 1:
            raise OSError("primary unavailable")
        return Response(json.dumps(payload).encode())

    monkeypatch.setattr(auto_update, "urlopen", open_manifest)
    monkeypatch.setattr(auto_update.platform, "machine", lambda: "AMD64")
    release = auto_update._check_signed_manifest({
        "enabled": True, "product": "HPNET-VBDLIS", "channel": "stable",
        "manifest_urls": ["https://primary.test/manifest.json", "https://fallback.test/manifest.json"],
        "public_key": base64.b64encode(public).decode(), "timeout_seconds": 9,
    }, "1.8.0")

    assert release["version"] == "1.10.0"
    assert release["mandatory"] is True
    assert release["sha256"] == "a" * 64
    assert [item[0] for item in calls] == [
        "https://primary.test/manifest.json", "https://fallback.test/manifest.json"]

    calls.clear()
    repair = auto_update._check_signed_manifest({
        "enabled": True, "product": "HPNET-VBDLIS", "channel": "stable",
        "manifest_urls": ["https://primary.test/manifest.json", "https://fallback.test/manifest.json"],
        "public_key": base64.b64encode(public).decode(), "timeout_seconds": 9,
    }, "1.10.0", allow_current=True)
    assert repair["version"] == "1.10.0"


def test_prepare_repair_reuses_signed_manifest_and_verified_download(monkeypatch, tmp_path):
    staged = tmp_path / APP_FOLDER
    release = {"version": "1.4.0"}
    monkeypatch.setattr(auto_update, "build_info", lambda: {"version": "1.4.0"})
    monkeypatch.setattr(auto_update, "load_update_config", lambda: {"enabled": True})
    monkeypatch.setattr(auto_update, "_check_signed_manifest",
                        lambda *_args, **kwargs: release if kwargs["allow_current"] else None)
    monkeypatch.setattr(auto_update, "download_update",
                        lambda selected, progress=None: staged if selected is release else None)

    assert auto_update.prepare_repair() == {"app": staged, "version": "1.4.0"}


def test_system_compatibility_rejects_old_windows_and_missing_runtime():
    payload = {
        "product": "HPNET-VBDLIS", "channel": "stable", "version": "1.1.0",
        "minimum_launcher_version": "1.0.0", "minimum_supported_version": "1.0.0",
        "mandatory": False, "release_date": "2026-09-21T03:00:00Z",
        "package_url": "https://updates.test/app.zip", "package_size": 100,
        "sha256": "a" * 64, "signature": base64.b64encode(b"0" * 64).decode(),
        "release_notes": "Test", "required_disk_space": 400,
        "architecture": "win-x64", "minimum_os": "Windows 11",
        "required_runtime": "webview2;dotnet-desktop>=8.0",
    }
    manifest = UpdateManifest.from_dict(payload)

    with pytest.raises(UpdaterError) as old_os:
        auto_update._check_system_compatibility(
            manifest, current_os=(10, 0, 19045), runtime_checker=lambda _item: True)
    assert old_os.value.code == UpdateErrorCode.UNSUPPORTED_OS

    with pytest.raises(UpdaterError) as missing_runtime:
        auto_update._check_system_compatibility(
            manifest, current_os=(10, 0, 22631),
            runtime_checker=lambda item: item == "webview2")
    assert missing_runtime.value.code == UpdateErrorCode.REQUIRED_RUNTIME_MISSING

    auto_update._check_system_compatibility(
        manifest, current_os=(10, 0, 22631), runtime_checker=lambda _item: True)


def test_signed_package_uses_durable_download_and_manifest_hash(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    package = tmp_path / "signed.zip"
    with ZipFile(package, "w") as archive:
        archive.writestr(f"{APP_FOLDER}/{EXE_NAME}", b"exe")
        archive.writestr(
            f"{APP_FOLDER}/_internal/build_info.json",
            '{"version":"1.4.0","repository":"0xciye/hpnet-vbdlis-aio-tool"}',
        )
    calls = []

    def copy_download(url, target, limit=auto_update.MAX_DOWNLOAD_BYTES, progress=None):
        calls.append(url)
        shutil.copy2(package, target)

    monkeypatch.setattr(auto_update, "_download", copy_download)
    release = {
        "version": "1.4.0", "zip_url": "https://updates.test/app.zip",
        "sha256": auto_update.hashlib.sha256(package.read_bytes()).hexdigest(),
        "package_size": package.stat().st_size,
        "required_disk_space": package.stat().st_size * 3,
    }
    first = auto_update.download_update(release)
    second = auto_update.download_update(release)

    assert first == second
    assert (first / EXE_NAME).read_bytes() == b"exe"
    assert calls == ["https://updates.test/app.zip"]
    assert "Updater" in str(first) and "Staging" in str(first)


def test_download_refuses_to_start_without_required_disk_space(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(auto_update.shutil, "disk_usage",
                        lambda _path: SimpleNamespace(total=1_000, used=900, free=100))
    with pytest.raises(UpdaterError) as caught:
        auto_update.download_update({
            "version": "1.4.0", "zip_url": "https://updates.test/app.zip",
            "sha256": "a" * 64, "package_size": 200, "required_disk_space": 600,
        })
    assert caught.value.code == UpdateErrorCode.DISK_FULL


def test_download_resumes_after_connection_is_interrupted(tmp_path, monkeypatch):
    content = b"abcdef"
    requests = []

    class Response(BytesIO):
        def __init__(self, data, status, length, interrupt=False, content_range=""):
            super().__init__(data)
            self.status = status
            self.headers = {"Content-Length": str(length), "ETag": '"package-v1"'}
            if content_range:
                self.headers["Content-Range"] = content_range
            self.interrupt = interrupt

        def getcode(self):
            return self.status

        def read(self, size=-1):
            if self.interrupt:
                self.interrupt = False
                return super().read(3)
            if self.tell() == 3 and len(self.getvalue()) == 6:
                raise ConnectionResetError("connection reset")
            return super().read(size)

    responses = iter((Response(content, 200, 6, True),
                      Response(content[3:], 206, 3, content_range="bytes 3-5/6")))

    def open_response(request, timeout):
        requests.append(request)
        return next(responses)

    monkeypatch.setattr(auto_update, "urlopen", open_response)
    monkeypatch.setattr(auto_update.time, "sleep", lambda _seconds: None)
    target = tmp_path / "update.zip"
    auto_update._download("https://example.test/update.zip", target)

    assert target.read_bytes() == content
    assert requests[1].get_header("Range") == "bytes=3-"
    assert requests[1].get_header("If-range") == '"package-v1"'
    assert not target.with_name(target.name + ".resume.json").exists()


def test_download_discards_partial_when_server_returns_wrong_content_range(tmp_path, monkeypatch):
    content = b"abcdef"
    requests = []
    sleeps = []

    class Response(BytesIO):
        def __init__(self, data, status, headers, interrupt=False):
            super().__init__(data)
            self.status = status
            self.headers = headers
            self.interrupt = interrupt

        def getcode(self):
            return self.status

        def read(self, size=-1):
            if self.interrupt:
                self.interrupt = False
                return super().read(3)
            if self.tell() == 3 and len(self.getvalue()) == 6:
                raise ConnectionResetError("connection reset")
            return super().read(size)

    responses = iter((
        Response(content, 200, {"Content-Length": "6", "ETag": '"v1"'}, True),
        Response(content[3:], 206, {"Content-Length": "3", "Content-Range": "bytes 2-4/6",
                                    "ETag": '"v1"'}),
        Response(content, 200, {"Content-Length": "6", "ETag": '"v1"'}),
    ))

    def open_response(request, timeout):
        requests.append(request)
        return next(responses)

    monkeypatch.setattr(auto_update, "urlopen", open_response)
    monkeypatch.setattr(auto_update.time, "sleep", sleeps.append)
    target = tmp_path / "update.zip"
    auto_update._download("https://example.test/update.zip", target)

    assert target.read_bytes() == content
    assert requests[1].get_header("Range") == "bytes=3-"
    assert requests[2].get_header("Range") is None
    assert sleeps == [2, 5]


@pytest.mark.parametrize("folder", [APP_FOLDER, "HPNet máy mới"])
def test_installer_replaces_app_without_previous_copy(tmp_path, monkeypatch, folder):
    current = tmp_path / "install" / folder
    new_app = tmp_path / "download" / APP_FOLDER
    current.mkdir(parents=True); new_app.mkdir(parents=True)
    shutil.copy2(os.environ["COMSPEC"], current / EXE_NAME)
    shutil.copy2(os.environ["COMSPEC"], new_app / EXE_NAME)
    (new_app / "_internal").mkdir()
    (new_app / "_internal/build_info.json").write_text(
        '{"version":"v1.0.1","repository":"0xciye/hpnet-vbdlis-aio-tool"}',
        encoding="utf-8",
    )
    (current / "marker.txt").write_text("old", encoding="ascii")
    (new_app / "marker.txt").write_text("new", encoding="ascii")
    legacy = current / "_internal/nodes_tools/Upload/HPNet Upload VB Du Thao - VNEID APP"
    legacy.mkdir(parents=True)
    (legacy / "cau_hinh.json").write_text('{"saved": true}', encoding="utf-8")
    captured = {}
    fake_subprocess = SimpleNamespace(
        CREATE_NO_WINDOW=0,
        Popen=lambda args, **kwargs: captured.update(args=list(args), kwargs=kwargs),
    )
    monkeypatch.setattr(auto_update.sys, "frozen", True, raising=False)
    monkeypatch.setattr(auto_update.sys, "executable", str(current / EXE_NAME))
    monkeypatch.setattr(auto_update, "subprocess", fake_subprocess)
    auto_update.launch_installer(new_app, "v1.0.1")

    args = captured["args"]
    assert captured["kwargs"]["cwd"] == str(current.parent)
    installer = open(args[args.index("-File") + 1], encoding="utf-8-sig").read()
    assert "function Stop-AppProcesses" in installer
    assert "Stop-Process -Id" in installer
    assert "launcher did not exit after 10 seconds" in installer
    assert "Stop-AppProcesses $Current $AppPid" in installer
    assert "Copy-UserState $Current" in installer
    assert "-Previous" not in args
    assert "$Previous" not in installer
    assert args[args.index("-Version") + 1] == "v1.0.1"
    assert "build_info.json" in installer and "không đúng phiên bản yêu cầu" in installer
    args[args.index("-AppPid") + 1] = "2147483647"
    environment = {**os.environ, "LOCALAPPDATA": str(tmp_path / "state")}
    subprocess.run([*args, "-SkipLaunch"], check=True, env=environment)
    assert (current / "marker.txt").read_text(encoding="ascii") == "new"
    assert not list(current.parent.glob(f"{current.name}.previous-*"))
    assert (tmp_path / "state/HPNet VBDLIS AIO Tool/Upload/cau_hinh.json").is_file()


def test_cleanup_legacy_previous_dirs_removes_only_known_backup_names(tmp_path):
    current = tmp_path / "Công cụ đang dùng"
    current.mkdir()
    (tmp_path / "Công cụ đang dùng.previous").mkdir()
    (tmp_path / "Công cụ đang dùng.previous-0123456789abcdef0123456789abcdef").mkdir()
    (tmp_path / "Công cụ đang dùng.previous-keep-me").mkdir()
    (tmp_path / "other.previous").mkdir()

    removed = auto_update.cleanup_legacy_previous_dirs(current)

    assert {path.name for path in removed} == {
        "Công cụ đang dùng.previous",
        "Công cụ đang dùng.previous-0123456789abcdef0123456789abcdef",
    }
    assert current.is_dir()
    assert (tmp_path / "Công cụ đang dùng.previous-keep-me").is_dir()
    assert (tmp_path / "other.previous").is_dir()


def test_installer_prefers_external_bootstrapper_when_package_contains_it(tmp_path, monkeypatch):
    current = tmp_path / "install" / APP_FOLDER
    staged = tmp_path / "download" / APP_FOLDER
    (current / "_internal").mkdir(parents=True)
    (staged / "_internal").mkdir(parents=True)
    shutil.copy2(os.environ["COMSPEC"], current / EXE_NAME)
    shutil.copy2(os.environ["COMSPEC"], staged / EXE_NAME)
    shutil.copy2(os.environ["COMSPEC"], staged / "_internal/HPNet Updater.exe")
    captured = {}
    fake_subprocess = SimpleNamespace(
        CREATE_NO_WINDOW=1, CREATE_NEW_PROCESS_GROUP=2, DETACHED_PROCESS=4,
        Popen=lambda args, **kwargs: captured.update(args=list(args), kwargs=kwargs),
    )
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(auto_update.sys, "frozen", True, raising=False)
    monkeypatch.setattr(auto_update.sys, "executable", str(current / EXE_NAME))
    monkeypatch.setattr(auto_update, "subprocess", fake_subprocess)

    auto_update.launch_installer(staged, "v1.1.0")

    assert Path(captured["args"][0]).is_file()
    assert captured["args"][1:3] == ["--wait-pid", str(os.getpid())]
    assert captured["args"][captured["args"].index("--current") + 1] == str(current)
    assert captured["args"][captured["args"].index("--staged") + 1] == str(staged)
    required = int(captured["args"][captured["args"].index("--required-disk-space") + 1])
    assert required >= (staged / EXE_NAME).stat().st_size + auto_update.INSTALL_DISK_OVERHEAD
    assert captured["kwargs"]["creationflags"] == 7


def test_installer_checks_free_space_on_install_volume(tmp_path, monkeypatch):
    current = tmp_path / "install" / APP_FOLDER
    staged = tmp_path / "download" / APP_FOLDER
    (current / "_internal").mkdir(parents=True)
    staged.mkdir(parents=True)
    (current / EXE_NAME).write_bytes(b"old")
    (staged / EXE_NAME).write_bytes(b"new")
    monkeypatch.setattr(auto_update.sys, "frozen", True, raising=False)
    monkeypatch.setattr(auto_update.sys, "executable", str(current / EXE_NAME))
    monkeypatch.setattr(auto_update.shutil, "disk_usage",
                        lambda _path: SimpleNamespace(total=1_000, used=999, free=1))

    with pytest.raises(UpdaterError) as caught:
        auto_update.launch_installer(staged, "v1.1.0")
    assert caught.value.code == UpdateErrorCode.DISK_FULL
