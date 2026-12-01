"""Customer QR upload, live server-side quoting, UPI/Counter/Razorpay checkout, and tracking."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from server.config import ServerSettings
from server.db import ServerDatabase, utc_now_iso
from server.security import get_db, get_settings, sign_payload, verify_signed_payload
from server.services.files import store_uploaded_document
from server.services.notifications import dispatch_notification
from server.services.payments import (
    build_upi_intent_and_qr,
    create_razorpay_order,
    validate_upi_utr,
    verify_razorpay_payment_signature,
)
from server.services.pricing import calculate_order_quote

router = APIRouter(prefix="/api/public", tags=["public"])


class RepriceRequest(BaseModel):
    uploadTokens: list[str]
    copies: int = 1
    colorMode: str = "bw"
    duplexMode: str = "simplex"
    paperSize: str = "A4"
    orientation: str = "portrait"
    customPages: str = ""


class CreateCustomerOrderRequest(BaseModel):
    uploadTokens: list[str]
    customerName: str = ""
    customerPhone: str = ""
    paymentMethod: str = "UPI"
    copies: int = 1
    colorMode: str = "bw"
    duplexMode: str = "simplex"
    paperSize: str = "A4"
    orientation: str = "portrait"
    customPages: str = ""


class SubmitUpiUtrRequest(BaseModel):
    utr: str


class VerifyCustomerRazorpayRequest(BaseModel):
    rzpOrderId: str
    paymentId: str
    signature: str


def _load_active_shop(db: ServerDatabase, shop_code: str) -> dict[str, Any]:
    clean = shop_code.strip()
    with db.connect() as conn:
        row = conn.execute(
            "SELECT * FROM shops WHERE UPPER(shop_code) = UPPER(?) OR LOWER(shop_slug) = LOWER(?)",
            (clean, clean),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Shop not found")
    shop = dict(row)
    if shop["status"] == "OFF":
        raise HTTPException(status_code=403, detail="This shop is currently offline")
    try:
        exp_dt = datetime.fromisoformat(shop["expires_at"])
        if exp_dt.tzinfo is None:
            exp_dt = exp_dt.replace(tzinfo=UTC)
        if exp_dt < datetime.now(UTC):
            raise HTTPException(status_code=403, detail="This shop subscription has expired")
    except HTTPException:
        raise
    except Exception:
        pass
    return shop


@router.get("/shops/{shop_code}")
def get_public_shop(
    shop_code: str,
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    shop = _load_active_shop(db, shop_code)
    return {
        "success": True,
        "shop": {
            "allowColor": bool(shop["allow_color"]),
            "allowDuplex": bool(shop["allow_duplex"]),
            "allowA3": bool(shop["allow_a3"]),
            "allowA5": bool(shop["allow_a5"]),
            "allowA6": bool(shop["allow_a6"]),
            "allowA7": bool(shop["allow_a7"]),
            "allowLetter": bool(shop["allow_letter"]),
            "allowLegal": bool(shop["allow_legal"]),
            "shopCode": shop["shop_code"],
            "shopSlug": shop.get("shop_slug") or shop["shop_code"].lower(),
            "shopName": shop["shop_name"],
            "city": shop["city"],
            "rateBw": shop["rate_bw"],
            "rateColor": shop["rate_color"],
            "duplexDiscount": shop["duplex_discount"],
            "a3Multiplier": shop["a3_multiplier"],
            "upiEnabled": bool(shop["upi_id"]),
            "upiId": shop["upi_id"],
            "upiDisplayName": shop["upi_display_name"] or shop["shop_name"],
            "razorpayEnabled": bool(settings.razorpay_key_id and settings.razorpay_key_secret),
            "counterEnabled": True,
        },
    }


@router.post("/shops/{shop_code}/quote")
async def upload_and_quote(
    shop_code: str,
    files: list[UploadFile] = File(...),
    copies: int = Form(1),
    colorMode: str = Form("bw"),
    duplexMode: str = Form("simplex"),
    paperSize: str = Form("A4"),
    orientation: str = Form("portrait"),
    customPages: str = Form(""),
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    """Validate uploaded PDFs/images, count actual pages, and calculate authoritative price."""
    shop = _load_active_shop(db, shop_code)
    if not files:
        raise HTTPException(status_code=400, detail="Please upload at least one PDF or image file")

    total_pages = 0
    upload_tokens: list[str] = []
    file_summaries: list[dict[str, object]] = []

    for f in files:
        stored = await store_uploaded_document(
            upload=f,
            upload_dir=settings.upload_dir,
            shop_id=shop["id"],
            ttl_minutes=settings.file_ttl_minutes,
        )
        total_pages += stored.page_count
        tok = sign_payload(
            {
                "shop_id": shop["id"],
                "storage_key": stored.storage_key,
                "original_filename": stored.original_filename,
                "content_type": stored.content_type,
                "size_bytes": stored.size_bytes,
                "page_count": stored.page_count,
                "expires_at": stored.expires_at,
            },
            settings.secret_key,
            ttl_seconds=settings.file_ttl_minutes * 60,
        )
        upload_tokens.append(tok)
        file_summaries.append({"filename": stored.original_filename, "pages": stored.page_count})

    quote = calculate_order_quote(
        shop=shop,
        total_document_pages=total_pages,
        copies=copies,
        color_mode=colorMode,
        duplex_mode=duplexMode,
        paper_size=paperSize,
        custom_pages=customPages,
    )
    return {
        "success": True,
        "files": file_summaries,
        "uploadTokens": upload_tokens,
        "totalPages": quote.total_pages,
        "billedPages": quote.billed_pages,
        "totalAmount": quote.total_amount,
        "breakdown": quote.breakdown_json,
    }


def _decode_upload_tokens(tokens: list[str], shop_id: int, secret_key: str) -> list[dict[str, Any]]:
    if not tokens:
        raise HTTPException(status_code=400, detail="No uploaded files referenced")
    decoded: list[dict[str, Any]] = []
    for tok in tokens:
        claims = verify_signed_payload(tok, secret_key)
        if int(claims.get("shop_id", 0)) != shop_id:
            raise HTTPException(status_code=403, detail="Uploaded file does not belong to this shop")
        decoded.append(claims)
    return decoded


@router.post("/shops/{shop_code}/reprice")
def reprice_staged_files(
    shop_code: str,
    body: RepriceRequest,
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    """Recalculate live server price when customer changes print options."""
    shop = _load_active_shop(db, shop_code)
    files = _decode_upload_tokens(body.uploadTokens, shop["id"], settings.secret_key)
    total_pages = sum(int(f["page_count"]) for f in files)
    quote = calculate_order_quote(
        shop=shop,
        total_document_pages=total_pages,
        copies=body.copies,
        color_mode=body.colorMode,
        duplex_mode=body.duplexMode,
        paper_size=body.paperSize,
        custom_pages=body.customPages,
    )
    return {
        "success": True,
        "totalPages": quote.total_pages,
        "billedPages": quote.billed_pages,
        "totalAmount": quote.total_amount,
        "breakdown": quote.breakdown_json,
    }


@router.post("/shops/{shop_code}/orders")
async def create_customer_order(
    shop_code: str,
    body: CreateCustomerOrderRequest,
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    """Create a print order with immutable price snapshot and payment instructions."""
    shop = _load_active_shop(db, shop_code)
    if settings.app_env == "production":
        try:
            seen = datetime.fromisoformat(shop["agent_last_seen"])
            age = (datetime.now(UTC) - seen).total_seconds()
        except (TypeError, ValueError):
            age = float("inf")
        if not 0 <= age <= 120:
            raise HTTPException(status_code=503, detail="Shop agent is offline. Try again later.")
    files = _decode_upload_tokens(body.uploadTokens, shop["id"], settings.secret_key)
    total_pages = sum(int(f["page_count"]) for f in files)

    method = body.paymentMethod.strip().upper()
    if method not in {"UPI", "COUNTER", "RAZORPAY"}:
        raise HTTPException(status_code=400, detail="Unsupported payment method (choose UPI, COUNTER, or RAZORPAY)")
    if method == "UPI" and not shop["upi_id"]:
        raise HTTPException(status_code=400, detail="UPI is not configured for this shop. Choose Counter or Online.")

    quote = calculate_order_quote(
        shop=shop,
        total_document_pages=total_pages,
        copies=body.copies,
        color_mode=body.colorMode,
        duplex_mode=body.duplexMode,
        paper_size=body.paperSize,
        custom_pages=body.customPages,
    )
    orient = "landscape" if body.orientation.strip().lower() == "landscape" else "portrait"
    order_code = f"ARP-{secrets.token_hex(3).upper()}"
    now = utc_now_iso()

    rzp_payload: dict[str, object] | None = None
    rzp_order_id = ""
    if method == "RAZORPAY":
        rzp_payload = create_razorpay_order(
            settings=settings,
            amount_inr=quote.total_amount,
            receipt=order_code,
        )
        rzp_order_id = str(rzp_payload["orderId"])

    with db.connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO orders (
                shop_id, order_code, customer_name, customer_phone, payment_method,
                payment_status, rzp_order_id, print_status, copies, color_mode,
                duplex_mode, paper_size, orientation, custom_pages, total_pages,
                billed_pages, rate_bw_snapshot, rate_color_snapshot,
                duplex_discount_snapshot, a3_multiplier_snapshot,
                pricing_breakdown_json, calculated_amount, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, 'PENDING', ?, 'PAYMENT_PENDING', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                shop["id"],
                order_code,
                body.customerName.strip(),
                body.customerPhone.strip(),
                method,
                rzp_order_id,
                quote.copies,
                quote.color_mode,
                quote.duplex_mode,
                quote.paper_size,
                orient,
                body.customPages.strip(),
                quote.total_pages,
                quote.billed_pages,
                quote.rate_bw_snapshot,
                quote.rate_color_snapshot,
                quote.duplex_discount_snapshot,
                quote.a3_multiplier_snapshot,
                quote.breakdown_json,
                quote.total_amount,
                now,
                now,
            ),
        )
        order_id = int(cur.lastrowid)
        for f in files:
            conn.execute(
                """
                INSERT INTO order_files (
                    order_id, shop_id, storage_key, original_filename, content_type,
                    size_bytes, page_count, expires_at, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order_id,
                    shop["id"],
                    f["storage_key"],
                    f["original_filename"],
                    f["content_type"],
                    int(f["size_bytes"]),
                    int(f["page_count"]),
                    f["expires_at"],
                    now,
                ),
            )

    res: dict[str, object] = {
        "success": True,
        "orderCode": order_code,
        "paymentMethod": method,
        "paymentStatus": "PENDING",
        "printStatus": "PAYMENT_PENDING",
        "totalAmount": quote.total_amount,
        "billedPages": quote.billed_pages,
    }
    if method == "UPI":
        res["upi"] = build_upi_intent_and_qr(
            upi_id=shop["upi_id"],
            payee_name=shop["upi_display_name"] or shop["shop_name"],
            amount=quote.total_amount,
            order_code=order_code,
        )
    elif method == "RAZORPAY" and rzp_payload:
        res["razorpay"] = rzp_payload
    return res


