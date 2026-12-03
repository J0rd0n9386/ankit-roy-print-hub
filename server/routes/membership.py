"""Self-service shop registration, ₹50/month billing (Razorpay + Platform UPI), and Super Admin free-access codes."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from server.config import ServerSettings
from server.db import generate_unique_shop_slug, is_free_tier_shop, utc_now_iso
from server.routes.admin import _next_shop_code
from server.security import (
    SlidingWindowRateLimiter,
    get_db,
    get_settings,
    hash_opaque_token,
    hash_password,
    require_admin,
    sign_payload,
    verify_password,
)
from server.services.payments import build_upi_intent_and_qr, create_razorpay_order, validate_upi_utr
from server.services.pricing import validate_upi_id
from server.services.weekly_codes import encrypt_free_code

router = APIRouter(tags=["membership"])
_limiter = SlidingWindowRateLimiter(max_requests=25, window_seconds=60)
MONTHLY_FEE_INR = 50.0


class MobileRequest(BaseModel):
    mobile: str = Field(pattern=r"^[6-9][0-9]{9}$")


class CredentialsRequest(MobileRequest):
    password: str = Field(min_length=8, max_length=128)


class RegistrationRequest(CredentialsRequest):
    shopName: str = Field(min_length=1, max_length=100)
    ownerName: str = Field(min_length=1, max_length=100)
    city: str = Field(default="", max_length=80)
    upiId: str = Field(default="", max_length=80)


class RedeemRequest(CredentialsRequest):
    code: str = Field(min_length=6, max_length=128)


class UpiSubmitRequest(CredentialsRequest):
    utr: str = Field(min_length=6, max_length=35)


class IssueFreeCodeRequest(BaseModel):
    mobile: str = ""
    grantDays: int = Field(default=0, ge=0, le=3650)
    validHours: int = Field(default=72, ge=1, le=720)
    customCode: str = ""


def _check_rate_limit(request: Request) -> None:
    _limiter.check(request.client.host if request.client else "unknown")


def _authenticate_shopkeeper(conn, body: CredentialsRequest):
    row = conn.execute(
        """
        SELECT s.*, u.id AS user_id, u.name AS user_name, u.password_hash
        FROM shops s
        JOIN users u ON u.shop_id = s.id
        WHERE u.mobile = ? AND u.role = 'SHOPKEEPER' AND u.is_active = 1
        """,
        (body.mobile,),
    ).fetchone()
    if not row or not verify_password(body.password, row["password_hash"]):
        raise HTTPException(401, "Invalid shop mobile or password")
    return row


def _platform_upi_config(conn, settings: ServerSettings) -> tuple[str, str]:
    rows = {
        r["key"]: r["value"]
        for r in conn.execute("SELECT key, value FROM platform_settings").fetchall()
    }
    upi_id = (rows.get("platform_upi_id") or settings.platform_upi_id or "").strip()
    upi_name = (
        rows.get("platform_upi_name") or settings.platform_upi_name or "Ankit Roy Print Hub"
    ).strip()
    return upi_id, upi_name


@router.get("/api/membership/config")
def get_membership_config(
    db=Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    with db.connect() as conn:
        upi_id, upi_name = _platform_upi_config(conn, settings)
    razorpay_ready = bool(
        settings.razorpay_webhook_secret and settings.razorpay_key_id.startswith("rzp_live_")
    )
    return {
        "success": True,
        "monthlyFeeInr": MONTHLY_FEE_INR,
        "durationDays": 30,
        "razorpayEnabled": razorpay_ready,
        "upiEnabled": bool(upi_id),
        "platformUpiId": upi_id,
        "platformUpiName": upi_name,
        "freeShopSlug": "cyberzone",
    }


@router.post("/api/register-shop")
def register_shop(
    body: RegistrationRequest,
    request: Request,
    db=Depends(get_db),
) -> dict[str, object]:
    """Self-register a shopkeeper account. Printing remains locked until ₹50/mo payment or Super Admin code."""
    _check_rate_limit(request)
    name = body.shopName.strip()
    person = body.ownerName.strip()
    city = body.city.strip()
    if not name or not person:
        raise HTTPException(400, "Enter shop and owner names")
    upi_id = validate_upi_id(body.upiId) if body.upiId.strip() else ""
    password = hash_password(body.password)
    now = utc_now_iso()
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM users WHERE mobile = ?", (body.mobile,)).fetchone():
            raise HTTPException(409, "Mobile already registered. Use Pay / Renew or Redeem Code.")
        code = _next_shop_code(conn)
        slug = generate_unique_shop_slug(conn, name, code)
        shop = conn.execute(
            """
            INSERT INTO shops (
                shop_code, shop_slug, shop_name, owner_name, mobile, city,
                expires_at, upi_id, upi_display_name, agent_token_hash, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                code,
                slug,
                name,
                person,
                body.mobile,
                city,
                now,
                upi_id,
                name,
                hash_opaque_token(secrets.token_urlsafe(32)),
                now,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO users (role, shop_id, name, mobile, password_hash, created_at)
            VALUES ('SHOPKEEPER', ?, ?, ?, ?, ?)
            """,
            (shop.lastrowid, person, body.mobile, password, now),
        )
    return {
        "success": True,
        "message": "Shop registered. Complete ₹50/month payment or enter a Super Admin free code to activate.",
        "shopCode": code,
        "shopSlug": slug,
        "shopName": name,
        "mobile": body.mobile,
        "membershipFeeInr": MONTHLY_FEE_INR,
        "durationDays": 30,
    }


@router.post("/api/membership/status")
def check_membership_status(
    body: CredentialsRequest,
    request: Request,
    db=Depends(get_db),
) -> dict[str, object]:
    _check_rate_limit(request)
    with db.connect() as conn:
        shop = _authenticate_shopkeeper(conn, body)
        pending = conn.execute(
            """
            SELECT id, amount, payment_method, upi_utr, status, created_at, notes
            FROM subscription_payments
            WHERE shop_id = ?
            ORDER BY id DESC LIMIT 1
            """,
            (shop["id"],),
        ).fetchone()
    now = utc_now_iso()
    free_tier = is_free_tier_shop(shop)
    active = free_tier or str(shop["expires_at"]) > now
    return {
        "success": True,
        "shopCode": shop["shop_code"],
        "shopSlug": shop["shop_slug"] or shop["shop_code"].lower(),
        "shopName": shop["shop_name"],
        "expiresAt": shop["expires_at"],
        "isActive": active,
        "isFreeTier": free_tier,
        "latestPayment": dict(pending) if pending else None,
    }


@router.post("/api/membership/pay")
def start_razorpay_membership_pay(
    body: CredentialsRequest,
    request: Request,
    db=Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    _check_rate_limit(request)
    with db.connect() as conn:
        shop = _authenticate_shopkeeper(conn, body)
        if is_free_tier_shop(shop):
            raise HTTPException(409, "This shop already has free access")
        if not settings.razorpay_webhook_secret or not settings.razorpay_key_id.startswith("rzp_live_"):
            raise HTTPException(503, "Platform billing is awaiting live payment setup.")
        order = create_razorpay_order(
            settings=settings,
            amount_inr=MONTHLY_FEE_INR,
            receipt=secrets.token_hex(12),
        )
        conn.execute(
            """
            INSERT INTO subscription_payments (shop_id, plan_id, rzp_order_id, amount, payment_method, status, created_at)
            VALUES (?, 'membership50', ?, 50, 'RAZORPAY', 'CREATED', ?)
            """,
            (shop["id"], order["orderId"], utc_now_iso()),
        )
    return order


@router.post("/api/membership/upi-intent")
def start_upi_membership_pay(
    body: CredentialsRequest,
    request: Request,
    db=Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    _check_rate_limit(request)
    with db.connect() as conn:
        shop = _authenticate_shopkeeper(conn, body)
        if is_free_tier_shop(shop):
            raise HTTPException(409, "This shop already has free access")
        platform_upi, platform_name = _platform_upi_config(conn, settings)
    if not platform_upi:
        raise HTTPException(503, "Platform UPI is not configured yet. Ask the platform owner or use a free access code.")
    ref_code = f"MEM-{shop['shop_code']}-{secrets.token_hex(2).upper()}"
    upi = build_upi_intent_and_qr(
        upi_id=platform_upi,
        payee_name=platform_name,
        amount=MONTHLY_FEE_INR,
        order_code=ref_code,
    )
    return {
        "success": True,
        "shopCode": shop["shop_code"],
        "shopName": shop["shop_name"],
        "upi": upi,
    }


@router.post("/api/membership/upi-submit")
def submit_upi_membership_utr(
    body: UpiSubmitRequest,
    request: Request,
    db=Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    _check_rate_limit(request)
    utr = validate_upi_utr(body.utr)
    now = utc_now_iso()
    with db.connect() as conn:
        shop = _authenticate_shopkeeper(conn, body)
        if is_free_tier_shop(shop):
            raise HTTPException(409, "This shop already has free access")
        platform_upi, _ = _platform_upi_config(conn, settings)
        if not platform_upi:
            raise HTTPException(503, "Platform UPI is not configured yet.")
        existing_utr = conn.execute(
            "SELECT id, status FROM subscription_payments WHERE upi_utr = ? AND status IN ('PENDING_VERIFICATION', 'PAID')",
            (utr,),
        ).fetchone()
        if existing_utr:
            raise HTTPException(409, "This UTR has already been submitted")
        ref_order = f"UPI-{shop['shop_code']}-{secrets.token_hex(4).upper()}"
        conn.execute(
            """
            INSERT INTO subscription_payments (
                shop_id, plan_id, rzp_order_id, amount, payment_method, upi_utr, status, created_at
            )
            VALUES (?, 'membership50', ?, 50, 'UPI', ?, 'PENDING_VERIFICATION', ?)
            """,
            (shop["id"], ref_order, utr, now),
        )
    return {
        "success": True,
        "utr": utr,
        "message": "₹50 UPI UTR submitted! Access activates as soon as the platform owner verifies it.",
    }


@router.post("/api/admin/free-shop-code")
def issue_free_shop_code(
    body: IssueFreeCodeRequest,
    user=Depends(require_admin),
    db=Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    clean_mobile = body.mobile.strip()
    if clean_mobile:
        import re

        if not re.match(r"^[6-9][0-9]{9}$", clean_mobile):
            raise HTTPException(422, "Invalid 10-digit Indian mobile number")

    raw_custom = body.customCode.strip()
    if raw_custom:
        if len(raw_custom) < 8 or len(raw_custom) > 120 or " " in raw_custom:
            raise HTTPException(400, "Custom code must be 8-120 characters with no spaces")
        code = raw_custom
    else:
        code = f"FREE-{secrets.token_urlsafe(12)}"

    code_hint = f"{code[:6]}...{code[-3:]}" if len(code) > 10 else f"{code[:4]}..."
    now_dt = datetime.now(UTC)
    now = now_dt.isoformat(timespec="seconds")
    expires_at = (now_dt + timedelta(hours=body.validHours)).isoformat(timespec="seconds")
    digest = hash_opaque_token(code)
    ciphertext = encrypt_free_code(code, settings.secret_key)

    with db.connect() as conn:
        if conn.execute("SELECT 1 FROM free_shop_codes WHERE digest = ?", (digest,)).fetchone():
            raise HTTPException(409, "This code already exists. Choose a different code.")
        conn.execute(
            """
            INSERT INTO free_shop_codes (
                digest, mobile, issued_by, expires_at, redeemed_at, code_hint, grant_days, created_at,
                code_ciphertext, week_key, is_auto_weekly
            )
            VALUES (?, ?, ?, ?, NULL, ?, ?, ?, ?, '', 0)
            """,
            (digest, clean_mobile, user["id"], expires_at, code_hint, body.grantDays, now, ciphertext),
        )
    return {
        "success": True,
        "code": code,
        "mobile": clean_mobile,
        "grantDays": body.grantDays,
        "expiresAt": expires_at,
    }


@router.post("/api/membership/redeem")
def redeem_free_shop_code(
    body: RedeemRequest,
    request: Request,
    db=Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    _check_rate_limit(request)
    clean_code = body.code.strip()
    now_dt = datetime.now(UTC)
    now = now_dt.isoformat(timespec="seconds")
    lock = " FOR UPDATE" if db.is_postgres else ""
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        shop = _authenticate_shopkeeper(conn, body)
        digest = hash_opaque_token(clean_code)
        code_row = conn.execute(
            f"""
            SELECT * FROM free_shop_codes
            WHERE digest = ?
              AND (mobile = '' OR mobile = ?)
              AND redeemed_at IS NULL
              AND expires_at > ?{lock}
            """,
            (digest, body.mobile, now),
        ).fetchone()
        if not code_row:
            raise HTTPException(400, "Code invalid, expired, or not valid for this mobile")

        used = conn.execute(
            """
            UPDATE free_shop_codes
            SET redeemed_at = ?, redeemed_shop_id = ?
            WHERE digest = ? AND redeemed_at IS NULL
            """,
            (now, shop["id"], digest),
        )
        if not used.rowcount:
            raise HTTPException(400, "Code invalid, expired or already used")

        grant_days = int(code_row["grant_days"] or 0)
        if grant_days == 0:
            new_exp = "9999-12-01T00:00:00+00:00"
            msg = "Super Admin free lifetime access activated! Sign in to your dashboard."
        else:
            try:
                cur_exp = datetime.fromisoformat(shop["expires_at"])
                if cur_exp.tzinfo is None:
                    cur_exp = cur_exp.replace(tzinfo=UTC)
            except Exception:
                cur_exp = now_dt
            new_exp = (max(now_dt, cur_exp) + timedelta(days=grant_days)).isoformat(timespec="seconds")
            duration_label = "1-month (30 days)" if grant_days == 30 else f"{grant_days} days"
            msg = f"Super Admin free {duration_label} access activated! Sign in to your dashboard."

        conn.execute(
            "UPDATE shops SET expires_at = ?, updated_at = ? WHERE id = ?",
            (new_exp, now, shop["id"]),
        )

    session_token = sign_payload(
        {"uid": shop["user_id"], "role": "SHOPKEEPER", "shop_id": shop["id"]},
        settings.secret_key,
        ttl_seconds=24 * 3600,
    )
    return {
        "success": True,
        "message": msg,
        "token": session_token,
        "shopCode": shop["shop_code"],
        "expiresAt": new_exp,
    }
