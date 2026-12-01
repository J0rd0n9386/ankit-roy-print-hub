"""Tests for admin shop lifecycle controls, machine-ID lock/reset, and agent credentials sync."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.server.helpers import admin_login, create_onboarded_shop


def test_admin_disable_renew_and_machine_lock_reset(client: TestClient) -> None:
    adm_tok = admin_login(client)
    shop = create_onboarded_shop(client, adm_tok, shop_name="Lifecycle Cafe", mobile="9777777777")
    adm_headers = {"Authorization": f"Bearer {adm_tok}"}

    # First heartbeat binds PC-111
    hb1 = client.post(
        "/api/agent/heartbeat",
        headers={"x-agent-token": str(shop["agentToken"]), "x-machine-id": "PC-111"},
        json={"shopId": shop["shopCode"], "machineId": "PC-111"},
    )
    assert hb1.status_code == 200
    assert hb1.json()["status"] == "ACTIVE"

    # Second computer PC-222 gets 403 DEVICE_LOCKED
    hb2 = client.post(
        "/api/agent/heartbeat",
        headers={"x-agent-token": str(shop["agentToken"]), "x-machine-id": "PC-222"},
        json={"shopId": shop["shopCode"], "machineId": "PC-222"},
    )
    assert hb2.status_code == 403

    # Admin unbinds machine -> PC-222 now succeeds
    rst = client.post(f"/api/admin/shops/{shop['shopId']}/reset-machine", headers=adm_headers)
    assert rst.status_code == 200
    hb3 = client.post(
        "/api/agent/heartbeat",
        headers={"x-agent-token": str(shop["agentToken"]), "x-machine-id": "PC-222"},
        json={"shopId": shop["shopCode"], "machineId": "PC-222"},
    )
    assert hb3.status_code == 200

    # Admin disables shop -> heartbeat shows OFF & customer upload returns 403
    dis = client.patch(
        f"/api/admin/shops/{shop['shopId']}/status",
        headers=adm_headers,
        json={"status": "OFF"},
    )
    assert dis.status_code == 200
    hb_off = client.post(
        "/api/agent/heartbeat",
        headers={"x-agent-token": str(shop["agentToken"]), "x-machine-id": "PC-222"},
        json={"shopId": shop["shopCode"], "machineId": "PC-222"},
    )
    assert hb_off.json()["status"] == "OFF"
    assert client.get(f"/api/public/shops/{shop['shopCode']}").status_code == 403

    # Admin re-enables and renews +30 days
    assert (
        client.patch(
            f"/api/admin/shops/{shop['shopId']}/status",
            headers=adm_headers,
            json={"status": "ACTIVE"},
        ).status_code
        == 200
    )
    ren = client.post(
        f"/api/admin/shops/{shop['shopId']}/renew",
        headers=adm_headers,
        json={"days": 30},
    )
    assert ren.status_code == 200

    # Agent updates rates + UPI via /api/agent/update-credentials -> logged in rate_audit_logs
    upd = client.post(
        "/api/agent/update-credentials",
        headers={"x-agent-token": str(shop["agentToken"]), "x-machine-id": "PC-222"},
        json={
            "shopId": shop["shopCode"],
            "rateBw": 2.75,
            "rateColor": 9.5,
            "upiId": "newupi@ybl",
        },
    )
    assert upd.status_code == 200
    audits = client.get("/api/admin/audit-logs", headers=adm_headers).json()["logs"]
    assert len(audits) == 1
    assert audits[0]["new_rate_bw"] == 2.75
    assert audits[0]["new_upi_id"] == "newupi@ybl"
