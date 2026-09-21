import argparse
import base64
from pathlib import Path
from zipfile import ZipFile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tools.sign_update_manifest import create_manifest
from update_manifest import UpdateManifest


def test_release_manifest_is_signed_and_sizes_include_extracted_install(tmp_path, monkeypatch):
    package = tmp_path / "app.zip"
    with ZipFile(package, "w") as archive:
        archive.writestr("app/file.bin", b"x" * 1024)
    notes = tmp_path / "notes.md"
    notes.write_text("Bản production.", encoding="utf-8")
    private = Ed25519PrivateKey.generate()
    raw = private.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                serialization.NoEncryption())
    monkeypatch.setenv("UPDATE_SIGNING_PRIVATE_KEY_B64", base64.b64encode(raw).decode())
    payload = create_manifest(argparse.Namespace(
        package=package, package_url="https://github.com/example/releases/download/v1.2.3/app.zip",
        notes_file=notes, version="1.2.3", product="HPNET-VBDLIS", channel="stable",
        minimum_launcher_version="1.0.0", minimum_supported_version="1.0.0",
        mandatory=False, architecture="win-x64", minimum_os="Windows 10",
        required_runtime="", private_key_env="UPDATE_SIGNING_PRIVATE_KEY_B64",
    ))
    manifest = UpdateManifest.from_dict(payload)
    public = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    manifest.verify(base64.b64encode(public).decode())
    assert manifest.package_size == package.stat().st_size
    assert manifest.required_disk_space >= manifest.package_size + 2 * 1024
    assert manifest.release_notes == "Bản production."
