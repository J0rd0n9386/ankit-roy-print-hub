"""Tests for rate validation, rate audit log, authoritative pricing, and immutable order snapshots."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import make_pdf_bytes
from tests.server.helpers import admin_login, create_onboarded_shop


def test_rate_validation_audit_and_immutable_order_snapshot(client: TestClient) -> None:
    adm_tok = admin_login(client)
    shop = create_onboarded_shop(
        client,
        adm_tok,
        shop_name="Rate Cafe",
        mobile="9444444444",
        rate_bw=3.50,
        rate_color=12.50,
    )
    headers = {"Authorization": f"Bearer {shop['shopSessionToken']}"}

    # Invalid decimal / out-of-range rates rejected
    assert (
        client.put(
            "/api/shop/settings",
            headers=headers,
            json={"rateBw": 1.234, "rateColor": 10.0, "upiId": "rate@okaxis"},
        ).status_code
        == 400
    )
    assert (
        client.put(
            "/api/shop/settings",
            headers=headers,
            json={"rateBw": -1, "rateColor": 10.0, "upiId": "rate@okaxis"},
        ).status_code
        == 400
    )
    assert (
        client.put(
            "/api/shop/settings",
            headers=headers,
            json={"rateBw": 1000.01, "rateColor": 10.0, "upiId": "rate@okaxis"},
        ).status_code
        == 400
    )

    # Update duplex discount + valid decimal rates
    upd1 = client.put(
        "/api/shop/settings",
        headers=headers,
        json={
            "rateBw": 3.50,
            "rateColor": 12.50,
            "duplexDiscount": 0.50,
            "a3Multiplier": 2.0,
            "upiId": "ratecafe@okicici",
            "upiDisplayName": "Rate Cafe",
        },
    )
    assert upd1.status_code == 200

    # Customer uploads 6-page PDF, selects custom pages "1-3,5" (4 billed pages), duplex ("long" alias), 2 copies
    # Expected per-page: 3.50 - 0.50 = 3.00 -> 3.00 * 4 * 2 = 24.00
    quote_resp = client.post(
        f"/api/public/shops/{shop['shopCode']}/quote",
        files=[("files", ("notes.pdf", make_pdf_bytes(6), "application/pdf"))],
        data={"copies": "2", "colorMode": "bw", "duplexMode": "long", "customPages": "1-3,5"},
    )
    assert quote_resp.status_code == 200
    q_data = quote_resp.json()
    assert q_data["totalPages"] == 6
    assert q_data["billedPages"] == 4
    assert q_data["totalAmount"] == 24.0

    # Invalid page range (>6) rejected
    bad_reprice = client.post(
        f"/api/public/shops/{shop['shopCode']}/reprice",
        json={"uploadTokens": q_data["uploadTokens"], "copies": 1, "customPages": "1-9"},
    )
    assert bad_reprice.status_code == 400

    # Place order locking price snapshot
    order_resp = client.post(
        f"/api/public/shops/{shop['shopCode']}/orders",
        json={
            "uploadTokens": q_data["uploadTokens"],
            "paymentMethod": "COUNTER",
            "copies": 2,
            "colorMode": "bw",
            "duplexMode": "duplexlong",
            "customPages": "1-3,5",
        },
    )
    assert order_resp.status_code == 200
    assert order_resp.json()["totalAmount"] == 24.0

    # Shopkeeper increases B&W rate from 3.50 to 9.00 later
    upd2 = client.put(
        "/api/shop/settings",
        headers=headers,
        json={
            "rateBw": 9.00,
            "rateColor": 15.00,
            "duplexDiscount": 0.0,
            "a3Multiplier": 2.0,
            "upiId": "ratecafe@okicici",
        },
    )
    assert upd2.status_code == 200

    # Check audit log recorded both changes, and existing order snapshot stays 3.50 / 24.00!
    me = client.get("/api/shop/me", headers=headers).json()
    assert len(me["rateAuditLogs"]) == 2
    assert me["rateAuditLogs"][0]["old_rate_bw"] == 3.5
    assert me["rateAuditLogs"][0]["new_rate_bw"] == 9.0

    orders = client.get("/api/shop/orders", headers=headers).json()["orders"]
    assert orders[0]["rate_bw_snapshot"] == 3.5
    assert orders[0]["calculated_amount"] == 24.0

def test_owner_controls_public_print_options(client: TestClient) -> None:
    shop = create_onboarded_shop(client, admin_login(client), shop_name="Option Cafe", mobile="9444411223")
    public = f"/api/public/shops/{shop['shopCode']}"
    headers = {"Authorization": f"Bearer {shop['shopSessionToken']}"}
    saved = client.put("/api/shop/settings", headers=headers, json={
        "rateBw": 3, "rateColor": 11, "allowColor": False, "allowDuplex": False,
        "allowA3": False, "allowA5": False, "allowA6": False, "allowA7": False,
        "allowLetter": False, "allowLegal": False,
    })
    assert saved.status_code == 200
    offered = client.get(public).json()["shop"]
    assert offered["allowColor"] is False and offered["rateBw"] == 3
    quote = client.post(public + "/quote", files={"files": ("one.pdf", make_pdf_bytes(), "application/pdf")})
    assert quote.status_code == 200
    tokens = quote.json()["uploadTokens"]
    for option in (
        {"colorMode": "color"}, {"duplexMode": "long"}, {"paperSize": "A3"},
        {"paperSize": "A5"}, {"paperSize": "A6"}, {"paperSize": "A7"},
        {"paperSize": "Letter"}, {"paperSize": "Legal"},
    ):
        assert client.post(public + "/reprice", json={"uploadTokens": tokens, **option}).status_code == 400
