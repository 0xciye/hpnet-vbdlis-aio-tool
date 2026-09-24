from __future__ import annotations

from datetime import datetime, timedelta, timezone
import base64
import hashlib
import hmac
import json
import os
import secrets
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request as UrlRequest, urlopen

import jwt
from fastapi import APIRouter, Form, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .database import SessionLocal
from .models import (CustomerSession, CustomerStatus, CustomerUser, OAuthLoginAttempt,
                     ReferralCode)
from .observability import event


router = APIRouter(include_in_schema=False)
CUSTOMER_COOKIE = "ciye_customer_session"
OAUTH_STATE_COOKIE = "ciye_oauth_state"
GOOGLE_AUTHORIZATION_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
GOOGLE_JWKS_URI = "https://www.googleapis.com/oauth2/v3/certs"
REFERRAL_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} chưa được cấu hình")
    return value


def _session_secret() -> bytes:
    value = _required("SESSION_SECRET")
    if len(value) < 32:
        raise RuntimeError("SESSION_SECRET phải có ít nhất 32 ký tự")
    return value.encode("utf-8")


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def safe_return_to(value: str | None, fallback: str = "/account") -> str:
    value = (value or "").strip()
    if not value.startswith("/") or value.startswith("//") or "\r" in value or "\n" in value:
        return fallback
    return value[:2048]


def google_redirect_uri() -> str:
    configured = os.environ.get("GOOGLE_REDIRECT_URI", "").strip()
    if configured:
        return configured
    return _required("PUBLIC_BASE_URL").rstrip("/") + "/auth/google/callback"


def _cookie_secure() -> bool:
    return os.environ.get("COOKIE_SECURE", "true").casefold() != "false"


def set_customer_cookie(response: RedirectResponse, token: str) -> None:
    response.set_cookie(
        CUSTOMER_COOKIE, token, max_age=30 * 86400, httponly=True,
        secure=_cookie_secure(), samesite="lax", path="/",
    )


def clear_customer_cookie(response: RedirectResponse) -> None:
    response.delete_cookie(CUSTOMER_COOKIE, path="/", secure=_cookie_secure(), samesite="lax")


def customer_csrf(token: str) -> str:
    return hmac.new(_session_secret(), ("customer-csrf\0" + token).encode(),
                    hashlib.sha256).hexdigest()


def verify_customer_csrf(token: str, value: str) -> bool:
    return bool(value) and hmac.compare_digest(customer_csrf(token), value)


def resolve_customer_session(session: Session, request: Request) -> tuple[CustomerUser, CustomerSession, str] | None:
    token = request.cookies.get(CUSTOMER_COOKIE, "")
    if not token:
        return None
    record = session.scalar(select(CustomerSession).where(
        CustomerSession.token_hash == _digest(token)).options(selectinload(CustomerSession.user)))
    if not record or record.revoked_at or record.user.status != CustomerStatus.ACTIVE:
        return None
    expires = record.expires_at.replace(tzinfo=record.expires_at.tzinfo or timezone.utc)
    if expires <= datetime.now(timezone.utc):
        return None
    return record.user, record, token


def require_customer(session: Session, request: Request) -> tuple[CustomerUser, CustomerSession, str]:
    resolved = resolve_customer_session(session, request)
    if not resolved:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="AUTHENTICATION_REQUIRED")
    return resolved


def customer_template_context(session: Session, request: Request) -> dict:
    resolved = resolve_customer_session(session, request)
    if not resolved:
        return {"customer_user": None, "customer_csrf": ""}
    user, _, token = resolved
    return {"customer_user": user, "customer_csrf": customer_csrf(token)}


def create_customer_session(session: Session, user: CustomerUser, request: Request) -> str:
    old_token = request.cookies.get(CUSTOMER_COOKIE, "")
    if old_token:
        old = session.scalar(select(CustomerSession).where(
            CustomerSession.token_hash == _digest(old_token)).with_for_update())
        if old and not old.revoked_at:
            old.revoked_at = datetime.now(timezone.utc)
    token = secrets.token_urlsafe(48)
    now = datetime.now(timezone.utc)
    session.add(CustomerSession(
        user_id=user.id, token_hash=_digest(token), created_at=now,
        expires_at=now + timedelta(days=30), last_seen_at=now,
        ip=(request.client.host if request.client else "")[:64],
        user_agent=request.headers.get("user-agent", "")[:255],
    ))
    return token


def ensure_referral_code(session: Session, user: CustomerUser) -> ReferralCode:
    existing = session.scalar(select(ReferralCode).where(ReferralCode.owner_user_id == user.id)
                              .order_by(ReferralCode.created_at))
    if existing:
        return existing
    for _ in range(20):
        value = "CIYE" + "".join(secrets.choice(REFERRAL_ALPHABET) for _ in range(6))
        if not session.scalar(select(ReferralCode.id).where(ReferralCode.code == value)):
            code = ReferralCode(owner_user_id=user.id, code=value)
            session.add(code)
            session.flush()
            return code
    raise RuntimeError("Không thể tạo mã giới thiệu duy nhất.")


