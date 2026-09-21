"""Small, dependency-free updater for verified GitHub Release ZIPs."""
import hashlib
from http.client import IncompleteRead
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zipfile import ZipFile

from update_diagnostics import (UpdateErrorCode, UpdaterDiagnostics, UpdaterError,
                                updater_data_dir)
from update_manifest import SemanticVersion, UpdateManifest


REPOSITORY = "0xciye/hpnet-vbdlis-aio-tool"
ASSET_NAME = "HPNet VBDLIS AIO Tool.zip"
REMOTE_ASSET_NAME = "HPNet.VBDLIS.AIO.Tool.zip"
APP_FOLDER = "HPNET & VBDLIS Tools"
EXE_NAME = f"{APP_FOLDER}.exe"
API_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASES_API_URL = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=100"
MAX_DOWNLOAD_BYTES = 1_000_000_000
MAX_EXTRACTED_BYTES = 2_000_000_000
MAX_DOWNLOAD_SECONDS = 20 * 60
DOWNLOAD_RETRY_DELAYS = (2, 5, 15, 30)
MAX_DOWNLOAD_ATTEMPTS = len(DOWNLOAD_RETRY_DELAYS) + 1
MAX_RELEASE_NOTES_CHARS = 8_000
INSTALL_DISK_OVERHEAD = 100 * 1024 * 1024
UPDATE_CONFIG_NAME = "update_config.json"


def _semantic_version(value):
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(value).strip(), re.IGNORECASE)
    return tuple(map(int, match.groups())) if match else None


def _release_asset_url(value, tag=None):
    from urllib.parse import urlsplit
    try:
        url = urlsplit(str(value))
    except ValueError:
        return False
    prefix = f"/{REPOSITORY}/releases/download/{tag}/" if tag else f"/{REPOSITORY}/releases/download/"
    return url.scheme == "https" and url.hostname == "github.com" and url.path.startswith(prefix)


def _release_notes(value):
    notes = str(value or "").strip()
    if len(notes) > MAX_RELEASE_NOTES_CHARS:
        return notes[:MAX_RELEASE_NOTES_CHARS].rstrip() + "\n\n[Đã rút gọn]"
    return notes


def build_info():
    path = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "build_info.json"
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {"version": "development", "commit": ""}


def load_update_config():
    path = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / UPDATE_CONFIG_NAME
    try:
        config = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        config = {}
    # Tests must not open a network update worker or modal update UI.
    if os.environ.get("HPNET_TEST_MODE") == "1":
        config["enabled"] = False
    urls = os.environ.get("HPNET_UPDATE_MANIFEST_URLS", "").strip()
    public_key = os.environ.get("HPNET_UPDATE_PUBLIC_KEY_B64", "").strip()
    if urls:
        config["manifest_urls"] = [item.strip() for item in urls.split(";") if item.strip()]
        config["enabled"] = True
    if public_key:
        config["public_key"] = public_key
        config["enabled"] = True
    return config


def _windows_architecture():
    machine = platform.machine().casefold()
    return "win-arm64" if machine in {"arm64", "aarch64"} else "win-x64"


def _windows_version():
    try:
        value = sys.getwindowsversion()
        return value.major, value.minor, value.build
    except AttributeError:
        numbers = [int(item) for item in re.findall(r"\d+", platform.version())[:3]]
        return tuple((numbers + [0, 0, 0])[:3])


def _minimum_windows_version(requirement):
    value = str(requirement).strip()
    named = re.fullmatch(r"Windows\s+(10|11)(?:\s+(?:build\s+)?(\d+))?", value,
                         re.IGNORECASE)
    if named:
        family = int(named.group(1))
        build = int(named.group(2) or (22_000 if family == 11 else 10_240))
        return 10, 0, build
    numeric = re.fullmatch(r"Windows\s+(\d+)\.(\d+)(?:\.(\d+))?", value,
                           re.IGNORECASE)
    if numeric:
        return tuple(int(item or 0) for item in numeric.groups())
    raise ValueError(f"minimum_os không được hỗ trợ: {requirement}")


def _registry_value(path, name):
    if sys.platform != "win32":
        return None
    try:
        import winreg
        views = (getattr(winreg, "KEY_WOW64_64KEY", 0),
                 getattr(winreg, "KEY_WOW64_32KEY", 0))
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            for view in views:
                try:
                    with winreg.OpenKey(hive, path, 0, winreg.KEY_READ | view) as key:
                        return winreg.QueryValueEx(key, name)[0]
                except OSError:
                    continue
    except (ImportError, OSError):
        pass
    return None


