"""Tests for Excel/CSV reporting, DB backup script, health endpoints, and WebSocket push."""

from __future__ import annotations

import io
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from scripts.backup_db import backup_sqlite
from tests.conftest import make_pdf_bytes
from tests.server.helpers import admin_login, create_onboarded_shop


def test_reports_excel_csv_backup_and_websocket_push(client: TestClient, tmp_path: Path) -> None:
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200

    adm_tok = admin_login(client)
    shop = create_onboarded_shop(client, adm_tok, shop_name="Report Cafe", mobile="9888888888", rate_bw=4.0)
    shop_headers = {"Authorization": f"Bearer {shop['shopSessionToken']}"}
    agent_headers = {"x-agent-token": str(shop["agentToken"]), "x-machine-id": "PC-WS-1"}

    # Connect WebSocket first and verify NEW_JOB push fires only AFTER server payment verification
    with client.websocket_connect(
        f"/ws/agent?shopId={shop['shopCode']}",
        headers=agent_headers,
    ) as ws:
        quote = client.post(
            f"/api/public/shops/{shop['shopCode']}/quote",
            files=[("files", ("rep.pdf", make_pdf_bytes(3), "application/pdf"))],
            data={"copies": "1", "colorMode": "bw"},
        ).json()
        order_resp = client.post(
            f"/api/public/shops/{shop['shopCode']}/orders",
            json={
                "uploadTokens": quote["uploadTokens"],
                "paymentMethod": "COUNTER",
                "copies": 1,
                "colorMode": "bw",
            },
        ).json()
        assert (
            client.get(
                f"/api/agent/pending-jobs?shopId={shop['shopCode']}",
                headers=agent_headers,
            ).json()
            == []
        )
        oid = client.get("/api/shop/orders", headers=shop_headers).json()["orders"][0]["id"]
        client.post(f"/api/shop/orders/{oid}/confirm-payment", headers=shop_headers)
        event = ws.receive_json()
        assert event["type"] == "NEW_JOB"
        assert event["data"]["orderCode"] == order_resp["orderCode"]

    # Mark completed
    client.post(
        "/api/agent/update-status",
        headers=agent_headers,
        json={"orderId": str(oid), "status": "COMPLETED", "shopId": shop["shopCode"]},
    )

    today = datetime.now(UTC).strftime("%Y-%m-%d")
    rep = client.get(f"/api/shop/reports?fromDate={today}&toDate={today}", headers=shop_headers).json()
    assert rep["summary"]["orders"] == 1
    assert rep["summary"]["pages"] == 3
    assert rep["summary"]["earnings"] == 12.0

    # Excel export parses cleanly
    xlsx_resp = client.get(
        f"/api/shop/reports/export?fromDate={today}&toDate={today}&format=xlsx",
        headers=shop_headers,
    )
    assert xlsx_resp.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx_resp.content))
    ws_sheet = wb.active
    assert ws_sheet.cell(row=4, column=1).value == "Order Code"
    assert ws_sheet.cell(row=5, column=1).value == order_resp["orderCode"]

    # CSV export
    csv_resp = client.get(
        f"/api/shop/reports/export?fromDate={today}&toDate={today}&format=csv",
        headers=shop_headers,
    )
    assert csv_resp.status_code == 200
    assert order_resp["orderCode"] in csv_resp.text

    # PDF export
    pdf_resp = client.get(
        f"/api/shop/reports/export?fromDate={today}&toDate={today}&format=pdf",
        headers=shop_headers,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert b"%PDF-" in pdf_resp.content[:1024]

    # Online SQLite backup verification
    backup_file = backup_sqlite(client.app.state.db.db_path, tmp_path / "backups")
    assert backup_file.is_file()
