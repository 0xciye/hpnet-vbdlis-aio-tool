"""Activate custom/generated production keys with the real Windows client code."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from license_client import LicenseClient  # noqa: E402


def main() -> int:
    config = json.loads((ROOT / "src" / "license_config.json").read_text(encoding="utf-8-sig"))
    keys = {
        "custom": os.environ.get("HPNET_E2E_CUSTOM_KEY", "").strip(),
        "generated": os.environ.get("HPNET_E2E_GENERATED_KEY", "").strip(),
    }
    if not all(keys.values()):
        raise SystemExit("Set HPNET_E2E_CUSTOM_KEY and HPNET_E2E_GENERATED_KEY.")
    base = ROOT / ".codex-qa" / "license-sync-smoke"
    results = []
    for kind, key in keys.items():
        data_dir = base / kind
        online = LicenseClient(config=config, data_dir=data_dir, app_version="2.2.0",
                               launcher_version="2.2.0").activate(key)
        restarted = LicenseClient(config=config, data_dir=data_dir, app_version="2.2.0",
                                  launcher_version="2.2.0").cached_status()
        results.append({"kind": kind, "online": online.source,
                        "restart": restarted.source, "stored": True})
    print(json.dumps(results, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