def _runtime_available(requirement):
    requirement = str(requirement).strip().casefold()
    if requirement == "webview2":
        key = r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
        return bool(_registry_value(key, "pv"))
    if requirement in {"vcredist-x64", "vcredist-arm64"}:
        architecture = requirement.removeprefix("vcredist-")
        key = rf"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\{architecture}"
        return _registry_value(key, "Installed") == 1
    dotnet = re.fullmatch(r"dotnet-desktop>=(\d+)\.(\d+)", requirement)
    if dotnet:
        root = Path(os.environ.get("ProgramFiles", "")) / "dotnet/shared/Microsoft.WindowsDesktop.App"
        minimum = int(dotnet.group(1)), int(dotnet.group(2))
        try:
            versions = [tuple(map(int, match.groups())) for child in root.iterdir()
                        if child.is_dir() and
                        (match := re.match(r"^(\d+)\.(\d+)", child.name))]
        except OSError:
            versions = []
        return any(version >= minimum for version in versions)
    return False


def _check_system_compatibility(manifest, diagnostics=None, *, current_os=None,
                                runtime_checker=None):
    diagnostics = diagnostics or UpdaterDiagnostics()
    current = tuple(current_os or _windows_version())
    minimum = _minimum_windows_version(manifest.minimum_os)
    if current < minimum:
        error = UpdaterError(
            UpdateErrorCode.UNSUPPORTED_OS,
            f"Cần {manifest.minimum_os}; máy hiện tại là Windows {current[0]}.{current[1]} build {current[2]}.",
        )
        diagnostics.event("compatibility_check_complete", minimum_os=manifest.minimum_os,
                          current_os=f"{current[0]}.{current[1]}.{current[2]}",
                          result="FAILED", code=error.code.value)
        raise error
    checker = runtime_checker or _runtime_available
    requirements = [item.strip() for item in re.split(r"[;,]", manifest.required_runtime)
                    if item.strip()]
    missing = [item for item in requirements if not checker(item)]
    if missing:
        error = UpdaterError(UpdateErrorCode.REQUIRED_RUNTIME_MISSING,
                             "Thiếu: " + ", ".join(missing))
        diagnostics.event("compatibility_check_complete", minimum_os=manifest.minimum_os,
                          current_os=f"{current[0]}.{current[1]}.{current[2]}",
                          required_runtime=requirements, missing_runtime=missing,
                          result="FAILED", code=error.code.value)
        raise error
    diagnostics.event("compatibility_check_complete", minimum_os=manifest.minimum_os,
                      current_os=f"{current[0]}.{current[1]}.{current[2]}",
                      required_runtime=requirements, result="PASS")


def _check_signed_manifest(config, current_version, diagnostics=None, *, allow_current=False):
    diagnostics = diagnostics or UpdaterDiagnostics()
    urls = config.get("manifest_urls")
    if not isinstance(urls, list) or not urls or not str(config.get("public_key", "")).strip():
        raise diagnostics.failure(ValueError("Cấu hình manifest ký số chưa đầy đủ."), phase="manifest")
    timeout = float(config.get("timeout_seconds", 12))
    last_error = None
    for url in urls:
        diagnostics.event("manifest_request_start", url=url, timeout_seconds=timeout,
                          source="signed")
        try:
            request = Request(str(url), headers={
                "Accept": "application/json",
                "Cache-Control": "no-cache",
                "User-Agent": "HPNet-VBDLIS-AIO-Updater/2",
            })
            with urlopen(request, timeout=timeout) as response:
                status = getattr(response, "status", response.getcode())
                payload = json.loads(response.read(2_000_000))
            manifest = UpdateManifest.from_dict(payload)
            manifest.verify(str(config["public_key"]))
            if manifest.product != str(config.get("product", "")):
                raise ValueError("Manifest không thuộc đúng sản phẩm.")
            if manifest.channel != str(config.get("channel", "stable")):
                raise ValueError("Manifest không thuộc đúng kênh phát hành.")
            if manifest.architecture != _windows_architecture():
                raise UpdaterError(UpdateErrorCode.ARCHITECTURE_MISMATCH,
                                   f"Cần {manifest.architecture}, máy hiện tại là {_windows_architecture()}.")
            if sys.platform == "win32":
                _check_system_compatibility(manifest, diagnostics)
            diagnostics.event("manifest_http_result", url=url, status=status,
                              source="signed", signature="VALID",
                              target_version=manifest.version)
            current = SemanticVersion.parse(current_version)
            target = SemanticVersion.parse(manifest.version)
            if target < current or (target == current and not allow_current):
                diagnostics.event("update_check_complete", result="NO_UPDATE",
                                  current_version=current_version,
                                  latest_version=manifest.version)
                return None
            minimum = SemanticVersion.parse(manifest.minimum_supported_version)
            return {
                "version": manifest.version,
                "zip_url": manifest.package_url,
                "sha256": manifest.sha256.casefold(),
                "package_size": manifest.package_size,
                "required_disk_space": manifest.required_disk_space,
                "release_notes": _release_notes(manifest.release_notes),
                "release_history": [{"version": manifest.version,
                                     "release_notes": _release_notes(manifest.release_notes)}],
                "mandatory": bool(manifest.mandatory or current < minimum),
                "minimum_supported_version": manifest.minimum_supported_version,
                "minimum_launcher_version": manifest.minimum_launcher_version,
                "architecture": manifest.architecture,
                "minimum_os": manifest.minimum_os,
                "required_runtime": manifest.required_runtime,
                "manifest_url": str(url),
            }
        except UpdaterError:
            raise
        except Exception as error:
            last_error = error
            diagnostics.event("manifest_source_failed", url=url,
                              exception=type(error).__name__, detail=str(error))
    raise diagnostics.failure(last_error or ValueError("Không có nguồn manifest hợp lệ."),
                              phase="manifest")


