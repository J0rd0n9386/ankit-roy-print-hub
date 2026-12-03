"""Tests for invite-only onboarding, RBAC, and strict cross-shop tenant isolation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import make_pdf_bytes
from tests.server.helpers import admin_login, create_onboarded_shop


def test_dashboard_pairing_reports_printer(client: TestClient) -> None:
    shop = create_onboarded_shop(client, admin_login(client), shop_name="Printer Cafe", mobile="9111110022")
    headers = {"Authorization": f"Bearer {shop['shopSessionToken']}"}
    key = client.post("/api/shop/pair-agent", headers=headers).json()["agentToken"]
    heartbeat = client.post("/api/agent/heartbeat", json={
        "shopId": shop["shopCode"], "token": key, "machineId": "shop-pc",
        "printerName": "Counter printer", "printerStatus": "READY",
    })
    assert heartbeat.status_code == 200
    profile = client.get("/api/shop/me", headers=headers).json()["shop"]
    assert profile["printer_name"] == "Counter printer" and profile["agent_last_seen"]
    assert client.post("/api/shop/pair-agent", headers=headers).status_code == 409

    replacement = client.post("/api/shop/pair-agent?replace=true", headers=headers)
    assert replacement.status_code == 200
    assert replacement.headers["cache-control"] == "no-store"
    new_key = replacement.json()["agentToken"]
    assert new_key != key
    old_heartbeat = {"shopId": shop["shopCode"], "token": key, "machineId": "shop-pc"}
    assert client.post("/api/agent/heartbeat", json=old_heartbeat).status_code == 401
    profile = client.get("/api/shop/me", headers=headers).json()["shop"]
    assert profile["machine_id"] == ""
    assert profile["agent_last_seen"] == ""
    assert client.post("/api/agent/heartbeat", json={
        "shopId": shop["shopCode"], "token": new_key, "machineId": "replacement-pc",
    }).status_code == 200


def test_incomplete_registration_rejected_and_invite_single_use(client: TestClient) -> None:
    pub = client.post("/api/register-shop", json={"shopName": "Rogue Cafe"})
    assert pub.status_code == 422

    adm_tok = admin_login(client)
    shop = create_onboarded_shop(client, adm_tok, shop_name="Cafe A", mobile="9000000001")

    # Reusing the same invite link must fail
    reuse = client.post(
        "/api/auth/setup-password",
        json={"token": shop["inviteToken"], "password": "AnotherPassword!1"},
    )
    assert reuse.status_code == 400

    # Shopkeeper can log in with the newly set password; login response leaks no rzp secret
    login = client.post("/api/shop/login", json={"phone": "9000000001", "password": "ShopPass!1234"})
    assert login.status_code == 200
    body = login.json()
    assert "razorpay_key_secret" not in str(body)

    token = body["token"]
    wrong = client.post(
        "/api/shop/change-password",
        headers={"Authorization": f"Bearer {token}"},
        json={"currentPassword": "wrong-password", "newPassword": "NewShopPass!5678"},
    )
    assert wrong.status_code == 400
    changed = client.post(
        "/api/shop/change-password",
        headers={"Authorization": f"Bearer {token}"},
        json={"currentPassword": "ShopPass!1234", "newPassword": "NewShopPass!5678"},
    )
    assert changed.status_code == 200
    assert client.post(
        "/api/shop/login", json={"phone": "9000000001", "password": "ShopPass!1234"}
    ).status_code == 401
    assert client.post(
        "/api/shop/login", json={"phone": "9000000001", "password": "NewShopPass!5678"}
    ).status_code == 200


def test_cross_shop_tenant_isolation_and_staff_restrictions(client: TestClient) -> None:
    adm_tok = admin_login(client)
    shop_a = create_onboarded_shop(client, adm_tok, shop_name="Shop A", mobile="9111111111")
    shop_b = create_onboarded_shop(client, adm_tok, shop_name="Shop B", mobile="9222222222")

    # Customer places an order at Shop B
    quote_resp = client.post(
        f"/api/public/shops/{shop_b['shopCode']}/quote",
        files=[("files", ("doc.pdf", make_pdf_bytes(2), "application/pdf"))],
        data={"copies": "1", "colorMode": "bw"},
    )
    assert quote_resp.status_code == 200
    order_resp = client.post(
        f"/api/public/shops/{shop_b['shopCode']}/orders",
        json={
            "uploadTokens": quote_resp.json()["uploadTokens"],
            "paymentMethod": "COUNTER",
            "copies": 1,
            "colorMode": "bw",
        },
    )
    assert order_resp.status_code == 200
    order_code_b = order_resp.json()["orderCode"]

    # Shop A tries to inspect orders -> must NOT see Shop B's order
    a_orders = client.get(
        "/api/shop/orders",
        headers={"Authorization": f"Bearer {shop_a['shopSessionToken']}"},
    )
    assert a_orders.status_code == 200
    assert a_orders.json()["orders"] == []

    # Lookup Shop B's order numeric ID via Shop B
    b_orders = client.get(
        "/api/shop/orders",
        headers={"Authorization": f"Bearer {shop_b['shopSessionToken']}"},
    )
    b_order_id = b_orders.json()["orders"][0]["id"]
    assert b_orders.json()["orders"][0]["order_code"] == order_code_b
    b_file_id = b_orders.json()["orders"][0]["files"][0]["id"]

    # Shop A tries to confirm or update Shop B's order -> 404
    assert (
        client.post(
            f"/api/shop/orders/{b_order_id}/confirm-payment",
            headers={"Authorization": f"Bearer {shop_a['shopSessionToken']}"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/shop/orders/{b_order_id}/status",
            headers={"Authorization": f"Bearer {shop_a['shopSessionToken']}"},
            json={"status": "CANCELLED"},
        ).status_code
        == 404
    )

    # Shop A agent tries to fetch Shop B pending jobs or file -> blocked
    a_agent_headers = {"x-agent-token": str(shop_a["agentToken"]), "x-machine-id": "PC-AAA"}
    assert (
        client.get(
            f"/api/agent/pending-jobs?shopId={shop_b['shopCode']}",
            headers=a_agent_headers,
        ).status_code
        in {401, 403}
    )
    assert (
        client.get(
            f"/api/agent/files/{b_file_id}?shopId={shop_a['shopCode']}&exp=9999999999&sig=bad",
            headers=a_agent_headers,
        ).status_code
        == 403
    )

    # Shop A adds staff operator -> staff can read queue, CANNOT modify shop rates or add staff
    add_stf = client.post(
        "/api/shop/staff",
        headers={"Authorization": f"Bearer {shop_a['shopSessionToken']}"},
        json={"name": "Counter Boy", "mobile": "9333333333", "password": "StaffPassword!1"},
    )
    assert add_stf.status_code == 200
    stf_id = add_stf.json()["staff"]["id"]

    stf_login = client.post("/api/shop/login", json={"phone": "9333333333", "password": "StaffPassword!1"})
    assert stf_login.status_code == 200
    stf_token = stf_login.json()["token"]

    assert (
        client.get("/api/shop/orders", headers={"Authorization": f"Bearer {stf_token}"}).status_code == 200
    )
    assert (
        client.put(
            "/api/shop/settings",
            headers={"Authorization": f"Bearer {stf_token}"},
            json={"rateBw": 1.0, "rateColor": 5.0},
        ).status_code
        == 403
    )
    # Shop B cannot delete Shop A's staff
    assert (
        client.delete(
            f"/api/shop/staff/{stf_id}",
            headers={"Authorization": f"Bearer {shop_b['shopSessionToken']}"},
        ).status_code
        == 404
    )