def exchange_google_code(code: str, code_verifier: str) -> str:
    payload = urlencode({
        "code": code,
        "client_id": _required("GOOGLE_CLIENT_ID"),
        "client_secret": _required("GOOGLE_CLIENT_SECRET"),
        "redirect_uri": google_redirect_uri(),
        "grant_type": "authorization_code",
        "code_verifier": code_verifier,
    }).encode()
    request = UrlRequest(GOOGLE_TOKEN_ENDPOINT, data=payload,
                         headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urlopen(request, timeout=10) as response:
            result = json.loads(response.read())
    except (HTTPError, URLError, TimeoutError, ValueError) as error:
        raise ValueError("GOOGLE_TOKEN_EXCHANGE_FAILED") from error
    token = result.get("id_token") if isinstance(result, dict) else None
    if not token:
        raise ValueError("GOOGLE_ID_TOKEN_MISSING")
    return str(token)


def verify_google_id_token(id_token: str, nonce: str) -> dict:
    try:
        signing_key = jwt.PyJWKClient(GOOGLE_JWKS_URI, cache_keys=True).get_signing_key_from_jwt(id_token)
        claims = jwt.decode(
            id_token, signing_key.key, algorithms=["RS256"],
            audience=_required("GOOGLE_CLIENT_ID"),
            options={"require": ["exp", "iat", "iss", "aud", "sub", "nonce"]},
        )
    except (jwt.PyJWTError, jwt.PyJWKClientError, ValueError) as error:
        raise ValueError("GOOGLE_ID_TOKEN_INVALID") from error
    if claims.get("iss") not in {"https://accounts.google.com", "accounts.google.com"}:
        raise ValueError("GOOGLE_ISSUER_INVALID")
    if not hmac.compare_digest(str(claims.get("nonce", "")), nonce):
        raise ValueError("GOOGLE_NONCE_INVALID")
    if claims.get("email_verified") is not True:
        raise ValueError("GOOGLE_EMAIL_NOT_VERIFIED")
    if not claims.get("email"):
        raise ValueError("GOOGLE_EMAIL_MISSING")
    return claims


@router.get("/auth/google/start")
def google_login_start(request: Request, return_to: str = "/account"):
    try:
        client_id = _required("GOOGLE_CLIENT_ID")
        redirect_uri = google_redirect_uri()
    except RuntimeError as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(error)) from error
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode()
    now = datetime.now(timezone.utc)
    with SessionLocal.begin() as session:
        session.add(OAuthLoginAttempt(
            state_hash=_digest(state), nonce=nonce, code_verifier=verifier,
            return_to=safe_return_to(return_to), created_at=now,
            expires_at=now + timedelta(minutes=10),
        ))
    url = GOOGLE_AUTHORIZATION_ENDPOINT + "?" + urlencode({
        "client_id": client_id, "redirect_uri": redirect_uri,
        "response_type": "code", "scope": "openid email profile",
        "state": state, "nonce": nonce, "code_challenge": challenge,
        "code_challenge_method": "S256", "prompt": "select_account",
    })
    response = RedirectResponse(url, status_code=303)
    response.set_cookie(OAUTH_STATE_COOKIE, state, max_age=600, httponly=True,
                        secure=_cookie_secure(), samesite="lax", path="/auth/google")
    return response


@router.get("/auth/google/callback")
def google_login_callback(request: Request, state: str = "", code: str = "", error: str = ""):
    cookie_state = request.cookies.get(OAUTH_STATE_COOKIE, "")
    if error:
        return RedirectResponse("/buy?auth_error=google_cancelled", status_code=303)
    if not state or not cookie_state or not hmac.compare_digest(state, cookie_state) or not code:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="OAUTH_STATE_INVALID")
    now = datetime.now(timezone.utc)
    try:
        with SessionLocal.begin() as session:
            attempt = session.scalar(select(OAuthLoginAttempt).where(
                OAuthLoginAttempt.state_hash == _digest(state)).with_for_update())
            if not attempt or attempt.consumed_at:
                raise ValueError("OAUTH_STATE_ALREADY_USED")
            expires = attempt.expires_at.replace(tzinfo=attempt.expires_at.tzinfo or timezone.utc)
            if expires <= now:
                raise ValueError("OAUTH_STATE_EXPIRED")
            attempt.consumed_at = now
            id_token = exchange_google_code(code, attempt.code_verifier)
            claims = verify_google_id_token(id_token, attempt.nonce)
            google_sub = str(claims["sub"])
            user = session.scalar(select(CustomerUser).where(
                CustomerUser.google_sub == google_sub).with_for_update())
            if not user:
                user = CustomerUser(google_sub=google_sub, email=str(claims["email"]).lower())
                session.add(user)
                session.flush()
            user.email = str(claims["email"]).lower()
            user.email_verified = True
            user.display_name = str(claims.get("name") or user.display_name or user.email.split("@", 1)[0])[:255]
            user.avatar_url = str(claims.get("picture") or "")[:2000]
            user.last_login_at = now
            ensure_referral_code(session, user)
            token = create_customer_session(session, user, request)
            return_to = safe_return_to(attempt.return_to)
    except (RuntimeError, ValueError) as auth_error:
        event("customer_google_login", outcome="DENIED", code=str(auth_error))
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=str(auth_error)) from auth_error
    event("customer_google_login", outcome="SUCCESS", user_id=user.id)
    response = RedirectResponse(return_to, status_code=303)
    set_customer_cookie(response, token)
    response.delete_cookie(OAUTH_STATE_COOKIE, path="/auth/google", secure=_cookie_secure(), samesite="lax")
    return response


@router.post("/auth/logout")
def customer_logout(request: Request, csrf: str = Form(...)):
    with SessionLocal.begin() as session:
        resolved = resolve_customer_session(session, request)
        if resolved:
            _, record, token = resolved
            if not verify_customer_csrf(token, csrf):
                raise HTTPException(status.HTTP_403_FORBIDDEN, detail="CSRF_INVALID")
            record.revoked_at = datetime.now(timezone.utc)
    response = RedirectResponse("/", status_code=303)
    clear_customer_cookie(response)
    return response
