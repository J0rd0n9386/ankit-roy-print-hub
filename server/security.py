"""Argon2 password hashing, HMAC session/file tokens, rate limiting, and tenant isolation guards."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status

from server.config import ServerSettings
from server.db import ServerDatabase, is_free_tier_shop, utc_now_iso

_HASHER = PasswordHasher()


def hash_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long")
    return _HASHER.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _HASHER.verify(password_hash, password)
    except (VerifyMismatchError, Exception):
        return False


def hash_opaque_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_opaque_token(prefix: str = "") -> str:
    raw = secrets.token_urlsafe(24)
    return f"{prefix}{raw}"


def sign_payload(payload: dict[str, Any], secret_key: str, ttl_seconds: int) -> str:
    body = dict(payload)
    body["exp"] = int(time.time()) + ttl_seconds
    raw = json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    sig = hmac.new(secret_key.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def verify_signed_payload(token: str, secret_key: str) -> dict[str, Any]:
    try:
        b64, sig = token.split(".", 1)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token") from exc
    expected = hmac.new(secret_key.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token signature")
    pad = "=" * (-len(b64) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode(b64 + pad).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload") from exc
    if int(data.get("exp", 0)) < int(time.time()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired")
    return data


class SlidingWindowRateLimiter:
    """In-memory per-key sliding window rate limiter for auth endpoints."""

    def __init__(self, max_requests: int = 20, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        bucket = self._hits[key]
        cutoff = now - self.window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many authentication attempts. Please try again shortly.",
            )
        bucket.append(now)


def get_db(request: Request) -> ServerDatabase:
    return request.app.state.db


def get_settings(request: Request) -> ServerSettings:
    return request.app.state.settings


def _extract_bearer(request: Request) -> str:
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.cookies.get("arp_session", "").strip()


def get_current_user(
    request: Request,
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, Any]:
    token = _extract_bearer(request)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    claims = verify_signed_payload(token, settings.secret_key)
    user_id = int(claims.get("uid", 0))
    with db.connect() as conn:
        user = conn.execute(
            "SELECT id, role, shop_id, name, mobile, email, is_active FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    if not user or not user["is_active"]:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account disabled or missing")
    if user["shop_id"]:
        with db.connect() as conn:
            shop = conn.execute("SELECT shop_code, shop_slug, expires_at FROM shops WHERE id=?", (user["shop_id"],)).fetchone()
        if not shop or (not is_free_tier_shop(shop) and shop["expires_at"] <= utc_now_iso()):
            raise HTTPException(402, "Shop membership requires renewal")
    return dict(user)


def require_admin(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    if user["role"] != "ADMIN":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Platform owner access required")
    return user


def require_shop_member(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    if user["role"] not in {"SHOPKEEPER", "STAFF"} or not user["shop_id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Shop access required")
    return user


def require_shopkeeper(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    if user["role"] != "SHOPKEEPER" or not user["shop_id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Shopkeeper owner access required")
    return user


def authenticate_agent(
    *,
    db: ServerDatabase,
    shop_code: str,
    token: str,
    machine_id: str,
    bind_machine_if_empty: bool = True,
) -> dict[str, Any]:
    """Authenticate an agent request and enforce machine binding."""
    clean_code = (shop_code or "").strip().upper()
    clean_token = (token or "").strip()
    clean_machine = (machine_id or "").strip()
    if not clean_code or not clean_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing agent credentials")

    with db.connect() as conn:
        shop = conn.execute("SELECT * FROM shops WHERE shop_code = ?", (clean_code,)).fetchone()
        if not shop:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shop not found")
        if not hmac.compare_digest(shop["agent_token_hash"], hash_opaque_token(clean_token)):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid agent token")
        if not is_free_tier_shop(shop) and shop["expires_at"] <= utc_now_iso():
            raise HTTPException(402, "Shop membership requires renewal")
        bound_machine = str(shop["machine_id"] or "").strip()
        if bound_machine and clean_machine and bound_machine != clean_machine:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="License locked to another machine")
        if not bound_machine and clean_machine and bind_machine_if_empty:
            conn.execute("UPDATE shops SET machine_id = ? WHERE id = ?", (clean_machine, shop["id"]))
            shop = conn.execute("SELECT * FROM shops WHERE id = ?", (shop["id"],)).fetchone()
    return dict(shop)
