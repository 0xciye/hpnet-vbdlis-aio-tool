"""Render the referral admin page in real headless Chrome at desktop and mobile sizes."""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.request import Request, urlopen

from cryptography.fernet import Fernet
import websockets


ROOT = Path(__file__).resolve().parents[1]
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
APP_PORT = 8002
DEBUG_PORT = 9224
DB_PATH = ROOT / "referral_ui_smoke.db"
PROFILE = ROOT / ".chrome-referral-smoke"
SESSION_SECRET = "referral-smoke-session-secret-longer-than-32-bytes"
KEY_CIPHER = Fernet.generate_key().decode()


def _json(url: str, *, method: str = "GET") -> dict | list:
    with urlopen(Request(url, method=method), timeout=3) as response:
        return json.loads(response.read())


def _seed() -> str:
    os.environ.update({
        "DATABASE_URL": f"sqlite:///{DB_PATH.as_posix()}",
        "SESSION_SECRET": SESSION_SECRET,
        "PAYMENT_KEY_ENCRYPTION_KEY": KEY_CIPHER,
        "COOKIE_SECURE": "false",
    })
    from sqlalchemy.orm import sessionmaker
    from server.app.database import Base, build_engine
    from server.app.models import (AdminRole, AdminUser, CustomerUser, PaymentOrder,
                                   PaymentOrderStatus, PaymentPlan, PaymentPurpose,
                                   Product, ReferralCode)
    from server.app.payments import encrypt_license_key
    from server.app.security import create_admin_session, hash_password

    engine = build_engine(os.environ["DATABASE_URL"])
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    now = datetime.now(timezone.utc)
    with factory.begin() as session:
        admin = AdminUser(username="smoke-admin", password_hash=hash_password("SmokePass!123"),
                          role=AdminRole.SUPER_ADMIN)
        referrer = CustomerUser(google_sub="referrer-smoke", email="referrer@example.test",
                                email_verified=True, display_name="Người giới thiệu")
        buyer = CustomerUser(google_sub="buyer-smoke", email="buyer@example.test",
                             email_verified=True, display_name="Người mua")
        product = Product(code="HPNET-VBDLIS", name="HPNet VBDLIS")
        session.add_all((admin, referrer, buyer, product))
        session.flush()
        referral = ReferralCode(owner_user_id=referrer.id, code="CIYESMOKE2")
        plan = PaymentPlan(product_id=product.id, code="MONTH", name="Gói 1 tháng",
                           amount=120_000, duration_days=30, active=True)
        session.add_all((referral, plan))
        session.flush()
        session.add(PaymentOrder(
            public_token="referral-smoke-public-token", order_code="HPNSMOKEORDER",
            product_id=product.id, plan_id=plan.id, purpose=PaymentPurpose.NEW_LICENSE,
            amount=240_000, quantity=2, duration_days=30,
            customer_name="Người mua", customer_email="buyer@example.test",
            encrypted_license_key=encrypt_license_key(json.dumps([
                "HPNET-1MONTH-SMOKE-A", "HPNET-1MONTH-SMOKE-B",
            ])),
            status=PaymentOrderStatus.PAID, created_at=now - timedelta(minutes=5),
            expires_at=now + timedelta(minutes=10), paid_at=now,
            fulfilled_at=now, user_id=buyer.id, referral_code_id=referral.id,
            referrer_user_id=referrer.id, referral_code_snapshot=referral.code,
        ))
        token = create_admin_session(session, admin)
    engine.dispose()
    return token


async def _render(websocket_url: str, token: str, *, width: int, height: int,
                  output: Path) -> dict:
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
            "name": "hpnet_admin_session", "value": token,
            "url": f"http://127.0.0.1:{APP_PORT}/admin/referrals",
            "httpOnly": True, "sameSite": "Strict",
        })
        await call("Emulation.setDeviceMetricsOverride", {
            "width": width, "height": height, "deviceScaleFactor": 1,
            "mobile": width < 600,
        })
        await call("Page.enable")
        await call("Page.navigate", {"url": f"http://127.0.0.1:{APP_PORT}/admin/referrals"})
        await asyncio.sleep(1)
        await call("Runtime.evaluate", {"expression": "window.scrollTo(0, 0)"})
        result = await call("Runtime.evaluate", {
            "expression": "JSON.stringify({title:document.title,path:location.pathname,"
                          "overflow:document.documentElement.scrollWidth>window.innerWidth,"
                          "hasOrder:document.body.innerText.includes('HPNSMOKEORDER'),"
                          "hasKeys:document.body.innerText.includes('HPNET-1MONTH-SMOKE-A')&&"
                          "document.body.innerText.includes('HPNET-1MONTH-SMOKE-B'),"
                          "hasValue:document.body.innerText.includes('240,000 đ'),"
                          "hasPlan:document.body.innerText.includes('Gói 1 tháng')})",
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
    if DB_PATH.exists():
        DB_PATH.unlink()
    shutil.rmtree(PROFILE, ignore_errors=True)
    token = _seed()
    environment = os.environ.copy()
    app_process = subprocess.Popen([
        sys.executable, "-m", "uvicorn", "server.app.main:app",
        "--host", "127.0.0.1", "--port", str(APP_PORT),
    ], cwd=ROOT, env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    chrome_process = subprocess.Popen([
        str(CHROME), "--headless=new", f"--remote-debugging-port={DEBUG_PORT}",
        "--remote-allow-origins=*", f"--user-data-dir={PROFILE}",
        "--no-first-run", "--disable-gpu", "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                _json(f"http://127.0.0.1:{DEBUG_PORT}/json/version")
                with urlopen(f"http://127.0.0.1:{APP_PORT}/health", timeout=1):
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError("Smoke services did not become ready.")
        tab = _json(f"http://127.0.0.1:{DEBUG_PORT}/json/new?about:blank", method="PUT")
        results = {
            "desktop": await _render(tab["webSocketDebuggerUrl"], token, width=1366, height=900,
                                      output=ROOT / "qa" / "reports" / "referral-desktop.png"),
            "mobile": await _render(tab["webSocketDebuggerUrl"], token, width=375, height=812,
                                     output=ROOT / "qa" / "reports" / "referral-mobile.png"),
        }
        print(json.dumps(results, ensure_ascii=False))
        if any(value["overflow"] or not all((value["hasOrder"], value["hasKeys"],
                                              value["hasValue"], value["hasPlan"]))
               for value in results.values()):
            raise SystemExit(1)
    finally:
        for process in (chrome_process, app_process):
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
        shutil.rmtree(PROFILE, ignore_errors=True)
        DB_PATH.unlink(missing_ok=True)


if __name__ == "__main__":
    asyncio.run(main())
