"""Validate a signed production manifest, HTTPS download, staging, install and rollback."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

from auto_update import ASSET_NAME, _check_signed_manifest, download_update  # noqa: E402
from run_updater_e2e import run as run_installer  # noqa: E402


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def run(manifest_url: str, public_key: str, current_version: str,
        channel: str = "internal") -> dict:
    previous_localappdata = os.environ.get("LOCALAPPDATA")
    with TemporaryDirectory(prefix="hpnet-network-update-e2e-") as temporary:
        root = Path(temporary)
        os.environ["LOCALAPPDATA"] = str(root / "local-app-data")
        try:
            config = {
                "enabled": True, "product": "HPNET-VBDLIS", "channel": channel,
                "manifest_urls": [manifest_url], "public_key": public_key,
                "timeout_seconds": 30,
            }
            release = _check_signed_manifest(config, current_version)
            if not release:
                raise RuntimeError(f"Production manifest did not offer the {channel} release.")
            staged = download_update(release)
            archive = (root / "local-app-data" / "HPNet VBDLIS AIO Tool" / "Updater" /
                       "Downloads" / release["version"] / ASSET_NAME)
            if sha256(archive) != release["sha256"]:
                raise AssertionError("Downloaded archive changed after updater verification.")
            install = run_installer(staged, work_root=root)
            return {
                "status": "PASS", "version": release["version"], "channel": channel,
                "manifest_signature": "VALID", "https_download": "SUCCESS",
                "download_sha256": "VALID", "staging": "SUCCESS",
                "install": install["normal_install"],
                "rollback": install["failed_health_check"],
                "locked_file": install["locked_file"],
                "frozen_bootstrapper": install["frozen_bootstrapper"],
            }
        finally:
            if previous_localappdata is None:
                os.environ.pop("LOCALAPPDATA", None)
            else:
                os.environ["LOCALAPPDATA"] = previous_localappdata


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest-url", default=(
        "https://license.ciyetools.me/api/v1/updates/HPNET-VBDLIS/internal/manifest"))
    parser.add_argument("--config", type=Path, default=ROOT / "src" / "update_config.json")
    parser.add_argument("--current-version", default="1.3.14")
    parser.add_argument("--channel", choices=("stable", "beta", "internal"), default="internal")
    args = parser.parse_args()
    public_key = json.loads(args.config.read_text(encoding="utf-8-sig"))["public_key"]
    print(json.dumps(run(args.manifest_url, public_key, args.current_version, args.channel),
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
