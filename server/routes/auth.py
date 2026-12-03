"""Authentication, invite-only first-login setup, and disabled public registration."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel

from server.config import ServerSettings
from server.db import ServerDatabase, is_free_tier_shop, utc_now_iso
from server.security import (
    SlidingWindowRateLimiter,
    get_current_user,
    get_db,
    get_settings,
    hash_opaque_token,
    hash_password,
    sign_payload,
    verify_password,
)

router = APIRouter(tags=["auth"])
_auth_limiter = SlidingWindowRateLimiter(max_requests=25, window_seconds=60)


class LoginRequest(BaseModel):
    phone: str = ""
    email: str = ""
    identifier: str = ""
    password: str


class SetupPasswordRequest(BaseModel):
    token: str
    password: str


def _client_key(request: Request, ident: str) -> str:
    ip = request.client.host if request.client else "unknown"
    return f"{ip}:{ident.strip().lower()}"


@router.post("/api/admin/login")
def admin_login(
    body: LoginRequest,
    request: Request,
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    raw_ident = (body.identifier or body.email or body.phone).strip()
    if not raw_ident:
        raise HTTPException(status_code=422, detail="Email or mobile is required")
    _auth_limiter.check(f"admin:{_client_key(request, raw_ident)}")
    with db.connect() as conn:
        user = conn.execute(
            "SELECT * FROM users WHERE role = 'ADMIN' AND (LOWER(email) = LOWER(?) OR mobile = ?) LIMIT 1",
            (raw_ident, raw_ident),
        ).fetchone()
    if not user or not user["is_active"] or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid admin credentials")
    token = sign_payload({"uid": user["id"], "role": "ADMIN"}, settings.secret_key, ttl_seconds=12 * 3600)
    return {
        "success": True,
        "token": token,
        "user": {
            "id": user["id"],
            "name": user["name"],
            "mobile": user["mobile"],
            "email": user["email"] or "",
            "role": user["role"],
        },
    }


@router.post("/api/shop/login")
def shop_login(
    body: LoginRequest,
    request: Request,
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    """Authenticate shopkeeper or staff. Note: never returns `razorpay_key_secret`."""
    raw_phone = (body.phone or body.identifier).strip()
    if not raw_phone:
        raise HTTPException(status_code=422, detail="Mobile number is required")
    _auth_limiter.check(f"shop:{_client_key(request, raw_phone)}")
    with db.connect() as conn:
        user = conn.execute(
            "SELECT * FROM users WHERE mobile = ? AND role IN ('SHOPKEEPER', 'STAFF')",
            (raw_phone,),
        ).fetchone()
        if not user or not user["is_active"] or not verify_password(body.password, user["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid mobile number or password",
            )
        shop = conn.execute("SELECT * FROM shops WHERE id = ?", (user["shop_id"],)).fetchone()
    if not shop:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Associated shop not found")

    if not is_free_tier_shop(shop) and shop["expires_at"] <= utc_now_iso():
        raise HTTPException(402, "Membership expired or unpaid. Open /register/ to pay ₹50/mo or redeem a Super Admin code.")

    session_token = sign_payload(
        {"uid": user["id"], "role": user["role"], "shop_id": shop["id"]},
        settings.secret_key,
        ttl_seconds=24 * 3600,
    )
    return {
        "success": True,
        "token": session_token,
        "user": {
            "id": user["id"],
            "name": user["name"],
            "mobile": user["mobile"],
            "role": user["role"],
            "shopId": shop["shop_code"],
        },
        "shop": {
            "shop_id": shop["shop_code"],
            "shopId": shop["shop_code"],
            "shop_name": shop["shop_name"],
            "shopName": shop["shop_name"],
            "phone": shop["mobile"],
            "city": shop["city"],
            "status": shop["status"],
            "expires_at": shop["expires_at"],
            "rate_bw": shop["rate_bw"],
            "rate_color": shop["rate_color"],
            "duplex_discount": shop["duplex_discount"],
            "a3_multiplier": shop["a3_multiplier"],
            "upi_id": shop["upi_id"],
            "upi_display_name": shop["upi_display_name"],
        },
    }


@router.post("/api/auth/setup-password")
def setup_invited_password(
    body: SetupPasswordRequest,
    request: Request,
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    """Complete shopkeeper onboarding using a single-use invite token."""
    _auth_limiter.check(f"invite:{request.client.host if request.client else 'local'}")
    clean_token = body.token.strip()
    if not clean_token:
        raise HTTPException(status_code=400, detail="Invite token is required")
    try:
        pw_hash = hash_password(body.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    tok_hash = hash_opaque_token(clean_token)
    now = utc_now_iso()
    with db.connect() as conn:
        invite = conn.execute(
            "SELECT * FROM shop_invites WHERE token_hash = ?",
            (tok_hash,),
        ).fetchone()
        if not invite or invite["used_at"]:
            raise HTTPException(status_code=400, detail="Invite link is invalid or already used")
        if invite["expires_at"] < now:
            raise HTTPException(status_code=400, detail="Invite link has expired")

        user = conn.execute(
            "SELECT * FROM users WHERE shop_id = ? AND role = 'SHOPKEEPER' LIMIT 1",
            (invite["shop_id"],),
        ).fetchone()
        shop = conn.execute("SELECT * FROM shops WHERE id = ?", (invite["shop_id"],)).fetchone()
        if not user or not shop:
            raise HTTPException(status_code=404, detail="Shopkeeper account not found")

        conn.execute("UPDATE users SET password_hash = ?, is_active = 1 WHERE id = ?", (pw_hash, user["id"]))
        conn.execute("UPDATE shop_invites SET used_at = ? WHERE id = ?", (now, invite["id"]))

    session_token = sign_payload(
        {"uid": user["id"], "role": user["role"], "shop_id": shop["id"]},
        settings.secret_key,
        ttl_seconds=24 * 3600,
    )
    return {
        "success": True,
        "token": session_token,
        "shopCode": shop["shop_code"],
        "shopName": shop["shop_name"],
        "mobile": shop["mobile"],
    }


@router.get("/api/auth/me")
def get_me(user: dict[str, object] = Depends(get_current_user)) -> dict[str, object]:
    return {"success": True, "user": user}
