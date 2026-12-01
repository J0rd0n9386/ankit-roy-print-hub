"""Tests for customer upload validation, UPI QR/UTR flow, Razorpay HMAC verification, and auto-delete."""

from __future__ import annotations

import hashlib
import hmac
import json

from fastapi.testclient import TestClient

from tests.conftest import make_pdf_bytes, make_png_bytes
from tests.server.helpers import admin_login, create_onboarded_shop


def test_upi_order_flow_signed_download_and_auto_delete(client: TestClient) -> None:
    adm_tok = admin_login(client)
    shop = create_onboarded_shop(
        client,
        adm_tok,
        shop_name="UPI Cafe",
        mobile="9555555555",
        rate_bw=2.0,
        rate_color=10.0,
        upi_id="upicafe@okaxis",
    )

    # Disallowed file extension rejected
    bad_file = client.post(
        f"/api/public/shops/{shop['shopCode']}/quote",
        files=[("files", ("payload.exe", b"MZ...", "application/octet-stream"))],
    )
    assert bad_file.status_code == 400

    # Upload 2-page PDF + 1 PNG (auto-converted to PDF -> 3 pages total)
    quote = client.post(
        f"/api/public/shops/{shop['shopCode']}/quote",
        files=[
            ("files", ("a.pdf", make_pdf_bytes(2), "application/pdf")),
            ("files", ("photo.png", make_png_bytes(), "image/png")),
        ],
        data={"copies": "2", "colorMode": "color"},
    )
    assert quote.status_code == 200
    q = quote.json()
    assert q["totalPages"] == 3
    assert q["totalAmount"] == 60.0  # 3 pages * 2 copies * ₹10.0

    # Place UPI order -> receives UPI intent + QR data URI
    order_resp = client.post(
        f"/api/public/shops/{shop['shopCode']}/orders",
        json={
            "uploadTokens": q["uploadTokens"],
            "customerName": "Amit",
            "customerPhone": "9811111111",
            "paymentMethod": "UPI",
            "copies": 2,
            "colorMode": "color",
        },
    )
    assert order_resp.status_code == 200
    ord_data = order_resp.json()
    order_code = ord_data["orderCode"]
    assert ord_data["paymentMethod"] == "UPI"
    assert ord_data["upi"]["upiId"] == "upicafe@okaxis"
    assert "upi://pay?pa=upicafe%40okaxis" in ord_data["upi"]["upiUri"]
    assert "am=60.00" in ord_data["upi"]["upiUri"]
    assert ord_data["upi"]["qrDataUrl"].startswith("data:image/png;base64,")

    # Submit UPI UTR
    utr_resp = client.post(
        f"/api/public/orders/{order_code}/submit-upi",
        json={"utr": "412345678901"},
    )
    assert utr_resp.status_code == 200

    # Payment NOT yet verified on server -> agent must NOT receive or print unpaid order
    agent_headers = {"x-agent-token": str(shop["agentToken"]), "x-machine-id": "PC-UPI-1"}
    hb = client.post(
        "/api/agent/heartbeat",
        headers=agent_headers,
        json={
            "shopId": shop["shopCode"],
            "machineId": "PC-UPI-1",
            "printerName": "Canon G3010",
            "printerStatus": "READY",
            "printerMessage": "Printer online",
        },
    )
    assert hb.status_code == 200
    assert (
        client.get(f"/api/agent/pending-jobs?shopId={shop['shopCode']}", headers=agent_headers).json()
        == []
    )

    # Shopkeeper sees printer telemetry, /p/<slug> lookup, & QR poster in own dashboard
    shop_headers = {"Authorization": f"Bearer {shop['shopSessionToken']}"}
    me = client.get("/api/shop/me", headers=shop_headers).json()["shop"]
    assert me["printer_name"] == "Canon G3010"
    assert me["printer_status"] == "READY"
    qr_poster = client.get("/api/shop/qr-poster", headers=shop_headers).json()
    assert qr_poster["printUrl"].endswith(f"/p/{me['shop_slug']}")
    assert qr_poster["qrDataUrl"].startswith("data:image/png;base64,")
    assert client.get(f"/api/public/shops/{me['shop_slug']}").status_code == 200

    # Shopkeeper verifies UPI payment in dashboard -> order becomes QUEUED
    orders = client.get("/api/shop/orders", headers=shop_headers).json()["orders"]
    assert orders[0]["upi_utr"] == "412345678901"
    order_id = orders[0]["id"]

    conf = client.post(f"/api/shop/orders/{order_id}/confirm-payment", headers=shop_headers)
    assert conf.status_code == 200

    # Now agent fetches the verified job and downloads both PDFs via signed URLs
    jobs = client.get(f"/api/agent/pending-jobs?shopId={shop['shopCode']}", headers=agent_headers).json()
    assert len(jobs) == 1
    assert len(jobs[0]["files"]) == 2
    for f_item in jobs[0]["files"]:
        dl = client.get(f_item["download_url"], headers=agent_headers)
        assert dl.status_code == 200
        assert b"%PDF-" in dl.content[:1024]

    # Mark COMPLETED -> customer files deleted immediately on server
    done = client.post(
        "/api/agent/update-status",
        headers=agent_headers,
        json={"orderId": str(order_id), "status": "COMPLETED", "shopId": shop["shopCode"]},
    )
    assert done.status_code == 200

    # Re-downloading deleted file returns 404
    dl_after = client.get(jobs[0]["files"][0]["download_url"], headers=agent_headers)
    assert dl_after.status_code == 404


