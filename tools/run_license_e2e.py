"""Run the commercial-license customer scenario against a real HTTPS server."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urljoin
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from license_client import LicenseClient, LicenseClientError, LicenseErrorCode  # noqa: E402


def post_json(url: str, payload: dict, timeout: float = 20) -> dict:
    request = Request(url, data=json.dumps(payload).encode("utf-8"), method="POST",
                      headers={"Content-Type": "application/json", "Accept": "application/json",
                               "User-Agent": "HPNet-License-E2E/1"})
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read(2_000_000))
    except HTTPError as error:
        try:
            detail = json.loads(error.read(1_000_000)).get("detail", {})
        except (OSError, ValueError):
            detail = {}
        raise LicenseClientError(str(detail.get("code", "LICENSE_SERVER_ERROR")),
                                 str(detail.get("message", "License API rejected the request."))) from error


def run(server_url: str, product_code: str, public_key: str, license_key: str,
        version: str) -> dict:
    if os.name != "nt":
        raise RuntimeError("This validation must run on Windows to exercise DPAPI.")
    config = {"enabled": True, "server_url": server_url, "public_key": public_key,
              "product_code": product_code, "timeout_seconds": 20}
    with ExitStack() as stack:
        clients = []
        for index in range(1, 5):
            directory = Path(stack.enter_context(TemporaryDirectory(prefix=f"hpnet-e2e-pc{index:02d}-")))
            clients.append(LicenseClient(config=config, data_dir=directory,
                                         app_version=version, launcher_version=version))

        used = []
        for client in clients[:3]:
            used.append(client.activate(license_key).claims["seat_used"])
        if used != [1, 2, 3]:
            raise AssertionError(f"Unexpected seat allocation: {used}")

        try:
            clients[3].activate(license_key)
        except LicenseClientError as error:
            if error.code != "SEAT_LIMIT_REACHED":
                raise
        else:
            raise AssertionError("PC04 unexpectedly activated while all three seats were occupied.")

        post_json(urljoin(server_url.rstrip("/") + "/", "api/v1/license/deactivate"), {
            "license_key": license_key, "device_id": clients[1].device_id(),
        })
        pc04 = clients[3].activate(license_key)
        if pc04.claims["seat_used"] != 3:
            raise AssertionError("PC04 did not take the released third seat.")

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from launcher import ToolLauncher
        app = QApplication.instance() or QApplication(["hpnet-license-e2e", "-platform", "offscreen"])
        launcher = ToolLauncher()
        launcher.license_client = clients[0]
        launcher.license_status = clients[0].cached_status()
        launcher._update_license_label()
        if launcher.license_status.claims["organization_name"] not in launcher.license_status_label.text():
            raise AssertionError("Launcher did not display the licensed organization.")
        if not launcher.ensure_license():
            raise AssertionError("Launcher blocked a valid signed license.")
        launcher.close()
        app.processEvents()

        original_transport = clients[0].transport

        def offline(*_args, **_kwargs):
            raise LicenseClientError(LicenseErrorCode.NETWORK_ERROR, "offline", network=True)

        clients[0].transport = offline
        offline_status = clients[0].activate()
        clients[0].transport = original_transport
        if offline_status.source != "OFFLINE":
            raise AssertionError("Signed cached lease was not accepted offline.")
        if not clients[0].report_update_status("CHECK", old_version=version,
                                               target_version=version):
            raise AssertionError("Update telemetry was not accepted.")

        return {
            "status": "PASS", "organization": pc04.claims["organization_name"],
            "seat_sequence": used, "pc04_initial": "SEAT_LIMIT_REACHED",
            "pc02": "DEACTIVATED", "pc04_final": "SUCCESS",
            "offline_lease": "SUCCESS", "dpapi_cache": "SUCCESS",
            "launcher_gate": "SUCCESS", "telemetry": "SUCCESS",
            "license_key": "REDACTED",
        }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=ROOT / "src" / "license_config.json")
    parser.add_argument("--version", default="1.3.14")
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8-sig"))
    key = os.environ.get("HPNET_E2E_LICENSE_KEY", "").strip()
    if not key:
        raise SystemExit("Set HPNET_E2E_LICENSE_KEY for the disposable validation license.")
    result = run(str(config["server_url"]), str(config["product_code"]),
                 str(config["public_key"]), key, args.version)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