def cleanup_legacy_previous_dirs(current=None):
    """Remove backup folders left by updater versions before direct replacement.

    Older releases moved the installation directory to either
    ``<folder>.previous`` or ``<folder>.previous-<uuid>``. The current updater
    no longer creates those folders, but they can remain after upgrading from
    an older release. Cleanup is limited to sibling directories using those
    exact legacy names and ignores failures so startup is never blocked.
    """
    if current is None:
        if not getattr(sys, "frozen", False):
            return []
        current = Path(sys.executable).resolve().parent
    current = Path(current).resolve()
    parent = current.parent
    removed = []
    try:
        candidates = list(parent.iterdir())
    except OSError:
        return removed
    prefix = f"{current.name}.previous"
    for candidate in candidates:
        if candidate == current or not candidate.is_dir() or candidate.is_symlink():
            continue
        if candidate.name != prefix and not re.fullmatch(re.escape(prefix) + r"-[0-9a-f]{32}", candidate.name, re.IGNORECASE):
            continue
        try:
            shutil.rmtree(candidate)
            removed.append(candidate)
        except OSError:
            continue
    return removed


def parse_release(payload, current_version):
    tag = str(payload.get("tag_name", "")).strip()
    remote = _semantic_version(tag)
    current = _semantic_version(current_version)
    if (not remote or payload.get("draft") or payload.get("prerelease") or
            (current is not None and remote <= current)):
        return None
    assets = {asset.get("name"): asset.get("browser_download_url") for asset in payload.get("assets", [])}
    for asset_name in (REMOTE_ASSET_NAME, ASSET_NAME):
        checksum_name = f"{asset_name}.sha256"
        if (_release_asset_url(assets.get(asset_name), tag) and
                _release_asset_url(assets.get(checksum_name), tag)):
            return {
                "version": tag,
                "zip_url": assets[asset_name],
                "checksum_url": assets[checksum_name],
                "release_notes": _release_notes(payload.get("body")),
            }
    return None


def parse_release_history(payloads, current_version, target_version):
    current = _semantic_version(current_version)
    target = _semantic_version(target_version)
    if current is None or target is None:
        return []
    history = []
    for payload in payloads if isinstance(payloads, list) else []:
        if payload.get("draft") or payload.get("prerelease"):
            continue
        tag = str(payload.get("tag_name", "")).strip()
        version = _semantic_version(tag)
        if version is None or not current < version <= target:
            continue
        history.append({"version": tag, "release_notes": _release_notes(payload.get("body"))})
    return sorted(history, key=lambda item: _semantic_version(item["version"]))


