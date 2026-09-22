from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
import secrets

import jwt
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import AdminLoginThrottle, AdminRole, AdminSession, AdminUser


password_hash = PasswordHash.recommended()
DUMMY_PASSWORD_HASH = password_hash.hash("this-is-not-a-real-admin-password")
ROLE_LEVEL = {AdminRole.READ_ONLY: 0, AdminRole.SUPPORT: 1,
              AdminRole.ADMIN: 2, AdminRole.SUPER_ADMIN: 3}


def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("Mật khẩu quản trị phải có ít nhất 12 ký tự.")
    return password_hash.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    try:
        return password_hash.verify(password, encoded)
    except (ValueError, TypeError):
        return False


def _session_secret() -> str:
    value = os.environ.get("SESSION_SECRET", "")
    if len(value) < 32:
        raise RuntimeError("SESSION_SECRET phải có ít nhất 32 ký tự.")
    return value


def token_id_hash(token_id: str) -> str:
    return hashlib.sha256(token_id.encode("ascii")).hexdigest()


def create_admin_session(session: Session, user: AdminUser, *, ip: str = "",
                         user_agent: str = "", lifetime: timedelta = timedelta(hours=8),
                         now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    token_id = secrets.token_urlsafe(32)
    expires = now + lifetime
    session.add(AdminSession(
        admin_user_id=user.id, token_id_hash=token_id_hash(token_id), expires_at=expires,
        ip=ip[:64], user_agent=user_agent[:255],
    ))
    claims = {"sub": user.id, "role": user.role, "jti": token_id,
              "iat": now, "exp": expires, "type": "admin_session"}
    return jwt.encode(claims, _session_secret(), algorithm="HS256")


def resolve_admin_session(session: Session, token: str,
                          now: datetime | None = None) -> tuple[AdminUser, AdminSession]:
    now = now or datetime.now(timezone.utc)
    try:
        claims = jwt.decode(token, _session_secret(), algorithms=["HS256"],
                            options={"require": ["exp", "iat", "sub", "jti", "type"]})
    except jwt.PyJWTError as error:
        raise ValueError("Phiên quản trị không hợp lệ hoặc đã hết hạn.") from error
    if claims.get("type") != "admin_session":
        raise ValueError("Sai loại token.")
    record = session.scalar(select(AdminSession).where(
        AdminSession.token_id_hash == token_id_hash(claims["jti"])
    ))
    if not record or record.revoked_at:
        raise ValueError("Phiên quản trị đã bị thu hồi.")
    expires = record.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= now or not record.user.active:
        raise ValueError("Phiên quản trị đã hết hạn.")
    return record.user, record


def has_role(user: AdminUser, minimum: AdminRole) -> bool:
    return ROLE_LEVEL[AdminRole(user.role)] >= ROLE_LEVEL[minimum]


def require_role(user: AdminUser, minimum: AdminRole) -> None:
    if not has_role(user, minimum):
        raise PermissionError("Tài khoản không có quyền thực hiện thao tác này.")


def csrf_for_token(token: str) -> str:
    return hmac.new(_session_secret().encode("utf-8"),
                    ("csrf\0" + token).encode("utf-8"), hashlib.sha256).hexdigest()


def verify_csrf(token: str, csrf: str) -> bool:
    return bool(csrf) and hmac.compare_digest(csrf_for_token(token), csrf)


def login_identity(username: str, ip: str) -> str:
    return hashlib.sha256(f"{username.casefold().strip()}\0{ip}".encode("utf-8")).hexdigest()


def check_login_rate_limit(session: Session, identity: str,
                           now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    record = session.scalar(select(AdminLoginThrottle).where(
        AdminLoginThrottle.identity_hash == identity).with_for_update())
    if not record or not record.blocked_until:
        return
    blocked = record.blocked_until
    if blocked.tzinfo is None:
        blocked = blocked.replace(tzinfo=timezone.utc)
    if blocked > now:
        raise PermissionError("Đăng nhập tạm khóa do có quá nhiều lần thử sai.")


def record_login_failure(session: Session, identity: str, now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    record = session.scalar(select(AdminLoginThrottle).where(
        AdminLoginThrottle.identity_hash == identity).with_for_update())
    if not record:
        record = AdminLoginThrottle(identity_hash=identity, failures=0, window_started_at=now)
        session.add(record)
    started = record.window_started_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    if now - started > timedelta(minutes=15):
        record.failures = 0
        record.window_started_at = now
        record.blocked_until = None
    record.failures += 1
    if record.failures >= 5:
        record.blocked_until = now + timedelta(minutes=15)


def clear_login_failures(session: Session, identity: str) -> None:
    record = session.get(AdminLoginThrottle, identity)
    if record:
        session.delete(record)
