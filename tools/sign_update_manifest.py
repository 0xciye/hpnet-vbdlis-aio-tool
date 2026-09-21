"""Create and self-verify the signed update manifest published with a release."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from update_manifest import UpdateManifest


def package_metadata(package: Path) -> tuple[int, int, str]:
    size = package.stat().st_size
    with ZipFile(package) as archive:
        extracted = sum(item.file_size for item in archive.infolist() if not item.is_dir())
        if archive.testzip() is not None:
            raise ValueError("ZIP cập nhật bị hỏng.")
    required = size + extracted * 2 + 100 * 1024 * 1024
    with package.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return size, required, digest


def create_manifest(args: argparse.Namespace) -> dict:
    try:
        private_raw = base64.b64decode(os.environ[args.private_key_env], validate=True)
        private = Ed25519PrivateKey.from_private_bytes(private_raw)
    except (KeyError, ValueError, TypeError) as error:
        raise ValueError(f"{args.private_key_env} thiếu hoặc không phải Ed25519 private key.") from error
    size, required, digest = package_metadata(args.package)
    payload = {
        "product": args.product,
        "channel": args.channel,
        "version": args.version,
        "minimum_launcher_version": args.minimum_launcher_version,
        "minimum_supported_version": args.minimum_supported_version,
        "mandatory": args.mandatory,
        "release_date": datetime.now(timezone.utc).isoformat(),
        "package_url": args.package_url,
        "package_size": size,
        "sha256": digest,
        "signature": base64.b64encode(b"\0" * 64).decode("ascii"),
        "release_notes": args.notes_file.read_text(encoding="utf-8-sig"),
        "required_disk_space": required,
        "architecture": args.architecture,
        "minimum_os": args.minimum_os,
        "required_runtime": args.required_runtime,
    }
    unsigned = UpdateManifest.from_dict(payload)
    payload["signature"] = base64.b64encode(private.sign(unsigned.signed_payload())).decode("ascii")
    manifest = UpdateManifest.from_dict(payload)
    public = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    manifest.verify(base64.b64encode(public).decode("ascii"))
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--package-url", required=True)
    parser.add_argument("--notes-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--product", default="HPNET-VBDLIS")
    parser.add_argument("--channel", choices=("stable", "beta", "internal"), default="stable")
    parser.add_argument("--minimum-launcher-version", default="0.0.0")
    parser.add_argument("--minimum-supported-version", default="0.0.0")
    parser.add_argument("--mandatory", action="store_true")
    parser.add_argument("--architecture", choices=("win-x64", "win-arm64"), default="win-x64")
    parser.add_argument("--minimum-os", default="Windows 10")
    parser.add_argument(
        "--required-runtime", default="",
        help="Danh sách phân tách bằng dấu chấm phẩy: webview2, vcredist-x64, "
             "vcredist-arm64, dotnet-desktop>=8.0",
    )
    parser.add_argument("--private-key-env", default="UPDATE_SIGNING_PRIVATE_KEY_B64")
    args = parser.parse_args(argv)
    payload = create_manifest(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"SIGNED_MANIFEST_PASS: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
