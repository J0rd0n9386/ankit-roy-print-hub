"""Platform owner (Ankit Roy) admin routes: invite-only shops, status, renewals, plans, audits."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from server.config import ServerSettings
from server.db import (
    ServerDatabase,
    generate_unique_shop_code,
    generate_unique_shop_slug,
    is_free_tier_shop,
    utc_now_iso,
)
from server.security import (
    generate_opaque_token,
    get_db,
    get_settings,
    hash_opaque_token,
    hash_password,
    require_admin,
)
from server.services.pricing import validate_rate_decimal, validate_upi_id
from server.services.weekly_codes import decrypt_free_code, ensure_weekly_free_code

router = APIRouter(prefix="/api/admin", tags=["admin"])


class CreateShopRequest(BaseModel):
    shopName: str
    ownerName: str
    mobile: str
    city: str = ""
    planDays: int = 30
    freeForever: bool = False
    rateBw: float = 5.0
    rateColor: float = 10.0
    upiId: str = ""


class ShopStatusRequest(BaseModel):
    status: str


class RenewShopRequest(BaseModel):
    days: int = 30
    freeForever: bool = False


class PlatformSettingsRequest(BaseModel):
    platformUpiId: str = ""
    platformUpiName: str = "Ankit Roy Print Hub"


class RejectPaymentRequest(BaseModel):
    reason: str = ""


class PlanUpsertRequest(BaseModel):
    id: str
    name: str
    days: int
    price: float
    popular: bool = False
    isActive: bool = True


def _next_shop_code(conn) -> str:
    return generate_unique_shop_code(conn)


@router.get("/overview")
def admin_overview(
    _admin: dict = Depends(require_admin),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    now = utc_now_iso()
    with db.connect() as conn:
        total_shops = conn.execute("SELECT COUNT(*) FROM shops").fetchone()[0]
        active_shops = conn.execute(
            "SELECT COUNT(*) FROM shops WHERE status = 'ACTIVE' AND expires_at >= ?", (now,)
        ).fetchone()[0]
        disabled_shops = conn.execute("SELECT COUNT(*) FROM shops WHERE status = 'OFF'").fetchone()[0]
        total_orders = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        completed_orders = conn.execute(
            "SELECT COUNT(*) FROM orders WHERE print_status = 'COMPLETED'"
        ).fetchone()[0]
        sub_rev = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) FROM subscription_payments WHERE status = 'PAID'"
        ).fetchone()[0]
        print_gmv = conn.execute(
            "SELECT COALESCE(SUM(calculated_amount), 0) FROM orders WHERE print_status = 'COMPLETED'"
        ).fetchone()[0]

    return {
        "success": True,
        "stats": {
            "totalShops": total_shops,
            "activeShops": active_shops,
            "disabledShops": disabled_shops,
            "totalOrders": total_orders,
            "completedOrders": completed_orders,
            "subscriptionRevenue": round(float(sub_rev or 0.0), 2),
            "platformPrintVolume": round(float(print_gmv or 0.0), 2),
        },
    }


@router.get("/shops")
def list_shops(
    _admin: dict = Depends(require_admin),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT s.*,
                   (SELECT COUNT(*) FROM orders o WHERE o.shop_id = s.id) AS order_count,
                   (SELECT COALESCE(SUM(o.calculated_amount), 0)
                    FROM orders o WHERE o.shop_id = s.id AND o.print_status = 'COMPLETED') AS earnings
            FROM shops s
            ORDER BY s.id DESC
            """
        ).fetchall()
    shops = []
    for r in rows:
        item = dict(r)
        item.pop("agent_token_hash", None)
        shops.append(item)
    return {"success": True, "shops": shops}


