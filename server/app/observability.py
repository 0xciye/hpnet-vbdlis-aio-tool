from __future__ import annotations

import json
import logging
import re
import sys
import time
from uuid import uuid4

from fastapi import Request


logger = logging.getLogger("hpnet.server")
if not logger.handlers:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def event(name: str, **fields) -> None:
    safe = {key: value for key, value in fields.items()
            if not re.search(r"password|secret|token|license_key|lease", key, re.IGNORECASE)}
    logger.info(json.dumps({"event": name, **safe}, ensure_ascii=False, default=str,
                           separators=(",", ":")))


async def request_logging(request: Request, call_next):
    supplied = request.headers.get("x-request-id", "")
    request_id = supplied if re.fullmatch(r"[A-Za-z0-9._-]{8,100}", supplied) else uuid4().hex
    started = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; img-src 'self' https://vietqr.app data:; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        )
        if request.url.path.startswith("/admin"):
            response.headers["Cache-Control"] = "no-store"
        return response
    finally:
        event("http_request", request_id=request_id, method=request.method,
              path=request.url.path, status=status,
              latency_ms=round((time.perf_counter() - started) * 1000, 2))
