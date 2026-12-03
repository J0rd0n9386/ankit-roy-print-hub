"""Desktop Print Agent API, signed file streaming, WebSocket push, and Razorpay renewal/webhooks."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from pydantic import BaseModel

from server.config import ServerSettings
from server.db import ServerDatabase, utc_now_iso
from server.security import authenticate_agent, get_db, get_settings
from server.services.files import delete_order_files, sign_file_download, verify_file_download
from server.services.notifications import dispatch_notification
from server.services.payments import (
    create_razorpay_order,
    verify_razorpay_payment_signature,
    verify_razorpay_webhook_signature,
)
from server.services.pricing import validate_rate_decimal, validate_upi_id

router = APIRouter(tags=["agent"])


class HeartbeatRequest(BaseModel):
    shopId: str
    token: str = ""
    machineId: str = ""
    printerName: str = ""
    printerStatus: str = ""
    printerMessage: str = ""


class UpdateStatusRequest(BaseModel):
    orderId: str
    status: str
    shopId: str = ""
    token: str = ""
    holdReason: str = ""


class UpdateCredentialsRequest(BaseModel):
    shopId: str
    token: str = ""
    rateBw: float
    rateColor: float
    duplexDiscount: float = 0.0
    upiId: str = ""
    upiName: str = ""


class CreateRenewOrderRequest(BaseModel):
    shopId: str
    token: str = ""
    planId: str


class VerifyRenewOrderRequest(BaseModel):
    shopId: str
    token: str = ""
    planId: str
    rzpOrderId: str
    paymentId: str
    signature: str


def _is_expired(expires_at: str) -> bool:
    try:
        exp_dt = datetime.fromisoformat(expires_at)
        if exp_dt.tzinfo is None:
            exp_dt = exp_dt.replace(tzinfo=UTC)
        return exp_dt < datetime.now(UTC)
    except Exception:
        return False


@router.post("/api/agent/heartbeat")
def agent_heartbeat(
    body: HeartbeatRequest,
    x_agent_token: str = Header(default=""),
    x_machine_id: str = Header(default=""),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    tok = x_agent_token or body.token
    mach = x_machine_id or body.machineId
    shop = authenticate_agent(db=db, shop_code=body.shopId, token=tok, machine_id=mach)
    now = utc_now_iso()
    p_name = body.printerName.strip()[:120]
    p_status = body.printerStatus.strip().upper()[:32]
    p_msg = body.printerMessage.strip()[:240]
    with db.connect() as conn:
        if p_status or p_name:
            conn.execute(
                """
                UPDATE shops
                SET agent_last_seen = ?, printer_name = ?, printer_status = ?, printer_message = ?
                WHERE id = ?
                """,
                (now, p_name or shop.get("printer_name", ""), p_status or "UNKNOWN", p_msg, shop["id"]),
            )
        else:
            conn.execute(
                "UPDATE shops SET agent_last_seen = ? WHERE id = ?",
                (now, shop["id"]),
            )
    return {
        "success": True,
        "shopId": shop["shop_code"],
        "shopSlug": shop.get("shop_slug") or shop["shop_code"].lower(),
        "shopName": shop["shop_name"],
        "phone": shop["mobile"],
        "rateBw": shop["rate_bw"],
        "rateColor": shop["rate_color"],
        "duplexDiscount": shop["duplex_discount"],
        "upiId": shop["upi_id"],
        "upiName": shop["upi_display_name"],
        "expiresAt": shop["expires_at"],
        "isExpired": _is_expired(shop["expires_at"]),
        "status": shop["status"],
    }


@router.get("/api/agent/pending-jobs")
def agent_pending_jobs(
    shopId: str = "",
    token: str = "",
    machineId: str = "",
    x_agent_token: str = Header(default=""),
    x_machine_id: str = Header(default=""),
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> list[dict[str, object]]:
    shop = authenticate_agent(
        db=db,
        shop_code=shopId,
        token=x_agent_token or token,
        machine_id=x_machine_id or machineId,
        bind_machine_if_empty=False,
    )
    if shop["status"] == "OFF" or _is_expired(shop["expires_at"]):
        return []

    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT * FROM orders
            WHERE shop_id = ?
              AND print_status = 'QUEUED'
              AND payment_status IN ('VERIFIED', 'PAID')
            ORDER BY id ASC LIMIT 50
            """,
            (shop["id"],),
        ).fetchall()
        jobs: list[dict[str, object]] = []
        for r in rows:
            files = conn.execute(
                "SELECT id, original_filename FROM order_files WHERE order_id = ? AND shop_id = ? AND deleted_at = ''",
                (r["id"], shop["id"]),
            ).fetchall()
            file_entries = []
            for f in files:
                exp, sig = sign_file_download(f["id"], shop["id"], settings.secret_key, ttl_seconds=600)
                file_entries.append(
                    {
                        "id": f["id"],
                        "filename": f["original_filename"],
                        "download_url": f"/api/agent/files/{f['id']}?shopId={shop['shop_code']}&exp={exp}&sig={sig}",
                    }
                )
            jobs.append(
                {
                    "id": r["id"],
                    "order_id": r["id"],
                    "order_code": r["order_code"],
                    "filename": json.dumps([f["filename"] for f in file_entries]),
                    "files": file_entries,
                    "copies": r["copies"],
                    "color_mode": r["color_mode"],
                    "duplex_mode": r["duplex_mode"],
                    "paper_size": r["paper_size"],
                    "orientation": r["orientation"],
                    "custom_pages": r["custom_pages"],
                    "total_pages": r["billed_pages"],
                    "amount": r["calculated_amount"],
                    "payment_mode": "UPI_PENDING"
                    if r["payment_method"] == "UPI" and r["payment_status"] == "PENDING"
                    else r["payment_method"],
                    "print_status": r["print_status"],
                }
            )
    return jobs