@router.post("/shops")
def create_shop(
    body: CreateShopRequest,
    admin: dict = Depends(require_admin),
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    shop_name = body.shopName.strip()
    owner_name = body.ownerName.strip()
    mobile = body.mobile.strip()
    city = body.city.strip()
    if not shop_name or not owner_name or not mobile:
        raise HTTPException(status_code=400, detail="Shop name, owner name, and mobile are required")
    if not body.freeForever and (body.planDays < 0 or body.planDays > 3650):
        raise HTTPException(status_code=400, detail="Plan days must be between 0 and 3650")

    rate_bw = float(validate_rate_decimal(body.rateBw, field_name="rateBw"))
    rate_color = float(validate_rate_decimal(body.rateColor, field_name="rateColor"))
    upi_id = validate_upi_id(body.upiId)

    now_dt = datetime.now(UTC)
    now = now_dt.isoformat(timespec="seconds")
    if body.freeForever:
        expires_at = "9999-12-01T00:00:00+00:00"
    elif body.planDays == 0:
        expires_at = now
    else:
        expires_at = (now_dt + timedelta(days=body.planDays)).isoformat(timespec="seconds")
    invite_expires = (now_dt + timedelta(hours=48)).isoformat(timespec="seconds")

    raw_agent_token = generate_opaque_token("agt_")
    raw_invite_token = generate_opaque_token("inv_")
    placeholder_pw_hash = hash_password(secrets.token_urlsafe(24))

    with db.connect() as conn:
        if conn.execute("SELECT id FROM shops WHERE mobile = ?", (mobile,)).fetchone():
            raise HTTPException(status_code=409, detail="A shop with this mobile already exists")
        if conn.execute("SELECT id FROM users WHERE mobile = ?", (mobile,)).fetchone():
            raise HTTPException(status_code=409, detail="A user with this mobile already exists")

        shop_code = _next_shop_code(conn)
        shop_slug = generate_unique_shop_slug(conn, shop_name, shop_code)
        cur = conn.execute(
            """
            INSERT INTO shops (
                shop_code, shop_slug, shop_name, owner_name, mobile, city, status, expires_at,
                rate_bw, rate_color, upi_id, upi_display_name, agent_token_hash, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'ACTIVE', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                shop_code,
                shop_slug,
                shop_name,
                owner_name,
                mobile,
                city,
                expires_at,
                rate_bw,
                rate_color,
                upi_id,
                shop_name,
                hash_opaque_token(raw_agent_token),
                now,
                now,
            ),
        )
        shop_id = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO users (role, shop_id, name, mobile, password_hash, is_active, created_at)
            VALUES ('SHOPKEEPER', ?, ?, ?, ?, 1, ?)
            """,
            (shop_id, owner_name, mobile, placeholder_pw_hash, now),
        )
        conn.execute(
            """
            INSERT INTO shop_invites (shop_id, token_hash, expires_at, created_by, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (shop_id, hash_opaque_token(raw_invite_token), invite_expires, admin["id"], now),
        )

    return {
        "success": True,
        "shop": {
            "id": shop_id,
            "shopCode": shop_code,
            "shopSlug": shop_slug,
            "shopName": shop_name,
            "ownerName": owner_name,
            "mobile": mobile,
            "city": city,
            "expiresAt": expires_at,
        },
        "agentToken": raw_agent_token,
        "inviteToken": raw_invite_token,
        "setupLink": f"{settings.base_url}/setup-account/?token={raw_invite_token}",
        "customerUrl": f"{settings.base_url}/p/{shop_slug}",
    }


@router.post("/shops/{shop_id}/invite")
def reissue_invite(
    shop_id: int,
    rotate_token: bool = False,
    admin: dict = Depends(require_admin),
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    now_dt = datetime.now(UTC)
    now = now_dt.isoformat(timespec="seconds")
    invite_expires = (now_dt + timedelta(hours=48)).isoformat(timespec="seconds")
    raw_invite = generate_opaque_token("inv_")
    new_agent_token = generate_opaque_token("agt_") if rotate_token else None

    with db.connect() as conn:
        shop = conn.execute("SELECT id, shop_code FROM shops WHERE id = ?", (shop_id,)).fetchone()
        if not shop:
            raise HTTPException(status_code=404, detail="Shop not found")
        conn.execute(
            """
            INSERT INTO shop_invites (shop_id, token_hash, expires_at, created_by, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (shop_id, hash_opaque_token(raw_invite), invite_expires, admin["id"], now),
        )
        if new_agent_token:
            conn.execute(
                "UPDATE shops SET agent_token_hash = ?, updated_at = ? WHERE id = ?",
                (hash_opaque_token(new_agent_token), now, shop_id),
            )

    res: dict[str, object] = {
        "success": True,
        "shopCode": shop["shop_code"],
        "inviteToken": raw_invite,
        "setupLink": f"{settings.base_url}/setup-account/?token={raw_invite}",
    }
    if new_agent_token:
        res["agentToken"] = new_agent_token
    return res


@router.patch("/shops/{shop_id}/status")
def set_shop_status(
    shop_id: int,
    body: ShopStatusRequest,
    _admin: dict = Depends(require_admin),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    norm = body.status.strip().upper()
    if norm not in {"ACTIVE", "OFF"}:
        raise HTTPException(status_code=400, detail="Status must be ACTIVE or OFF")
    with db.connect() as conn:
        cur = conn.execute(
            "UPDATE shops SET status = ?, updated_at = ? WHERE id = ?",
            (norm, utc_now_iso(), shop_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Shop not found")
    return {"success": True, "status": norm}


@router.post("/shops/{shop_id}/renew")
def renew_shop_manual(
    shop_id: int,
    body: RenewShopRequest,
    _admin: dict = Depends(require_admin),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    if not body.freeForever and (body.days < 1 or body.days > 3650):
        raise HTTPException(status_code=400, detail="Days must be between 1 and 3650")
    now_dt = datetime.now(UTC)
    now = now_dt.isoformat(timespec="seconds")
    with db.connect() as conn:
        shop = conn.execute("SELECT expires_at FROM shops WHERE id = ?", (shop_id,)).fetchone()
        if not shop:
            raise HTTPException(status_code=404, detail="Shop not found")
        if body.freeForever:
            new_exp = "9999-12-01T00:00:00+00:00"
        elif str(shop["expires_at"]).startswith("9999"):
            new_exp = shop["expires_at"]
        else:
            try:
                current_exp = datetime.fromisoformat(shop["expires_at"])
                if current_exp.tzinfo is None:
                    current_exp = current_exp.replace(tzinfo=UTC)
            except Exception:
                current_exp = now_dt
            base_dt = max(now_dt, current_exp)
            new_exp = (base_dt + timedelta(days=body.days)).isoformat(timespec="seconds")
        conn.execute(
            "UPDATE shops SET expires_at = ?, updated_at = ? WHERE id = ?",
            (new_exp, now, shop_id),
        )
    return {"success": True, "expiresAt": new_exp}


@router.get("/platform-settings")
def get_admin_platform_settings(
    _admin: dict = Depends(require_admin),
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    with db.connect() as conn:
        rows = {
            r["key"]: r["value"]
            for r in conn.execute("SELECT key, value FROM platform_settings").fetchall()
        }
    return {
        "success": True,
        "platformUpiId": rows.get("platform_upi_id") or settings.platform_upi_id,
        "platformUpiName": rows.get("platform_upi_name") or settings.platform_upi_name,
        "monthlyFeeInr": 50.0,
        "razorpayEnabled": bool(
            settings.razorpay_webhook_secret and settings.razorpay_key_id.startswith("rzp_live_")
        ),
    }


@router.put("/platform-settings")
def update_admin_platform_settings(
    body: PlatformSettingsRequest,
    _admin: dict = Depends(require_admin),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    upi_id = validate_upi_id(body.platformUpiId)
    upi_name = body.platformUpiName.strip()[:60] or "Ankit Roy Print Hub"
    now = utc_now_iso()
    with db.connect() as conn:
        for k, v in (("platform_upi_id", upi_id), ("platform_upi_name", upi_name)):
            conn.execute(
                """
                INSERT INTO platform_settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (k, v, now),
            )
    return {"success": True, "platformUpiId": upi_id, "platformUpiName": upi_name}


@router.get("/weekly-code")
def get_weekly_free_code(
    _admin: dict = Depends(require_admin),
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    weekly = ensure_weekly_free_code(db, secret_key=settings.secret_key, grant_days=30)
    return {"success": True, "weeklyCode": weekly}


@router.post("/weekly-code/rotate")
def rotate_weekly_free_code(
    _admin: dict = Depends(require_admin),
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    weekly = ensure_weekly_free_code(
        db, secret_key=settings.secret_key, grant_days=30, force_rotate=True
    )
    return {"success": True, "weeklyCode": weekly}


@router.get("/free-shop-codes")
def list_free_shop_codes(
    _admin: dict = Depends(require_admin),
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    ensure_weekly_free_code(db, secret_key=settings.secret_key, grant_days=30)
    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT f.digest, f.code_hint, f.code_ciphertext, f.week_key, f.is_auto_weekly,
                   f.mobile, f.grant_days, f.expires_at, f.redeemed_at, f.created_at,
                   s.shop_code AS redeemed_shop_code, s.shop_name AS redeemed_shop_name
            FROM free_shop_codes f
            LEFT JOIN shops s ON s.id = f.redeemed_shop_id
            ORDER BY COALESCE(f.created_at, '') DESC, f.expires_at DESC
            LIMIT 100
            """
        ).fetchall()
    codes: list[dict[str, object]] = []
    for row in rows:
        item = dict(row)
        cipher = str(item.pop("code_ciphertext", "") or "")
        item["code"] = decrypt_free_code(cipher, settings.secret_key) if cipher else ""
        codes.append(item)
    return {"success": True, "codes": codes}


@router.get("/membership-payments")
def list_membership_payments(
    _admin: dict = Depends(require_admin),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT sp.*, s.shop_code, s.shop_slug, s.shop_name, s.mobile, s.expires_at AS shop_expires_at
            FROM subscription_payments sp
            JOIN shops s ON s.id = sp.shop_id
            ORDER BY sp.id DESC
            LIMIT 100
            """
        ).fetchall()
    return {"success": True, "payments": [dict(r) for r in rows]}


@router.post("/membership-payments/{payment_id}/approve")
def approve_membership_payment(
    payment_id: int,
    admin: dict = Depends(require_admin),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    now_dt = datetime.now(UTC)
    now = now_dt.isoformat(timespec="seconds")
    lock = " FOR UPDATE" if db.is_postgres else ""
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        pay_row = conn.execute(
            f"SELECT * FROM subscription_payments WHERE id = ?{lock}",
            (payment_id,),
        ).fetchone()
        if not pay_row:
            raise HTTPException(status_code=404, detail="Payment record not found")
        if pay_row["status"] == "PAID":
            shop = conn.execute("SELECT expires_at FROM shops WHERE id = ?", (pay_row["shop_id"],)).fetchone()
            return {"success": True, "expiresAt": shop["expires_at"] if shop else now}

        plan = conn.execute("SELECT days FROM plans WHERE id = ?", (pay_row["plan_id"],)).fetchone()
        days = int(plan["days"]) if plan else 30
        shop = conn.execute("SELECT * FROM shops WHERE id = ?", (pay_row["shop_id"],)).fetchone()
        if not shop:
            raise HTTPException(status_code=404, detail="Shop not found")

        if is_free_tier_shop(shop):
            new_exp = shop["expires_at"]
        else:
            try:
                current_exp = datetime.fromisoformat(shop["expires_at"])
                if current_exp.tzinfo is None:
                    current_exp = current_exp.replace(tzinfo=UTC)
            except Exception:
                current_exp = now_dt
            new_exp = (max(now_dt, current_exp) + timedelta(days=days)).isoformat(timespec="seconds")
            conn.execute(
                "UPDATE shops SET expires_at = ?, updated_at = ? WHERE id = ?",
                (new_exp, now, shop["id"]),
            )
        conn.execute(
            """
            UPDATE subscription_payments
            SET status = 'PAID', verified_at = ?, notes = ?
            WHERE id = ?
            """,
            (now, f"Verified by admin #{admin['id']}", payment_id),
        )
    return {"success": True, "expiresAt": new_exp}


@router.post("/membership-payments/{payment_id}/reject")
def reject_membership_payment(
    payment_id: int,
    body: RejectPaymentRequest,
    _admin: dict = Depends(require_admin),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    now = utc_now_iso()
    with db.connect() as conn:
        cur = conn.execute(
            """
            UPDATE subscription_payments
            SET status = 'REJECTED', notes = ?, verified_at = ?
            WHERE id = ? AND status != 'PAID'
            """,
            (body.reason.strip()[:160] or "UTR could not be verified", now, payment_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Pending payment record not found")
    return {"success": True}


@router.post("/shops/{shop_id}/reset-machine")
def reset_shop_machine_lock(
    shop_id: int,
    _admin: dict = Depends(require_admin),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    with db.connect() as conn:
        cur = conn.execute(
            "UPDATE shops SET machine_id = '', updated_at = ? WHERE id = ?",
            (utc_now_iso(), shop_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Shop not found")
    return {"success": True, "message": "Machine lock cleared. Next agent heartbeat will bind the new PC."}


@router.get("/plans")
def admin_list_plans(
    _admin: dict = Depends(require_admin),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM plans ORDER BY days ASC").fetchall()
    return {"success": True, "plans": [dict(r) for r in rows]}


@router.post("/plans")
def admin_upsert_plan(
    body: PlanUpsertRequest,
    _admin: dict = Depends(require_admin),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO plans (id, name, days, price, popular, is_active)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name, days = excluded.days, price = excluded.price,
                popular = excluded.popular, is_active = excluded.is_active
            """,
            (body.id.strip(), body.name.strip(), body.days, body.price, int(body.popular), int(body.isActive)),
        )
    return {"success": True}


@router.get("/audit-logs")
def admin_audit_logs(
    _admin: dict = Depends(require_admin),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT r.*, s.shop_code, s.shop_name
            FROM rate_audit_logs r
            JOIN shops s ON s.id = r.shop_id
            ORDER BY r.id DESC LIMIT 100
            """
        ).fetchall()
    return {"success": True, "logs": [dict(r) for r in rows]}
