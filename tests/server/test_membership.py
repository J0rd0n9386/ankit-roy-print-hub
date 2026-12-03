"""Tests for self-service registration, ₹50/mo Razorpay & Platform UPI billing, Super Admin free codes, and Cyberzone exemption."""

from __future__ import annotations

import hashlib
import hmac
import json

from tests.conftest import make_pdf_bytes
from tests.server.helpers import admin_login


def test_public_membership(client, test_settings):
    account = {"mobile": "9123456778", "password": "sample-only-membership"}
    reg = client.post(
        "/api/register-shop",
        json={**account, "shopName": "Maurya Cafe", "ownerName": "Test Owner", "city": "Patna"},
    )
    assert reg.is_success
    shop_code = reg.json()["shopCode"]

    login = {"phone": account["mobile"], "password": account["password"]}
    # Blocked until ₹50 payment or Super Admin free code
    assert client.post("/api/shop/login", json=login).status_code == 402
    assert client.get(f"/api/public/shops/{shop_code}").status_code == 403
    assert client.post("/api/membership/pay", json=account).status_code == 503

    db = client.app.state.db
    with db.connect() as conn:
        shop = conn.execute("select id from shops where mobile=?", (account["mobile"],)).fetchone()[0]
        conn.execute(
            "insert into subscription_payments(shop_id,plan_id,rzp_order_id,amount,status,created_at) values(?,'membership50','order_trial',50,'CREATED','today')",
            (shop,),
        )

    def callback(amount):
        payload = json.dumps(
            {
                "event": "payment.captured",
                "payload": {
                    "payment": {
                        "entity": {
                            "order_id": "order_trial",
                            "id": "pay_trial",
                            "status": "captured",
                            "amount": amount,
                            "currency": "INR",
                        }
                    }
                },
            }
        ).encode()
        signature = hmac.new(test_settings.razorpay_webhook_secret.encode(), payload, hashlib.sha256).hexdigest()
        return client.post("/api/razorpay/webhook", content=payload, headers={"x-razorpay-signature": signature})

    assert callback(100).status_code == 400
    assert callback(5000).is_success
    expiry = client.post("/api/shop/login", json=login).json()["shop"]["expires_at"]
    assert callback(5000).is_success
    assert client.post("/api/shop/login", json=login).json()["shop"]["expires_at"] == expiry

    headers = {"Authorization": "Bearer " + admin_login(client)}
    code = client.post("/api/admin/free-shop-code", json={"mobile": account["mobile"]}, headers=headers).json()["code"]
    redeem = client.post("/api/membership/redeem", json={**account, "code": code})
    assert redeem.is_success
    assert redeem.json()["expiresAt"].startswith("9999")
    assert client.post("/api/membership/redeem", json={**account, "code": code}).status_code == 400


def test_platform_upi_50_approval_and_cyberzone_free_tier(client):
    adm_headers = {"Authorization": "Bearer " + admin_login(client)}

    # Admin configures Platform UPI VPA for ₹50 membership collection
    assert (
        client.put(
            "/api/admin/platform-settings",
            headers=adm_headers,
            json={"platformUpiId": "ankitroy@okaxis", "platformUpiName": "Ankit Roy Print Hub"},
        ).status_code
        == 200
    )
    cfg = client.get("/api/membership/config").json()
    assert cfg["upiEnabled"] is True
    assert cfg["monthlyFeeInr"] == 50.0

    # New shop registers -> cannot upload or log in yet
    creds = {"mobile": "9444444444", "password": "ShopUser!123"}
    reg = client.post(
        "/api/register-shop",
        json={**creds, "shopName": "Gaya Xerox", "ownerName": "Vikash"},
    ).json()
    shop_code = reg["shopCode"]
    assert client.get(f"/api/public/shops/{shop_code}").status_code == 403

    # Shopkeeper generates ₹50 UPI QR & submits 12-digit UTR
    upi_intent = client.post("/api/membership/upi-intent", json=creds)
    assert upi_intent.status_code == 200
    assert "am=50.00" in upi_intent.json()["upi"]["upiUri"]

    sub_utr = client.post("/api/membership/upi-submit", json={**creds, "utr": "512345678901"})
    assert sub_utr.status_code == 200
    assert client.post("/api/shop/login", json={"phone": creds["mobile"], "password": creds["password"]}).status_code == 402

    # Admin approves pending ₹50 UPI payment -> shop unlocks for 30 days
    payments = client.get("/api/admin/membership-payments", headers=adm_headers).json()["payments"]
    pending = next(p for p in payments if p["upi_utr"] == "512345678901")
    assert client.post(f"/api/admin/membership-payments/{pending['id']}/approve", headers=adm_headers).status_code == 200

    # Shopkeeper & customer print flow now enabled
    login_ok = client.post("/api/shop/login", json={"phone": creds["mobile"], "password": creds["password"]})
    assert login_ok.status_code == 200
    assert client.get(f"/api/public/shops/{shop_code}").status_code == 200
    quote = client.post(
        f"/api/public/shops/{shop_code}/quote",
        files=[("files", ("doc.pdf", make_pdf_bytes(1), "application/pdf"))],
        data={"copies": "1", "colorMode": "bw"},
    )
    assert quote.status_code == 200

    # Cyberzone stays free forever regardless of payment rows
    cz_resp = client.post(
        "/api/admin/shops",
        headers=adm_headers,
        json={"shopName": "Cyberzone", "ownerName": "Cyberzone Owner", "mobile": "8578819439", "freeForever": True},
    )
    assert cz_resp.status_code == 200
    assert cz_resp.json()["shop"]["shopSlug"] == "cyberzone"
    setup_tok = client.post(
        "/api/auth/setup-password",
        json={"token": cz_resp.json()["inviteToken"], "password": "CyberzonePass!1"},
    ).json()["token"]
    me_cz = client.get("/api/shop/me", headers={"Authorization": f"Bearer {setup_tok}"}).json()["shop"]
    assert me_cz["isFreeTier"] is True
    assert client.get("/api/public/shops/cyberzone").status_code == 200