def test_razorpay_test_mode_signature_and_webhook_verification(client: TestClient, monkeypatch) -> None:
    adm_tok = admin_login(client)
    shop = create_onboarded_shop(client, adm_tok, shop_name="Rzp Cafe", mobile="9666666666")

    def fake_rzp_order(*, settings, amount_inr: float, receipt: str):
        return {
            "orderId": "order_test_999",
            "amountPaise": int(round(amount_inr * 100)),
            "currency": "INR",
            "keyId": settings.razorpay_key_id,
        }

    monkeypatch.setattr("server.routes.public.create_razorpay_order", fake_rzp_order)

    quote = client.post(
        f"/api/public/shops/{shop['shopCode']}/quote",
        files=[("files", ("r.pdf", make_pdf_bytes(1), "application/pdf"))],
        data={"copies": "1", "colorMode": "bw"},
    ).json()

    order_resp = client.post(
        f"/api/public/shops/{shop['shopCode']}/orders",
        json={
            "uploadTokens": quote["uploadTokens"],
            "paymentMethod": "RAZORPAY",
            "copies": 1,
            "colorMode": "bw",
        },
    ).json()
    order_code = order_resp["orderCode"]

    # Forged signature fails
    bad = client.post(
        f"/api/public/orders/{order_code}/verify-razorpay",
        json={"rzpOrderId": "order_test_999", "paymentId": "pay_test_1", "signature": "forged"},
    )
    assert bad.status_code == 400

    # Valid test-mode HMAC signature passes -> QUEUED
    valid_sig = hmac.new(
        b"rzp_test_secret_value",
        b"order_test_999|pay_test_1",
        hashlib.sha256,
    ).hexdigest()
    good = client.post(
        f"/api/public/orders/{order_code}/verify-razorpay",
        json={"rzpOrderId": "order_test_999", "paymentId": "pay_test_1", "signature": valid_sig},
    )
    assert good.status_code == 200
    assert good.json()["printStatus"] == "QUEUED"

    # Webhook signature verification check
    webhook_body = json.dumps(
        {
            "event": "payment.captured",
            "payload": {"payment": {"entity": {"order_id": "order_test_999", "id": "pay_test_1"}}},
        }
    ).encode("utf-8")
    wh_sig = hmac.new(b"rzp_test_webhook_secret", webhook_body, hashlib.sha256).hexdigest()
    assert (
        client.post(
            "/api/razorpay/webhook",
            content=webhook_body,
            headers={"X-Razorpay-Signature": "wrong"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/razorpay/webhook",
            content=webhook_body,
            headers={"X-Razorpay-Signature": wh_sig},
        ).status_code
        == 200
    )