def check_for_update():
    diagnostics = UpdaterDiagnostics()
    info = build_info()
    app_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    diagnostics.environment(
        launcher_version=str(info.get("version", "development")),
        application_version=str(info.get("version", "development")),
        launcher_dir=app_dir,
        application_dir=app_dir,
    )
    current_version = info.get("version", "development")
    config = load_update_config()
    if config.get("enabled"):
        release = _check_signed_manifest(config, current_version, diagnostics)
        if release:
            diagnostics.event("update_check_complete", result="UPDATE_AVAILABLE",
                              current_version=current_version,
                              target_version=release["version"], source="signed")
        return release
    request = Request(API_URL, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "HPNet-VBDLIS-AIO-Updater",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    diagnostics.event("manifest_request_start", url=API_URL, timeout_seconds=8)
    try:
        with urlopen(request, timeout=8) as response:
            diagnostics.event("manifest_http_result", url=API_URL,
                              status=getattr(response, "status", response.getcode()))
            payload = json.loads(response.read(2_000_000))
    except Exception as error:
        raise diagnostics.failure(error, phase="manifest") from error
    release = parse_release(payload, current_version)
    if not release:
        diagnostics.event("update_check_complete", result="NO_UPDATE", current_version=current_version)
        return None
    try:
        history_request = Request(RELEASES_API_URL, headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "HPNet-VBDLIS-AIO-Updater",
            "X-GitHub-Api-Version": "2022-11-28",
        })
        with urlopen(history_request, timeout=8) as response:
            history_payload = json.loads(response.read(4_000_000))
        release["release_history"] = parse_release_history(
            history_payload, current_version, release["version"]
        ) or [{"version": release["version"], "release_notes": release["release_notes"]}]
    except (OSError, ValueError, TypeError):
        release["release_history"] = [{"version": release["version"], "release_notes": release["release_notes"]}]
    diagnostics.event("update_check_complete", result="UPDATE_AVAILABLE",
                      current_version=current_version, target_version=release["version"])
    return release


def prepare_repair(progress=None):
    """Download and stage the latest signed package, including the current version."""
    diagnostics = UpdaterDiagnostics()
    current_version = str(build_info().get("version", "development"))
    config = load_update_config()
    if not config.get("enabled"):
        raise diagnostics.failure(
            ValueError("Chế độ sửa chữa cần nguồn cập nhật ký số được bật."), phase="manifest")
    release = _check_signed_manifest(
        config, current_version, diagnostics, allow_current=True)
    if not release:
        raise diagnostics.failure(
            ValueError("Máy đang dùng phiên bản mới hơn nguồn sửa chữa chính thức."),
            phase="manifest",
        )
    diagnostics.event("repair_prepare", current_version=current_version,
                      target_version=release["version"])
    return {"app": download_update(release, progress), "version": release["version"]}


