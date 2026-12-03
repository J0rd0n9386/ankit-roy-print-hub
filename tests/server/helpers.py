"""Reusable helper functions for server integration tests."""

from __future__ import annotations

from fastapi.testclient import TestClient


def admin_login(client: TestClient, mobile: str = "9999999999", password: str = "AdminPassword!123") -> str:
    resp = client.post("/api/admin/login", json={"phone": mobile, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]


def create_onboarded_shop(
    client: TestClient,
    admin_token: str,
    *,
    shop_name: str,
    mobile: str,
    password: str = "ShopPass!1234",
    rate_bw: float = 5.0,
    rate_color: float = 10.0,
    upi_id: str = "shop@okaxis",
) -> dict[str, object]:
    create_resp = client.post(
        "/api/admin/shops",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "shopName": shop_name,
            "ownerName": f"Owner {shop_name}",
            "mobile": mobile,
            "city": "Patna",
            "planDays": 30,
            "rateBw": rate_bw,
            "rateColor": rate_color,
            "upiId": upi_id,
        },
    )
    assert create_resp.status_code == 200, create_resp.text
    created = create_resp.json()

    setup_resp = client.post(
        "/api/auth/setup-password",
        json={"token": created["inviteToken"], "password": password},
    )
    assert setup_resp.status_code == 200, setup_resp.text
    code = client.post("/api/admin/free-shop-code", headers={"Authorization": f"Bearer {admin_token}"}, json={"mobile":mobile}).json()["code"]
    assert client.post("/api/membership/redeem", json={"mobile":mobile,"password":password,"code":code}).status_code == 200
    shop_token = setup_resp.json()["token"]
    return {
        "shopId": created["shop"]["id"],
        "shopCode": created["shop"]["shopCode"],
        "agentToken": created["agentToken"],
        "inviteToken": created["inviteToken"],
        "shopSessionToken": shop_token,
    }
