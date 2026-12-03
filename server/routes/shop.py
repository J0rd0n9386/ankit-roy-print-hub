"""Shopkeeper and staff routes enforcing strict `shop_id` tenant isolation."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from server.config import ServerSettings
from server.db import ServerDatabase, is_free_tier_shop, utc_now_iso
from server.security import (
    generate_opaque_token,
    get_db,
    get_settings,
    hash_opaque_token,
    hash_password,
    require_shop_member,
    require_shopkeeper,
    verify_password,
)
from server.services.files import delete_order_files
from server.services.notifications import dispatch_notification
from server.services.payments import encode_qr_data_url
from server.services.pricing import validate_rate_decimal, validate_upi_id
from server.services.reports import (
    get_shop_report_data,
    render_report_csv,
    render_report_pdf,
    render_report_xlsx,
)

router = APIRouter(prefix="/api/shop", tags=["shop"])


class ShopSettingsUpdateRequest(BaseModel):
    allowColor: bool | None = None
    allowDuplex: bool | None = None
    allowA3: bool | None = None
    allowA5: bool | None = None
    allowA6: bool | None = None
    allowA7: bool | None = None
    allowLetter: bool | None = None
    allowLegal: bool | None = None
    rateBw: float
    rateColor: float
    duplexDiscount: float = 0.0
    a3Multiplier: float = 2.0
    upiId: str = ""
    upiDisplayName: str = ""


class ChangePasswordRequest(BaseModel):
    currentPassword: str
    newPassword: str


class CreateStaffRequest(BaseModel):
    name: str
    mobile: str
    password: str


class OrderStatusPatchRequest(BaseModel):
    status: str
    holdReason: str = ""


@router.get("/me")
def shop_dashboard_profile(
    user: dict = Depends(require_shop_member),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    shop_id = int(user["shop_id"])
    with db.connect() as conn:
        shop = conn.execute("SELECT * FROM shops WHERE id = ?", (shop_id,)).fetchone()
        if not shop:
            raise HTTPException(status_code=404, detail="Shop not found")
        audits = conn.execute(
            "SELECT * FROM rate_audit_logs WHERE shop_id = ? ORDER BY id DESC LIMIT 25",
            (shop_id,),
        ).fetchall()
        subs = conn.execute(
            "SELECT * FROM subscription_payments WHERE shop_id = ? ORDER BY id DESC LIMIT 20",
            (shop_id,),
        ).fetchall()

    shop_dict = dict(shop)
    shop_dict.pop("agent_token_hash", None)
    shop_dict["isFreeTier"] = is_free_tier_shop(shop)
    return {
        "success": True,
        "user": user,
        "shop": shop_dict,
        "rateAuditLogs": [dict(a) for a in audits],
        "subscriptionPayments": [dict(p) for p in subs],
    }


@router.post("/pair-agent")
def pair_agent(response: Response, replace: bool = False, user: dict = Depends(require_shopkeeper),
               db: ServerDatabase = Depends(get_db)) -> dict[str, str]:
    token = generate_opaque_token("agt_")
    with db.connect() as conn:
        if replace:
            changed = conn.execute(
                """UPDATE shops SET agent_token_hash=?, machine_id='',
                   agent_last_seen='', printer_name='', printer_status='OFFLINE',
                   printer_message='', updated_at=? WHERE id=?""",
                (hash_opaque_token(token), utc_now_iso(), user["shop_id"]),
            )
        else:
            changed = conn.execute(
                "UPDATE shops SET agent_token_hash=? WHERE id=? AND machine_id=''",
                (hash_opaque_token(token), user["shop_id"]),
            )
        if not changed.rowcount:
            raise HTTPException(409, "A PC is already paired. Open its Print Agent to reconnect.")
    response.headers["Cache-Control"] = "no-store"
    return {"agentToken": token}


@router.get("/qr-poster")
def shop_qr_poster_data(
    user: dict = Depends(require_shop_member),
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    """Return printable /p/<shop-slug> URL and embedded QR PNG for the shopkeeper dashboard."""
    shop_id = int(user["shop_id"])
    with db.connect() as conn:
        shop = conn.execute("SELECT * FROM shops WHERE id = ?", (shop_id,)).fetchone()
        if not shop:
            raise HTTPException(status_code=404, detail="Shop not found")
    slug = (shop["shop_slug"] or shop["shop_code"]).strip()
    print_url = f"{settings.base_url}/p/{slug}"
    return {
        "success": True,
        "shopCode": shop["shop_code"],
        "shopSlug": slug,
        "shopName": shop["shop_name"],
        "upiId": shop["upi_id"],
        "printUrl": print_url,
        "qrDataUrl": encode_qr_data_url(print_url, box_size=12),
    }


@router.put("/settings")
async def update_shop_settings(
    body: ShopSettingsUpdateRequest,
    user: dict = Depends(require_shopkeeper),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    """Update shopkeeper rates and UPI VPA with strict validation and audit logging."""
    shop_id = int(user["shop_id"])
    new_bw = float(validate_rate_decimal(body.rateBw, field_name="rateBw"))
    new_color = float(validate_rate_decimal(body.rateColor, field_name="rateColor"))
    new_duplex = float(validate_rate_decimal(body.duplexDiscount, field_name="duplexDiscount"))
    new_a3 = float(validate_rate_decimal(body.a3Multiplier, field_name="a3Multiplier"))
    if new_a3 < 1.0:
        raise HTTPException(status_code=400, detail="a3Multiplier must be at least 1.0")
    new_upi = validate_upi_id(body.upiId)
    new_upi_name = body.upiDisplayName.strip()

    now = utc_now_iso()
    def _opt_int(val: bool | None) -> int | None:
        return None if val is None else int(val)

    with db.connect() as conn:
        shop = conn.execute("SELECT * FROM shops WHERE id = ?", (shop_id,)).fetchone()
        if not shop:
            raise HTTPException(status_code=404, detail="Shop not found")
        conn.execute(
            """
            UPDATE shops
            SET rate_bw = ?, rate_color = ?, duplex_discount = ?, a3_multiplier = ?,
                allow_color = COALESCE(?, allow_color), allow_duplex = COALESCE(?, allow_duplex),
                allow_a3 = COALESCE(?, allow_a3), allow_a5 = COALESCE(?, allow_a5),
                allow_a6 = COALESCE(?, allow_a6), allow_a7 = COALESCE(?, allow_a7),
                allow_letter = COALESCE(?, allow_letter), allow_legal = COALESCE(?, allow_legal),
                upi_id = ?, upi_display_name = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                new_bw, new_color, new_duplex, new_a3,
                _opt_int(body.allowColor), _opt_int(body.allowDuplex), _opt_int(body.allowA3), _opt_int(body.allowA5),
                _opt_int(body.allowA6), _opt_int(body.allowA7), _opt_int(body.allowLetter), _opt_int(body.allowLegal),
                new_upi, new_upi_name or shop["shop_name"], now, shop_id,
            ),
        )
        conn.execute(
            """
            INSERT INTO rate_audit_logs (
                shop_id, changed_by, changed_by_name, old_rate_bw, old_rate_color,
                new_rate_bw, new_rate_color, old_duplex_discount, new_duplex_discount,
                old_upi_id, new_upi_id, changed_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                shop_id,
                user["id"],
                user["name"],
                shop["rate_bw"],
                shop["rate_color"],
                new_bw,
                new_color,
                shop["duplex_discount"],
                new_duplex,
                shop["upi_id"],
                new_upi,
                now,
            ),
        )
    return {"success": True, "rateBw": new_bw, "rateColor": new_color, "upiId": new_upi}


@router.get("/orders")
def list_shop_orders(
    status_filter: str = "",
    q: str = "",
    user: dict = Depends(require_shop_member),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    """Return orders belonging ONLY to the authenticated user's `shop_id`."""
    shop_id = int(user["shop_id"])
    sql = "SELECT * FROM orders WHERE shop_id = ?"
    params: list[object] = [shop_id]
    if status_filter.strip():
        sql += " AND print_status = ?"
        params.append(status_filter.strip().upper())
    if q.strip():
        like = f"%{q.strip()}%"
        sql += (
            " AND (LOWER(order_code) LIKE LOWER(?) OR LOWER(customer_name) LIKE LOWER(?)"
            " OR LOWER(customer_phone) LIKE LOWER(?) OR LOWER(upi_utr) LIKE LOWER(?))"
        )
        params.extend([like, like, like, like])
    sql += " ORDER BY id DESC LIMIT 200"

    with db.connect() as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
        orders = []
        for r in rows:
            item = dict(r)
            files = conn.execute(
                "SELECT id, original_filename, page_count, deleted_at FROM order_files WHERE order_id = ? AND shop_id = ?",
                (r["id"], shop_id),
            ).fetchall()
            item["files"] = [dict(f) for f in files]
            orders.append(item)
    return {"success": True, "orders": orders}


@router.post("/orders/{order_id}/confirm-payment")
async def confirm_order_payment(
    order_id: int,
    user: dict = Depends(require_shop_member),
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    """Confirm Counter or UPI payment and dispatch job to print queue."""
    shop_id = int(user["shop_id"])
    now = utc_now_iso()
    with db.connect() as conn:
        order = conn.execute(
            "SELECT * FROM orders WHERE id = ? AND shop_id = ?",
            (order_id, shop_id),
        ).fetchone()
        if not order:
            raise HTTPException(status_code=404, detail="Order not found in your shop")
        conn.execute(
            """
            UPDATE orders
            SET payment_status = 'VERIFIED', print_status = 'QUEUED', updated_at = ?
            WHERE id = ? AND shop_id = ?
            """,
            (now, order_id, shop_id),
        )
    dispatch_notification(
        db=db,
        settings=settings,
        shop_id=shop_id,
        order_id=order_id,
        channel="WHATSAPP",
        recipient=order["customer_phone"],
        message=f"Payment verified for order {order['order_code']}. Printing started at Ankit Roy Print.",
    )
    from server.app import ws_hub_ref

    hub = ws_hub_ref()
    if hub is not None:
        await hub.broadcast_shop(shop_id, "NEW_JOB", {"orderCode": order["order_code"]})
    return {"success": True, "orderCode": order["order_code"], "printStatus": "QUEUED"}


@router.post("/orders/{order_id}/status")
async def patch_shop_order_status(
    order_id: int,
    body: OrderStatusPatchRequest,
    user: dict = Depends(require_shop_member),
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    shop_id = int(user["shop_id"])
    norm = body.status.strip().upper()
    if norm not in {"QUEUED", "ON_HOLD", "COMPLETED", "FAILED", "CANCELLED"}:
        raise HTTPException(status_code=400, detail="Unsupported order status")

    with db.connect() as conn:
        order = conn.execute(
            "SELECT * FROM orders WHERE id = ? AND shop_id = ?",
            (order_id, shop_id),
        ).fetchone()
        if not order:
            raise HTTPException(status_code=404, detail="Order not found in your shop")
        conn.execute(
            "UPDATE orders SET print_status = ?, hold_reason = ?, updated_at = ? WHERE id = ? AND shop_id = ?",
            (norm, body.holdReason.strip(), utc_now_iso(), order_id, shop_id),
        )

    if norm in {"COMPLETED", "CANCELLED"}:
        delete_order_files(db, settings.upload_dir, order_id)
    if norm == "QUEUED":
        from server.app import ws_hub_ref

        hub = ws_hub_ref()
        if hub is not None:
            await hub.broadcast_shop(shop_id, "HOLD_RESUMED", {"orderCode": order["order_code"]})
    return {"success": True, "status": norm}


@router.get("/staff")
def list_staff(
    user: dict = Depends(require_shopkeeper),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    shop_id = int(user["shop_id"])
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id, name, mobile, role, is_active, created_at FROM users WHERE shop_id = ? AND role = 'STAFF'",
            (shop_id,),
        ).fetchall()
    return {"success": True, "staff": [dict(r) for r in rows]}


@router.post("/staff")
def add_staff(
    body: CreateStaffRequest,
    user: dict = Depends(require_shopkeeper),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    shop_id = int(user["shop_id"])
    name = body.name.strip()
    mobile = body.mobile.strip()
    if not name or not mobile:
        raise HTTPException(status_code=400, detail="Name and mobile are required")
    try:
        pw_hash = hash_password(body.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    with db.connect() as conn:
        if conn.execute("SELECT id FROM users WHERE mobile = ?", (mobile,)).fetchone():
            raise HTTPException(status_code=409, detail="Mobile already registered")
        cur = conn.execute(
            """
            INSERT INTO users (role, shop_id, name, mobile, password_hash, is_active, created_at)
            VALUES ('STAFF', ?, ?, ?, ?, 1, ?)
            """,
            (shop_id, name, mobile, pw_hash, utc_now_iso()),
        )
        staff_id = int(cur.lastrowid)
    return {"success": True, "staff": {"id": staff_id, "name": name, "mobile": mobile, "role": "STAFF"}}


@router.delete("/staff/{staff_id}")
def delete_staff(
    staff_id: int,
    user: dict = Depends(require_shopkeeper),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    shop_id = int(user["shop_id"])
    with db.connect() as conn:
        cur = conn.execute(
            "DELETE FROM users WHERE id = ? AND shop_id = ? AND role = 'STAFF'",
            (staff_id, shop_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Staff member not found in your shop")
    return {"success": True}


@router.post("/change-password")
def change_shopkeeper_password(
    body: ChangePasswordRequest,
    user: dict = Depends(require_shopkeeper),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    """Change the authenticated shopkeeper password after verifying the current one."""
    with db.connect() as conn:
        stored = conn.execute(
            "SELECT password_hash FROM users WHERE id = ? AND is_active = 1",
            (user["id"],),
        ).fetchone()
        if not stored or not verify_password(body.currentPassword, stored["password_hash"]):
            raise HTTPException(status_code=400, detail="Current password is incorrect")
        if body.currentPassword == body.newPassword:
            raise HTTPException(status_code=400, detail="New password must be different")
        try:
            new_hash = hash_password(body.newPassword)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, user["id"]))
    return {"success": True}


@router.get("/reports")
def shop_reports(
    fromDate: str = "",
    toDate: str = "",
    user: dict = Depends(require_shop_member),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    f_date = fromDate.strip() or today
    t_date = toDate.strip() or today
    report = get_shop_report_data(db, shop_id=int(user["shop_id"]), from_date=f_date, to_date=t_date)
    return {"success": True, **report}


@router.get("/reports/export")
def export_shop_report(
    fromDate: str = "",
    toDate: str = "",
    format: str = "xlsx",
    user: dict = Depends(require_shop_member),
    db: ServerDatabase = Depends(get_db),
) -> Response:
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    f_date = fromDate.strip() or today
    t_date = toDate.strip() or today
    shop_id = int(user["shop_id"])
    with db.connect() as conn:
        shop = conn.execute("SELECT shop_name, shop_code FROM shops WHERE id = ?", (shop_id,)).fetchone()
    report = get_shop_report_data(db, shop_id=shop_id, from_date=f_date, to_date=t_date)
    fmt = format.strip().lower()
    if fmt == "csv":
        data = render_report_csv(report)
        return Response(
            content=data,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{shop["shop_code"]}_{f_date}_{t_date}.csv"'},
        )
    if fmt == "pdf":
        data = render_report_pdf(shop["shop_name"], report)
        return Response(
            content=data,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{shop["shop_code"]}_{f_date}_{t_date}.pdf"'},
        )
    data = render_report_xlsx(shop["shop_name"], report)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{shop["shop_code"]}_{f_date}_{t_date}.xlsx"'},
    )


@router.get("/notifications")
def list_shop_notifications(
    user: dict = Depends(require_shop_member),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM notification_logs WHERE shop_id = ? ORDER BY id DESC LIMIT 50",
            (int(user["shop_id"]),),
        ).fetchall()
    return {"success": True, "notifications": [dict(r) for r in rows]}