def fetch_latest_version():
    """Return the latest published tag for display in the desktop launcher."""
    diagnostics = UpdaterDiagnostics()
    request = Request(API_URL, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "HPNet-VBDLIS-AIO-Updater",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    diagnostics.event("latest_version_request_start", url=API_URL, timeout_seconds=8)
    try:
        with urlopen(request, timeout=8) as response:
            diagnostics.event("latest_version_http_result", url=API_URL,
                              status=getattr(response, "status", response.getcode()))
            payload = json.loads(response.read(2_000_000))
    except Exception as error:
        raise diagnostics.failure(error, phase="manifest") from error
    tag = str(payload.get("tag_name", "")).strip()
    if not tag or payload.get("draft") or payload.get("prerelease"):
        return None
    return tag


def _download(url, target, limit=MAX_DOWNLOAD_BYTES, progress=None):
    diagnostics = UpdaterDiagnostics()
    resume_path = target.with_name(target.name + ".resume.json")
    url_hash = hashlib.sha256(str(url).encode("utf-8")).hexdigest()
    try:
        resume = json.loads(resume_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, TypeError):
        resume = {}
    if target.exists() and resume.get("url_hash") != url_hash:
        target.unlink(missing_ok=True)
        resume_path.unlink(missing_ok=True)
        resume = {}
    total = target.stat().st_size if target.exists() else 0
    started = time.monotonic()
    last_error = None
    diagnostics.event("download_start", url=url, target=target, existing_bytes=total,
                      maximum_bytes=limit, attempts=MAX_DOWNLOAD_ATTEMPTS)
    for attempt in range(1, MAX_DOWNLOAD_ATTEMPTS + 1):
        headers = {"User-Agent": "HPNet-VBDLIS-AIO-Updater"}
        if total:
            headers["Range"] = f"bytes={total}-"
            validator = resume.get("etag") or resume.get("last_modified")
            if validator:
                headers["If-Range"] = str(validator)
        request = Request(url, headers=headers)
        try:
            with urlopen(request, timeout=30) as response:
                status = getattr(response, "status", response.getcode())
                resumed = total > 0 and status == 206
                if total and not resumed:
                    total = 0
                    resume = {}
                    resume_path.unlink(missing_ok=True)
                content_range = str(response.headers.get("Content-Range", ""))
                range_match = re.fullmatch(r"bytes\s+(\d+)-(\d+)/(\d+|\*)", content_range,
                                           re.IGNORECASE)
                if status == 206 and not resumed:
                    resumed = bool(range_match and total == 0 and int(range_match.group(1)) == 0)
                if resumed:
                    response_validator = (response.headers.get("ETag") or
                                          response.headers.get("Last-Modified"))
                    previous_validator = resume.get("etag") or resume.get("last_modified")
                    start = int(range_match.group(1)) if range_match else -1
                    end = int(range_match.group(2)) if range_match else -1
                    declared = (int(range_match.group(3)) if range_match and
                                range_match.group(3) != "*" else 0)
                    reported_length = int(response.headers.get("Content-Length", "0") or 0)
                    valid_range = bool(range_match and start == total and end >= start and
                                       (not declared or end < declared) and
                                       (not reported_length or reported_length == end - start + 1))
                    valid_validator = not (previous_validator and response_validator and
                                           previous_validator != response_validator)
                    if not valid_range or not valid_validator:
                        diagnostics.event("download_resume_rejected", url=url, attempt=attempt,
                                          content_range=content_range,
                                          validator_changed=not valid_validator)
                        target.unlink(missing_ok=True)
                        resume_path.unlink(missing_ok=True)
                        total = 0
                        resume = {}
                        raise ConnectionError("Máy chủ trả dữ liệu resume không khớp file đang tải.")
                elif status == 206:
                    target.unlink(missing_ok=True)
                    resume_path.unlink(missing_ok=True)
                    total = 0
                    resume = {}
                    raise ConnectionError("Máy chủ trả Content-Range không hợp lệ.")
                remaining = int(response.headers.get("Content-Length", "0") or 0)
                declared_total = (int(range_match.group(3))
                                  if range_match and range_match.group(3) != "*" else 0)
                expected_total = declared_total or (total + remaining if remaining else 0)
                diagnostics.event("download_http_result", url=url, attempt=attempt, status=status,
                                  resumed=resumed, expected_bytes=expected_total)
                if expected_total > limit:
                    raise ValueError("Bản cập nhật vượt quá giới hạn dung lượng an toàn.")
                resume = {
                    "url_hash": url_hash,
                    "etag": str(response.headers.get("ETag", "")),
                    "last_modified": str(response.headers.get("Last-Modified", "")),
                    "expected_total": expected_total,
                }
                temporary_resume = resume_path.with_suffix(resume_path.suffix + ".tmp")
                temporary_resume.write_text(json.dumps(resume), encoding="utf-8")
                os.replace(temporary_resume, resume_path)
                if progress:
                    progress(total, expected_total)
                with target.open("ab" if resumed else "wb") as output:
                    while chunk := response.read(1024 * 1024):
                        total += len(chunk)
                        if total > limit:
                            raise ValueError("Bản cập nhật vượt quá giới hạn dung lượng an toàn.")
                        if time.monotonic() - started > MAX_DOWNLOAD_SECONDS:
                            raise TimeoutError("Tải bản cập nhật quá 20 phút. Hãy kiểm tra mạng rồi thử lại.")
                        output.write(chunk)
                        if progress:
                            progress(total, expected_total)
                if expected_total and total != expected_total:
                    raise ConnectionError("Máy chủ ngắt dữ liệu trước khi tải xong.")
                resume_path.unlink(missing_ok=True)
                diagnostics.event("download_complete", url=url, bytes=total,
                                  elapsed_seconds=round(time.monotonic() - started, 3))
                return
        except ValueError:
            raise
        except TimeoutError as error:
            if str(error).startswith("Tải bản cập nhật"):
                raise
            last_error = error
            total = target.stat().st_size if target.exists() else 0
            if attempt < MAX_DOWNLOAD_ATTEMPTS:
                delay = DOWNLOAD_RETRY_DELAYS[attempt - 1]
                diagnostics.event("download_retry", url=url, attempt=attempt,
                                  exception=type(error).__name__, downloaded_bytes=total,
                                  delay_seconds=delay)
                time.sleep(delay)
        except (IncompleteRead, OSError, URLError) as error:
            last_error = error
            if isinstance(error, HTTPError) and error.code == 416:
                target.unlink(missing_ok=True)
                resume_path.unlink(missing_ok=True)
            total = target.stat().st_size if target.exists() else 0
            if attempt < MAX_DOWNLOAD_ATTEMPTS:
                delay = DOWNLOAD_RETRY_DELAYS[attempt - 1]
                diagnostics.event("download_retry", url=url, attempt=attempt,
                                  exception=type(error).__name__, downloaded_bytes=total,
                                  delay_seconds=delay)
                time.sleep(delay)
    failure = ConnectionError(
        f"Mạng bị ngắt khi tải bản cập nhật. Đã thử lại {MAX_DOWNLOAD_ATTEMPTS} lần; hãy kiểm tra mạng rồi thử lại."
    )
    raise diagnostics.failure(last_error or failure, phase="download") from last_error


def _safe_extract(archive, destination, expected_version=None):
    with ZipFile(archive) as package:
        extracted_size = 0
        for item in package.infolist():
            path = PurePosixPath(item.filename.replace("\\", "/"))
            mode = item.external_attr >> 16
            extracted_size += item.file_size
            if (not path.parts or path.is_absolute() or ".." in path.parts or
                    ":" in path.parts[0] or mode & 0o170000 == 0o120000 or
                    extracted_size > MAX_EXTRACTED_BYTES):
                raise ValueError("ZIP cập nhật chứa đường dẫn không an toàn.")
        package.extractall(destination)
    app = destination / APP_FOLDER
    if not (app / EXE_NAME).is_file():
        raise ValueError("ZIP cập nhật không có đúng cấu trúc ứng dụng.")
    if expected_version:
        try:
            metadata = json.loads((app / "_internal/build_info.json").read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            raise ValueError("ZIP cập nhật thiếu thông tin phiên bản hợp lệ.")
        if metadata.get("version") != expected_version or metadata.get("repository") != REPOSITORY:
            raise ValueError("ZIP cập nhật không khớp phiên bản hoặc kho phát hành.")
    return app


def download_update(release, progress=None):
    diagnostics = UpdaterDiagnostics()
    version = re.sub(r"[^0-9A-Za-z._-]", "_", str(release.get("version", "unknown")))
    data_root = updater_data_dir()
    root = data_root / "Downloads" / version
    staging = data_root / "Staging" / version
    root.mkdir(parents=True, exist_ok=True)
    required = int(release.get("required_disk_space") or 0)
    available = shutil.disk_usage(data_root).free
    if required and available < required:
        raise diagnostics.failure(UpdaterError(
            UpdateErrorCode.DISK_FULL,
            f"Cần {required / 1024 / 1024:.0f} MB, hiện còn {available / 1024 / 1024:.0f} MB.",
        ), phase="download")
    if staging.exists():
        if staging.is_symlink():
            raise diagnostics.failure(ValueError("Thư mục staging không an toàn."), phase="extract")
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    archive = root / ASSET_NAME
    checksum = root / f"{ASSET_NAME}.sha256"
    diagnostics.event("update_download_prepare", target_version=release.get("version"),
                      download_directory=root, staging_directory=staging,
                      package_url=release.get("zip_url"), available_disk_space=available,
                      required_disk_space=required)
    phase = "download"
    try:
        package_size = int(release.get("package_size") or 0)
        if archive.exists() and package_size and archive.stat().st_size > package_size:
            archive.unlink()
        if not (archive.exists() and package_size and archive.stat().st_size == package_size):
            _download(release["zip_url"], archive, progress=progress)
        elif progress:
            progress(package_size, package_size)
        if package_size and archive.stat().st_size != package_size:
            raise UpdaterError(UpdateErrorCode.DOWNLOAD_CORRUPTED,
                               f"Cần {package_size} byte, nhận {archive.stat().st_size} byte.")
        expected = str(release.get("sha256", "")).casefold()
        if not expected:
            _download(release["checksum_url"], checksum, 4096)
            expected = checksum.read_text(encoding="ascii").strip().split()[0].lower()
        digest = hashlib.sha256()
        with archive.open("rb") as source:
            while chunk := source.read(1024 * 1024):
                digest.update(chunk)
        actual = digest.hexdigest()
        if len(expected) != 64 or expected != actual:
            raise ValueError("Mã SHA-256 của bản cập nhật không khớp.")
        diagnostics.event("checksum_verified", algorithm="SHA-256", package_size=archive.stat().st_size,
                          target_version=release.get("version"))
        phase = "extract"
        app = _safe_extract(archive, staging, release["version"])
        diagnostics.event("extraction_complete", target_version=release.get("version"), staged_app=app)
        return app
    except Exception as error:
        converted = diagnostics.failure(error, phase=phase)
        shutil.rmtree(staging, ignore_errors=True)
        if converted.code in {UpdateErrorCode.CHECKSUM_MISMATCH,
                              UpdateErrorCode.DOWNLOAD_CORRUPTED}:
            archive.unlink(missing_ok=True)
        raise converted from error


def _directory_size(path):
    return sum(item.stat().st_size for item in Path(path).rglob("*") if item.is_file())


def launch_installer(new_app, expected_version=None):
    diagnostics = UpdaterDiagnostics()
    if not getattr(sys, "frozen", False):
        error = RuntimeError("Chỉ cập nhật tự động trên bản ứng dụng đã đóng gói.")
        raise diagnostics.failure(error, phase="replace") from error
    current = Path(sys.executable).resolve().parent
    parent = current.parent
    if current == parent or not (current / EXE_NAME).is_file() or not (current / "_internal").is_dir():
        raise RuntimeError("Thư mục ứng dụng thiếu file cần thiết. Hãy giải nén đầy đủ bản tải xuống rồi thử lại.")
    required_install_space = _directory_size(new_app) + INSTALL_DISK_OVERHEAD
    available_install_space = shutil.disk_usage(parent).free
    diagnostics.event("install_disk_space_check", install_directory=parent,
                      required_disk_space=required_install_space,
                      available_disk_space=available_install_space)
    if available_install_space < required_install_space:
        raise UpdaterError(
            UpdateErrorCode.DISK_FULL,
            f"Ổ cài đặt cần {required_install_space / 1024 / 1024:.0f} MB, "
            f"hiện còn {available_install_space / 1024 / 1024:.0f} MB.",
        )
    bootstrapper_source = Path(new_app) / "_internal" / "HPNet Updater.exe"
    if bootstrapper_source.is_file():
        try:
            bootstrapper_dir = updater_data_dir() / "bin" / str(expected_version or "unknown")
            bootstrapper_dir.mkdir(parents=True, exist_ok=True)
            bootstrapper = bootstrapper_dir / "HPNet Updater.exe"
            temporary = bootstrapper.with_suffix(".copying")
            shutil.copy2(bootstrapper_source, temporary)
            os.replace(temporary, bootstrapper)
            creationflags = (getattr(subprocess, "CREATE_NO_WINDOW", 0) |
                             getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) |
                             getattr(subprocess, "DETACHED_PROCESS", 0))
            subprocess.Popen([
                str(bootstrapper), "--wait-pid", str(os.getpid()),
                "--current", str(current), "--staged", str(new_app),
                "--current-version", str(build_info().get("version", "unknown")),
                "--target-version", str(expected_version or ""),
                "--required-disk-space", str(required_install_space),
            ], cwd=str(parent), creationflags=creationflags, close_fds=True)
            diagnostics.event("external_bootstrapper_started", target_version=expected_version,
                              current_app=current, staged_app=new_app, updater=bootstrapper)
            return
        except OSError as error:
            raise diagnostics.failure(error, phase="replace") from error
    probe = parent / f".hpnet-update-write-test-{os.getpid()}"
    try:
        probe.write_text("ok", encoding="ascii")
        probe.unlink()
    except OSError as error:
        raise diagnostics.failure(error, phase="replace") from error
    script_fd, script_name = tempfile.mkstemp(prefix="hpnet-vbdlis-installer-", suffix=".ps1")
    os.close(script_fd)
    script_path = Path(script_name)
    script_path.write_text(r'''param([int]$AppPid,[string]$Current,[string]$NewApp,[string]$Exe,[string]$Version,[switch]$SkipLaunch)
$ErrorActionPreference = 'Stop'
$parent = Split-Path -Parent $Current
$log = Join-Path $env:TEMP 'hpnet-vbdlis-update.log'
function Write-UpdateLog([string]$Message) {
    "$(Get-Date -Format o) $Message" | Add-Content -LiteralPath $log -Encoding utf8
}
function Copy-UserState([string]$OldApp) {
    $stateBase = Join-Path $env:LOCALAPPDATA 'HPNet VBDLIS AIO Tool'
    $tools = @(
        @('Downloader','Downloader\HPNet PDF Downloader - VNEID APP',@('cau_hinh.json','du_lieu_dang_nhap_vneid')),
        @('Upload','Upload\HPNet Upload VB Du Thao - VNEID APP',@('cau_hinh.json','profiles.json','du_lieu_dang_nhap_vneid','nhat_ky','trang_thai_da_up.json')),
        @('Duyet','Duyet\HPNet Duyet VB Du Thao - VNEID APP',@('cau_hinh.json','profiles.json','du_lieu_dang_nhap_vneid','nhat_ky','ket_qua_quet_moi_nhat.json'))
    )
    foreach ($tool in $tools) {
        $destinationRoot = Join-Path $stateBase $tool[0]
        New-Item -ItemType Directory -Force -Path $destinationRoot | Out-Null
        $legacyRoot = Join-Path (Join-Path $OldApp '_internal\nodes_tools') $tool[1]
        foreach ($name in $tool[2]) {
            $source = Join-Path $legacyRoot $name; $destination = Join-Path $destinationRoot $name
            if ((Test-Path -LiteralPath $source) -and -not (Test-Path -LiteralPath $destination)) {
                Copy-Item -LiteralPath $source -Destination $destination -Recurse
            }
        }
    }
}
Write-UpdateLog "installer started pid=$AppPid current=$Current new=$NewApp"
for ($wait = 1; $wait -le 50; $wait++) {
    if (-not (Get-Process -Id $AppPid -ErrorAction SilentlyContinue)) { break }
    Start-Sleep -Milliseconds 200
}
if (Get-Process -Id $AppPid -ErrorAction SilentlyContinue) {
    Write-UpdateLog "launcher did not exit after 10 seconds; stopping pid=$AppPid"
    Stop-Process -Id $AppPid -Force -ErrorAction SilentlyContinue
}
Start-Sleep -Milliseconds 1200
function Stop-AppProcesses([string]$Root,[int]$KeepPid) {
    # Các công cụ HPNet chạy Node.js nằm trong _internal. Windows sẽ khóa
    # node.exe nếu còn tiến trình con, khiến việc thay thư mục cài đặt thất bại.
    $rootFull = [IO.Path]::GetFullPath($Root).TrimEnd('\') + '\'
    for ($round = 1; $round -le 10; $round++) {
        $stopped = 0
        try {
            $processes = @(Get-CimInstance Win32_Process -ErrorAction Stop)
        } catch {
            Write-UpdateLog "cannot enumerate app processes: $($_.Exception.Message)"
            $processes = @()
        }
        foreach ($item in $processes) {
            if ([int]$item.ProcessId -eq $KeepPid) { continue }
            $path = [string]$item.ExecutablePath
            if (-not $path -or -not $path.StartsWith($rootFull, [StringComparison]::OrdinalIgnoreCase)) { continue }
            try {
                Stop-Process -Id ([int]$item.ProcessId) -Force -ErrorAction Stop
                $stopped++
                Write-UpdateLog "stopped app process pid=$($item.ProcessId) path=$path"
            } catch {
                Write-UpdateLog "cannot stop app process pid=$($item.ProcessId): $($_.Exception.Message)"
            }
        }
        if ($stopped -eq 0) { break }
        Start-Sleep -Milliseconds 300
    }
}
Stop-AppProcesses $Current $AppPid
Copy-UserState $Current
for ($attempt = 1; $attempt -le 20; $attempt++) {
    try {
        $metadataPath = Join-Path $NewApp '_internal\build_info.json'
        if (-not (Test-Path -LiteralPath $metadataPath)) { throw 'Bản cập nhật thiếu thông tin phiên bản.' }
        $metadata = Get-Content -LiteralPath $metadataPath -Raw -Encoding utf8 | ConvertFrom-Json
        if ($Version -and [string]$metadata.version -ne $Version) { throw "Bản cập nhật không đúng phiên bản yêu cầu: $($metadata.version)." }
        # Thay trực tiếp thư mục cài đặt; không tạo bản sao .previous.
        if (Test-Path -LiteralPath $Current) { Remove-Item -LiteralPath $Current -Recurse -Force }
        if (-not (Test-Path -LiteralPath $NewApp)) { throw 'Không còn thư mục cập nhật tạm.' }
        Move-Item -LiteralPath $NewApp -Destination $Current
        Write-UpdateLog "install succeeded attempt=$attempt version=$($metadata.version)"
        if (-not $SkipLaunch) {
            Start-Process -FilePath (Join-Path $Current $Exe) -WorkingDirectory $Current -WindowStyle Hidden
        }
        exit 0
    } catch {
        Write-UpdateLog "attempt=$attempt error=$($_.Exception.Message)"
        Start-Sleep -Milliseconds 750
    }
}
Write-UpdateLog 'install failed after 20 attempts'
throw 'Không thể thay thế bản cài đặt sau 20 lần thử.'
''', encoding="utf-8-sig")
    subprocess.Popen([
        "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
        "-File", str(script_path), "-AppPid", str(os.getpid()), "-Current", str(current),
        "-NewApp", str(new_app), "-Exe", EXE_NAME, "-Version", str(expected_version or ""),
    ], cwd=str(parent), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    diagnostics.event("external_installer_started", target_version=expected_version,
                      current_app=current, staged_app=new_app, installer=script_path)
