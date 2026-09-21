"""Publish real artifacts to the internal channel through the production admin UI."""
from __future__ import annotations

import argparse
from http.cookiejar import CookieJar
import json
import mimetypes
from pathlib import Path
import re
import secrets
import ssl
import subprocess
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, HTTPSHandler, Request, build_opener


ROOT = Path(__file__).resolve().parents[1]


def fixture(ssh_key: Path, mode: str, username: str, password: str) -> dict:
    command = ["ssh", "-i", str(ssh_key), "-o", "BatchMode=yes",
               "root@160.191.50.191",
               "cd /opt/hpnet-license-platform/server && docker compose --env-file ../.env "
               f"exec -T api python -m server.ops.release_e2e_fixture {mode}"]
    result = subprocess.run(command, input=json.dumps({"username": username, "password": password}),
                            text=True, capture_output=True, timeout=60)
    if result.returncode:
        raise RuntimeError(f"Fixture {mode} failed (exit {result.returncode}).")
    return json.loads(result.stdout)


def multipart(fields: dict[str, str], files: dict[str, tuple[str, Path]]) -> tuple[bytes, str]:
    boundary = "----HPNetE2E" + secrets.token_hex(16)
    body = bytearray()
    for name, value in fields.items():
        body.extend(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n"
                    f"{value}\r\n".encode())
    for name, (filename, path) in files.items():
        body.extend(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"; "
                    f"filename=\"{filename}\"\r\nContent-Type: "
                    f"{mimetypes.guess_type(filename)[0] or 'application/octet-stream'}\r\n\r\n".encode())
        body.extend(path.read_bytes())
        body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode())
    return bytes(body), f"multipart/form-data; boundary={boundary}"


def run(base_url: str, ssh_key: Path, installer: Path, package: Path, version: str) -> dict:
    username = "e2e-release-" + secrets.token_hex(6)
    password = "E2E!" + secrets.token_urlsafe(30) + "Aa9"
    prepared = False
    try:
        fixture(ssh_key, "prepare", username, password)
        prepared = True
        opener = build_opener(HTTPCookieProcessor(CookieJar()), HTTPSHandler(context=ssl.create_default_context()))
        login = urlencode({"username": username, "password": password}).encode()
        response = opener.open(Request(base_url + "/admin/login", data=login, method="POST"), timeout=30)
        if response.geturl() != base_url + "/admin":
            raise RuntimeError("Production admin login did not reach the dashboard.")
        page = opener.open(base_url + "/admin/releases", timeout=30).read().decode()
        csrf = re.search(r'name="csrf" value="([a-f0-9]+)"', page)
        product = re.search(r'id="product_id"[\s\S]*?<option value="">[\s\S]*?</option>'
                            r'<option value="([^"]+)"', page)
        if not csrf or not product:
            raise RuntimeError("Release page is missing CSRF or product selection.")
        body, content_type = multipart({
            "csrf": csrf.group(1), "product_id": product.group(1), "version": version,
            "channel": "internal", "minimum_supported_version": "1.3.14",
            "minimum_launcher_version": "1.3.14", "mandatory": "false",
            "release_notes": "Kiểm thử nội bộ: HTTPS, chữ ký, checksum, staging và rollback.",
            "action": "publish",
        }, {
            "installer": (f"HPNet-Setup-{version}-x64.exe", installer),
            "update_package": (f"HPNet-Update-{version}.zip", package),
        })
        upload = opener.open(Request(base_url + "/admin/releases", data=body, method="POST",
                                     headers={"Content-Type": content_type}), timeout=300)
        if "Phiên bản phần mềm" not in upload.read().decode():
            raise RuntimeError("Admin release page did not render after upload.")
        return {"status": "PASS", "version": version, "channel": "internal",
                "installer_bytes": installer.stat().st_size, "package_bytes": package.stat().st_size,
                "temporary_admin": "REMOVED"}
    finally:
        if prepared:
            fixture(ssh_key, "cleanup", username, password)
        password = ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="https://license.ciyetools.me")
    parser.add_argument("--ssh-key", type=Path, default=Path.home() / ".ssh" / "hpnet_vps")
    parser.add_argument("--installer", type=Path, required=True)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.base_url.rstrip("/"), args.ssh_key, args.installer,
                         args.package, args.version), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
