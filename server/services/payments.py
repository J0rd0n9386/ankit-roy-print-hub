"""UPI deep-link/QR generation and server-side Razorpay signature/webhook verification."""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import re
from urllib.parse import quote

import httpx
import qrcode
from fastapi import HTTPException

from server.config import ServerSettings

_UTR_RE = re.compile(r"^[A-Za-z0-9]{6,35}$")


def encode_qr_data_url(payload: str, *, box_size: int = 10) -> str:
    """Encode any string payload into an offline base64 PNG data URI."""
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=box_size, border=2)
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#1C2B4A", back_color="#FFFFFF")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def build_upi_intent_and_qr(
    *,
    upi_id: str,
    payee_name: str,
    amount: float,
    order_code: str,
) -> dict[str, str]:
    """Generate an NPCI-compatible `upi://pay` URI and embedded PNG QR data URI."""
    clean_vpa = (upi_id or "").strip()
    if not clean_vpa:
        raise HTTPException(status_code=400, detail="Shop has not configured a UPI ID yet")

    pn = quote((payee_name or "Ankit Roy Print").strip()[:50])
    tr = quote(order_code)
    tn = quote(f"Ankit Roy Print {order_code}")
    amt = f"{amount:.2f}"
    upi_uri = f"upi://pay?pa={quote(clean_vpa)}&pn={pn}&am={amt}&tr={tr}&tn={tn}&cu=INR"
    qr_data_url = encode_qr_data_url(upi_uri, box_size=10)
    return {"upiUri": upi_uri, "upiId": clean_vpa, "qrDataUrl": qr_data_url, "amount": amt}


def validate_upi_utr(utr: str) -> str:
    clean = (utr or "").strip()
    if not _UTR_RE.match(clean):
        raise HTTPException(
            status_code=400,
            detail="Invalid UPI UTR/reference number (expected 6-35 alphanumeric characters)",
        )
    return clean


def create_razorpay_order(
    *,
    settings: ServerSettings,
    amount_inr: float,
    receipt: str,
) -> dict[str, object]:
    """Create a Razorpay order server-side without ever exposing key_secret."""
    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        raise HTTPException(
            status_code=503,
            detail="Razorpay server credentials are not configured. Set RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET.",
        )
    amount_paise = int(round(amount_inr * 100))
    if amount_paise < 100:
        raise HTTPException(status_code=400, detail="Razorpay minimum payable amount is ₹1.00")

    resp = httpx.post(
        "https://api.razorpay.com/v1/orders",
        auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
        json={"amount": amount_paise, "currency": "INR", "receipt": receipt[:40]},
        timeout=12.0,
    )
    if resp.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"Razorpay order creation failed: {resp.text}")
    data = resp.json()
    return {
        "orderId": data["id"],
        "amountPaise": data["amount"],
        "currency": data["currency"],
        "keyId": settings.razorpay_key_id,
    }


def verify_razorpay_payment_signature(
    *,
    razorpay_order_id: str,
    razorpay_payment_id: str,
    razorpay_signature: str,
    key_secret: str,
) -> bool:
    """Verify Razorpay Checkout payment signature using HMAC-SHA256."""
    if not key_secret or not razorpay_order_id or not razorpay_payment_id or not razorpay_signature:
        return False
    msg = f"{razorpay_order_id}|{razorpay_payment_id}".encode()
    expected = hmac.new(key_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, razorpay_signature.strip())


def verify_razorpay_webhook_signature(
    *,
    raw_body: bytes,
    signature_header: str,
    webhook_secret: str,
) -> bool:
    """Verify Razorpay server webhook signature (`X-Razorpay-Signature`)."""
    if not webhook_secret or not signature_header:
        return False
    expected = hmac.new(webhook_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())
