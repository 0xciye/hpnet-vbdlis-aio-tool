"""Render the local account UI in real headless Chrome at desktop and mobile sizes."""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.request import Request, urlopen

import websockets


ROOT = Path(__file__).resolve().parents[1]
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
PORT = 9223


def _json(url: str, *, method: str = "GET") -> dict | list:
    with urlopen(Request(url, method=method), timeout=3) as response:
        return json.loads(response.read())


async def _render(websocket_url: str, *, width: int, height: int, output: Path) -> dict:
    next_id = 0
    async with websockets.connect(websocket_url, max_size=20_000_000) as socket:
        async def call(method: str, params: dict | None = None) -> dict:
            nonlocal next_id
            next_id += 1
            request_id = next_id
            await socket.send(json.dumps({"id": request_id, "method": method,
                                          "params": params or {}}))
            while True:
                message = json.loads(await socket.recv())
                if message.get("id") == request_id:
                    if "error" in message:
                        raise RuntimeError(message["error"])
                    return message.get("result", {})

        await call("Network.enable")
        await call("Network.setCookie", {
            "name": "ciye_customer_session", "value": "smoke-session-token",
            "url": "http://127.0.0.1:8001/", "httpOnly": True, "sameSite": "Lax",
        })
        await call("Emulation.setDeviceMetricsOverride", {
            "width": width, "height": height, "deviceScaleFactor": 1,
            "mobile": width < 600,
        })
        await call("Page.enable")
        await call("Page.navigate", {"url": "http://127.0.0.1:8001/account/licenses"})
        await asyncio.sleep(1)
        result = await call("Runtime.evaluate", {
            "expression": "JSON.stringify({title:document.title,path:location.pathname,"
                          "overflow:document.documentElement.scrollWidth>window.innerWidth,"
                          "width:window.innerWidth,rows:document.querySelectorAll('.license-row').length,"
                          "hasActive:document.body.innerText.includes('Đang hoạt động'),"
                          "hasUnactivated:document.body.innerText.includes('Chưa kích hoạt')})",
            "returnByValue": True,
        })
        screenshot = await call("Page.captureScreenshot", {
            "format": "png", "captureBeyondViewport": False,
        })
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(base64.b64decode(screenshot["data"]))
        return json.loads(result["result"]["value"])


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if not CHROME.is_file():
        raise SystemExit("Chrome is not installed at the expected path.")
    profile = ROOT / ".chrome-account-smoke"
    if profile.exists():
        shutil.rmtree(profile)
    process = subprocess.Popen([
        str(CHROME), "--headless=new", f"--remote-debugging-port={PORT}",
        "--remote-allow-origins=*", f"--user-data-dir={profile}",
        "--no-first-run", "--disable-gpu", "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                _json(f"http://127.0.0.1:{PORT}/json/version")
                break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError("Chrome DevTools did not become ready.")
        tab = _json(f"http://127.0.0.1:{PORT}/json/new?about:blank", method="PUT")
        websocket_url = tab["webSocketDebuggerUrl"]
        results = {
            "desktop": await _render(websocket_url, width=1366, height=900,
                                      output=ROOT / "qa" / "reports" / "account-desktop.png"),
            "mobile": await _render(websocket_url, width=375, height=812,
                                     output=ROOT / "qa" / "reports" / "account-mobile.png"),
        }
        print(json.dumps(results, ensure_ascii=False))
        if any(value["overflow"] or value["rows"] != 2 or not value["hasActive"]
               or not value["hasUnactivated"] for value in results.values()):
            raise SystemExit(1)
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