@router.get("/api/agent/files/{file_id}")
def download_signed_agent_file(
    file_id: int,
    shopId: str = "",
    exp: int = 0,
    sig: str = "",
    x_agent_token: str = Header(default=""),
    x_machine_id: str = Header(default=""),
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> Response:
    """Serve customer PDF only to the owning shop's authenticated agent with valid HMAC signature."""
    shop = authenticate_agent(
        db=db,
        shop_code=shopId,
        token=x_agent_token,
        machine_id=x_machine_id,
        bind_machine_if_empty=False,
    )
    if not verify_file_download(file_id, shop["id"], exp, sig, settings.secret_key):
        raise HTTPException(status_code=403, detail="Expired or invalid file download signature")

    with db.connect() as conn:
        file_row = conn.execute(
            "SELECT * FROM order_files WHERE id = ? AND shop_id = ? AND deleted_at = ''",
            (file_id, shop["id"]),
        ).fetchone()
    if not file_row:
        raise HTTPException(status_code=404, detail="File not found or already deleted")

    disk_path = (settings.upload_dir / file_row["storage_key"]).resolve()
    if settings.upload_dir.resolve() not in disk_path.parents or not disk_path.is_file():
        raise HTTPException(status_code=404, detail="File missing from storage")

    return Response(
        content=disk_path.read_bytes(),
        media_type="application/pdf",
        headers={"Cache-Control": "no-store"},
    )


@router.post("/api/agent/update-status")
def agent_update_status(
    body: UpdateStatusRequest,
    x_agent_token: str = Header(default=""),
    x_machine_id: str = Header(default=""),
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    shop = authenticate_agent(
        db=db,
        shop_code=body.shopId,
        token=x_agent_token or body.token,
        machine_id=x_machine_id,
        bind_machine_if_empty=False,
    )
    norm_status = body.status.strip().upper()
    if norm_status not in {"QUEUED", "PRINTING", "ON_HOLD", "COMPLETED", "FAILED", "CANCELLED"}:
        raise HTTPException(status_code=400, detail=f"Unsupported status: {body.status}")

    try:
        numeric_order_id = int(body.orderId)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Invalid orderId") from exc

    with db.connect() as conn:
        order = conn.execute(
            "SELECT * FROM orders WHERE id = ? AND shop_id = ?",
            (numeric_order_id, shop["id"]),
        ).fetchone()
        if not order:
            raise HTTPException(status_code=404, detail="Order not found for this shop")

        payment_status = order["payment_status"]
        if norm_status == "QUEUED" and payment_status == "PENDING":
            payment_status = "VERIFIED"

        conn.execute(
            """
            UPDATE orders
            SET print_status = ?, payment_status = ?, hold_reason = ?, updated_at = ?
            WHERE id = ? AND shop_id = ?
            """,
            (norm_status, payment_status, body.holdReason.strip(), utc_now_iso(), order["id"], shop["id"]),
        )

    if norm_status in {"COMPLETED", "CANCELLED"}:
        delete_order_files(db, settings.upload_dir, int(order["id"]))
        if norm_status == "COMPLETED" and order["customer_phone"]:
            dispatch_notification(
                db=db,
                settings=settings,
                shop_id=shop["id"],
                order_id=order["id"],
                channel="WHATSAPP",
                recipient=order["customer_phone"],
                message=f"Order {order['order_code']} is printed and ready at {shop['shop_name']}!",
            )
    return {"success": True, "orderId": order["id"], "status": norm_status}


@router.post("/api/agent/update-credentials")
def agent_update_credentials(
    body: UpdateCredentialsRequest,
    x_agent_token: str = Header(default=""),
    x_machine_id: str = Header(default=""),
    db: ServerDatabase = Depends(get_db),
) -> dict[str, object]:
    """Update shop rates and UPI VPA from the authenticated agent with rate-audit logging."""
    shop = authenticate_agent(
        db=db,
        shop_code=body.shopId,
        token=x_agent_token or body.token,
        machine_id=x_machine_id,
        bind_machine_if_empty=False,
    )
    new_bw = float(validate_rate_decimal(body.rateBw, field_name="rateBw"))
    new_color = float(validate_rate_decimal(body.rateColor, field_name="rateColor"))
    new_duplex = float(validate_rate_decimal(body.duplexDiscount, field_name="duplexDiscount"))
    new_upi = validate_upi_id(body.upiId)
    new_upi_name = body.upiName.strip() or shop["upi_display_name"] or shop["shop_name"]
    now = utc_now_iso()

    with db.connect() as conn:
        conn.execute(
            """
            UPDATE shops
            SET rate_bw = ?, rate_color = ?, duplex_discount = ?, upi_id = ?, upi_display_name = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_bw, new_color, new_duplex, new_upi, new_upi_name, now, shop["id"]),
        )
        conn.execute(
            """
            INSERT INTO rate_audit_logs (
                shop_id, changed_by, changed_by_name, old_rate_bw, old_rate_color,
                new_rate_bw, new_rate_color, old_duplex_discount, new_duplex_discount,
                old_upi_id, new_upi_id, changed_at
            )
            VALUES (?, NULL, 'Agent App', ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                shop["id"],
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
    return {"success": True}


@router.get("/api/agent/plans")
def get_plans(db: ServerDatabase = Depends(get_db)) -> dict[str, object]:
    with db.connect() as conn:
        rows = conn.execute("SELECT id, name, days, price, popular FROM plans WHERE is_active = 1 AND id = 'membership50' ORDER BY days").fetchall()
    return {"plans": [dict(r) for r in rows]}


@router.post("/api/agent/create-renew-order")
def agent_create_renew_order(
    body: CreateRenewOrderRequest,
    x_agent_token: str = Header(default=""),
    x_machine_id: str = Header(default=""),
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    shop = authenticate_agent(
        db=db,
        shop_code=body.shopId,
        token=x_agent_token or body.token,
        machine_id=x_machine_id,
        bind_machine_if_empty=False,
    )
    with db.connect() as conn:
        if body.planId != "membership50":
            raise HTTPException(400, "Select the monthly shop membership")
        plan = conn.execute("SELECT * FROM plans WHERE id = ? AND is_active = 1", (body.planId,)).fetchone()
        if not plan:
            raise HTTPException(status_code=404, detail="Subscription plan not found")
        rzp = create_razorpay_order(
            settings=settings,
            amount_inr=float(plan["price"]),
            receipt=f"RENEW-{shop['shop_code']}-{plan['id']}",
        )
        conn.execute(
            """
            INSERT INTO subscription_payments (shop_id, plan_id, rzp_order_id, amount, status, created_at)
            VALUES (?, ?, ?, ?, 'CREATED', ?)
            """,
            (shop["id"], plan["id"], rzp["orderId"], float(plan["price"]), utc_now_iso()),
        )
    return {"success": True, **rzp, "plan": dict(plan)}


def _apply_subscription_renewal(db: ServerDatabase, rzp_order_id: str, rzp_payment_id: str) -> str:
    now_dt = datetime.now(UTC)
    now = now_dt.isoformat(timespec="seconds")
    lock = " FOR UPDATE" if db.is_postgres else ""
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        sub = conn.execute(f"SELECT * FROM subscription_payments WHERE rzp_order_id = ?{lock}", (rzp_order_id,)).fetchone()
        if not sub:
            raise HTTPException(status_code=404, detail="Renewal order not found")
        if sub["status"] == "PAID":
            shop = conn.execute("SELECT expires_at FROM shops WHERE id = ?", (sub["shop_id"],)).fetchone()
            return str(shop["expires_at"])

        plan = conn.execute("SELECT days FROM plans WHERE id = ?", (sub["plan_id"],)).fetchone()
        shop = conn.execute("SELECT expires_at FROM shops WHERE id = ?", (sub["shop_id"],)).fetchone()
        try:
            current_exp = datetime.fromisoformat(shop["expires_at"])
        except Exception:
            current_exp = now_dt
        if shop["expires_at"].startswith("9999"):
            return shop["expires_at"]
        new_exp = (max(now_dt, current_exp) + timedelta(days=int(plan["days"]))).isoformat(timespec="seconds")
        conn.execute(
            "UPDATE subscription_payments SET status = 'PAID', rzp_payment_id = ?, verified_at = ? WHERE id = ?",
            (rzp_payment_id, now, sub["id"]),
        )
        conn.execute("UPDATE shops SET expires_at = ?, updated_at = ? WHERE id = ?", (new_exp, now, sub["shop_id"]))
        return new_exp


@router.post("/api/agent/verify-renew-order")
def agent_verify_renew_order(
    body: VerifyRenewOrderRequest,
    x_agent_token: str = Header(default=""),
    x_machine_id: str = Header(default=""),
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    authenticate_agent(
        db=db,
        shop_code=body.shopId,
        token=x_agent_token or body.token,
        machine_id=x_machine_id,
        bind_machine_if_empty=False,
    )
    if not verify_razorpay_payment_signature(
        razorpay_order_id=body.rzpOrderId,
        razorpay_payment_id=body.paymentId,
        razorpay_signature=body.signature,
        key_secret=settings.razorpay_key_secret,
    ):
        raise HTTPException(status_code=400, detail="Invalid Razorpay payment signature")

    with db.connect() as conn:
        sub = conn.execute("SELECT plan_id FROM subscription_payments WHERE rzp_order_id=?", (body.rzpOrderId,)).fetchone()
        if sub and sub["plan_id"] == "membership50":
            raise HTTPException(409, "Awaiting confirmed capture from Razorpay")
    new_exp = _apply_subscription_renewal(db, body.rzpOrderId, body.paymentId)
    return {"success": True, "expiresAt": new_exp}


@router.post("/api/razorpay/webhook")
async def razorpay_webhook(
    request: Request,
    x_razorpay_signature: str = Header(default=""),
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    raw_body = await request.body()
    if not verify_razorpay_webhook_signature(
        raw_body=raw_body,
        signature_header=x_razorpay_signature,
        webhook_secret=settings.razorpay_webhook_secret,
    ):
        raise HTTPException(status_code=400, detail="Invalid Razorpay webhook signature")

    event = json.loads(raw_body.decode("utf-8"))
    if event.get("event") in {"payment.captured", "order.paid"}:
        pay_entity = event.get("payload", {}).get("payment", {}).get("entity", {})
        rzp_order_id = str(pay_entity.get("order_id") or "")
        rzp_payment_id = str(pay_entity.get("id") or "")
        if rzp_order_id:
            with db.connect() as conn:
                sub = conn.execute(
                    "SELECT id, plan_id FROM subscription_payments WHERE rzp_order_id = ?", (rzp_order_id,)
                ).fetchone()
                cust_order = conn.execute(
                    "SELECT id, shop_id, order_code FROM orders WHERE rzp_order_id = ?", (rzp_order_id,)
                ).fetchone()
            if sub:
                if sub["plan_id"] == "membership50" and (pay_entity.get("status") != "captured" or
                        pay_entity.get("amount") != 5000 or pay_entity.get("currency") != "INR" or not rzp_payment_id):
                    raise HTTPException(400, "Membership capture does not match order")
                _apply_subscription_renewal(db, rzp_order_id, rzp_payment_id)
            elif cust_order:
                with db.connect() as conn:
                    updated = conn.execute(
                        """
                        UPDATE orders
                        SET payment_status = 'PAID', rzp_payment_id = ?, print_status = 'QUEUED', updated_at = ?
                        WHERE id = ? AND print_status = 'PAYMENT_PENDING'
                        """,
                        (rzp_payment_id, utc_now_iso(), cust_order["id"]),
                    )
                from server.app import ws_hub_ref

                hub = ws_hub_ref()
                if updated.rowcount and hub is not None:
                    await hub.broadcast_shop(
                        cust_order["shop_id"], "NEW_JOB", {"orderCode": cust_order["order_code"]}
                    )
    return {"success": True}


@router.get("/api/agent/version")
def agent_version(settings: ServerSettings = Depends(get_settings)) -> dict[str, object]:
    return {
        "version": settings.agent_release_version,
        "downloadUrl": settings.agent_download_url,
        "sha256": settings.agent_sha256,
        "signature": settings.agent_update_signature,
        "notes": "Ankit Roy Print Agent release",
    }


@router.websocket("/ws/agent")
async def agent_websocket(websocket: WebSocket, shopId: str = "") -> None:
    db: ServerDatabase = websocket.app.state.db
    hub = websocket.app.state.ws_hub
    tok = websocket.headers.get("x-agent-token", "")
    mach = websocket.headers.get("x-machine-id", "")
    try:
        shop = authenticate_agent(
            db=db,
            shop_code=shopId,
            token=tok,
            machine_id=mach,
            bind_machine_if_empty=False,
        )
    except HTTPException:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    await hub.register(shop["id"], websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        await hub.unregister(shop["id"], websocket)