@router.post("/orders/{order_code}/submit-upi")
async def submit_upi_utr(
    order_code: str,
    body: SubmitUpiUtrRequest,
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    """Record customer's 12-digit UPI UTR reference and alert the shopkeeper."""
    utr = validate_upi_utr(body.utr)
    with db.connect() as conn:
        order = conn.execute(
            "SELECT * FROM orders WHERE order_code = ?",
            (order_code.strip().upper(),),
        ).fetchone()
        if not order:
            raise HTTPException(status_code=404, detail="Order not found")
        if order["payment_method"] != "UPI":
            raise HTTPException(status_code=400, detail="Order is not a UPI payment order")
        conn.execute(
            "UPDATE orders SET upi_utr = ?, updated_at = ? WHERE id = ?",
            (utr, utc_now_iso(), order["id"]),
        )
        shop = conn.execute("SELECT mobile, shop_name FROM shops WHERE id = ?", (order["shop_id"],)).fetchone()

    if shop:
        dispatch_notification(
            db=db,
            settings=settings,
            shop_id=order["shop_id"],
            order_id=order["id"],
            channel="WHATSAPP",
            recipient=shop["mobile"],
            message=f"UPI UTR {utr} submitted for {order['order_code']} (Rs {order['calculated_amount']:.2f}). Verify in Dashboard.",
        )
    from server.app import ws_hub_ref

    hub = ws_hub_ref()
    if hub is not None:
        await hub.broadcast_shop(order["shop_id"], "UPI_UTR_SUBMITTED", {"orderCode": order["order_code"]})
    return {"success": True, "orderCode": order["order_code"], "upiUtr": utr}


@router.post("/orders/{order_code}/verify-razorpay")
async def verify_customer_razorpay(
    order_code: str,
    body: VerifyCustomerRazorpayRequest,
    db: ServerDatabase = Depends(get_db),
    settings: ServerSettings = Depends(get_settings),
) -> dict[str, object]:
    if not verify_razorpay_payment_signature(
        razorpay_order_id=body.rzpOrderId,
        razorpay_payment_id=body.paymentId,
        razorpay_signature=body.signature,
        key_secret=settings.razorpay_key_secret,
    ):
        raise HTTPException(status_code=400, detail="Invalid Razorpay payment signature")

    with db.connect() as conn:
        order = conn.execute(
            "SELECT * FROM orders WHERE order_code = ?",
            (order_code.strip().upper(),),
        ).fetchone()
        if not order or order["rzp_order_id"] != body.rzpOrderId:
            raise HTTPException(status_code=404, detail="Razorpay order mismatch")
        updated = conn.execute(
            """
            UPDATE orders
            SET payment_status = 'PAID', rzp_payment_id = ?, print_status = 'QUEUED', updated_at = ?
            WHERE id = ? AND print_status = 'PAYMENT_PENDING'
            """,
            (body.paymentId, utc_now_iso(), order["id"]),
        )
        if updated.rowcount == 0:
            current = conn.execute("SELECT print_status FROM orders WHERE id=?", (order["id"],)).fetchone()
            return {"success": True, "orderCode": order["order_code"], "printStatus": current["print_status"]}
    from server.app import ws_hub_ref

    hub = ws_hub_ref()
    if hub is not None:
        await hub.broadcast_shop(order["shop_id"], "NEW_JOB", {"orderCode": order["order_code"]})
    return {"success": True, "orderCode": order["order_code"], "printStatus": "QUEUED"}


@router.get("/orders/{order_code}")
def track_customer_order(order_code: str, db: ServerDatabase = Depends(get_db)) -> dict[str, object]:
    with db.connect() as conn:
        order = conn.execute(
            """
            SELECT o.order_code, o.payment_method, o.payment_status, o.upi_utr,
                   o.print_status, o.copies, o.color_mode, o.duplex_mode, o.paper_size,
                   o.billed_pages, o.calculated_amount, o.hold_reason, o.created_at, o.updated_at,
                   s.shop_name, s.shop_code, s.shop_slug
            FROM orders o
            JOIN shops s ON s.id = o.shop_id
            WHERE o.order_code = ?
            """,
            (order_code.strip().upper(),),
        ).fetchone()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return {"success": True, "order": dict(order)}
