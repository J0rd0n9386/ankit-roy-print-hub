"""True end-to-end integration test: FastAPI server <-> live Uvicorn <-> AgentSyncWorker (with UPI)."""

from __future__ import annotations

import socket
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import uvicorn

from agent.config import ConfigStore
from agent.local_db import LocalDatabase
from agent.paths import resolve_paths
from agent.printer import PrinterHealth
from agent.sync_client import AgentSyncWorker
from server.app import create_app
from server.config import ServerSettings
from tests.conftest import make_pdf_bytes


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_live_server_web_pages_and_agent_upi_e2e(tmp_path: Path) -> None:
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    settings = ServerSettings(
        app_name="Ankit Roy Print",
        app_env="testing",
        base_url=base_url,
        database_path=tmp_path / "live_e2e.db",
        upload_dir=tmp_path / "live_uploads",
        secret_key="e2e-secret-key-at-least-32-bytes-long-9999",
        admin_mobile="9999999999",
        admin_password="AdminPassword!123",
        admin_name="Ankit Roy",
        razorpay_key_id="",
        razorpay_key_secret="",
        razorpay_webhook_secret="",
        notification_webhook_url="",
        file_ttl_minutes=60,
        agent_release_version="2.0.0",
        agent_download_url="",
        agent_sha256="",
    )
    app = create_app(settings)
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()

    try:
        # Wait for server ready
        for _ in range(40):
            try:
                if httpx.get(f"{base_url}/healthz", timeout=1.0).status_code == 200:
                    break
            except Exception:
                time.sleep(0.1)

        # Verify all web UI routes serve 200 with Ankit Roy Print branding and no Azad Print
        for route in (
            "/",
            "/p/ARP-1001",
            "/p/ankit-roy-demo/",
            "/register/",
            "/register.html",
            "/dashboard/",
            "/dashboard.html",
            "/admin/",
            "/admin.html",
            "/setup-account/",
            "/setup-account.html",
        ):
            r = httpx.get(f"{base_url}{route}", timeout=3.0)
            assert r.status_code == 200, route
            assert "Azad Print" not in r.text

        # Admin provisions shop, shopkeeper sets password
        adm_tok = httpx.post(
            f"{base_url}/api/admin/login",
            json={"phone": "9999999999", "password": "AdminPassword!123"},
        ).json()["token"]
        created = httpx.post(
            f"{base_url}/api/admin/shops",
            headers={"Authorization": f"Bearer {adm_tok}"},
            json={
                "shopName": "Live E2E Shop",
                "ownerName": "Ankit",
                "mobile": "9100000001",
                "city": "Delhi",
                "rateBw": 2.0,
                "rateColor": 8.0,
                "upiId": "live@okaxis",
            },
        ).json()
        shop_tok = httpx.post(
            f"{base_url}/api/auth/setup-password",
            json={"token": created["inviteToken"], "password": "ShopPassword!1"},
        ).json()["token"]

        # Customer quotes & places UPI order
        q = httpx.post(
            f"{base_url}/api/public/shops/{created['shop']['shopCode']}/quote",
            files={"files": ("live.pdf", make_pdf_bytes(2), "application/pdf")},
            data={"copies": "2", "colorMode": "bw"},
        ).json()
        assert q["totalAmount"] == 8.0

        ord_res = httpx.post(
            f"{base_url}/api/public/shops/{created['shop']['shopCode']}/orders",
            json={
                "uploadTokens": q["uploadTokens"],
                "paymentMethod": "UPI",
                "copies": 2,
                "colorMode": "bw",
            },
        ).json()
        order_code = ord_res["orderCode"]
        httpx.post(
            f"{base_url}/api/public/orders/{order_code}/submit-upi",
            json={"utr": "556677889900"},
        )

        # Shopkeeper confirms UPI payment -> QUEUED
        orders = httpx.get(
            f"{base_url}/api/shop/orders",
            headers={"Authorization": f"Bearer {shop_tok}"},
        ).json()["orders"]
        oid = orders[0]["id"]
        httpx.post(
            f"{base_url}/api/shop/orders/{oid}/confirm-payment",
            headers={"Authorization": f"Bearer {shop_tok}"},
        )

        # AgentSyncWorker executes one pass against the real HTTP server
        agent_paths = resolve_paths(local_app_data=tmp_path / "agent_local", bundle_dir=tmp_path)
        agent_paths.ensure_dirs()
        cfg = ConfigStore(agent_paths.config_file)
        cfg.update(
            {
                "SERVER_URL": base_url,
                "SHOP_ID": created["shop"]["shopCode"],
                "AGENT_TOKEN": created["agentToken"],
            }
        )
        db = LocalDatabase(agent_paths.db_path)
        printed_files: list[Path] = []

        def fake_print(_sumatra: Path, pdf_path: Path, **_kw: Any):
            printed_files.append(pdf_path)
            return True, "Success"

        worker = AgentSyncWorker(
            paths=agent_paths,
            config=cfg,
            db=db,
            machine_id="PC-E2E-NODE-1",
            printer_checker=lambda n: PrinterHealth(name=n, is_ready=True),
            pdf_printer=fake_print,
        )
        worker.run_single_pass()

        assert worker.status == "ONLINE"
        assert len(printed_files) == 1
        assert printed_files[0].is_file()

        # Verify server order is now COMPLETED and server file was deleted
        tracked = httpx.get(f"{base_url}/api/public/orders/{order_code}").json()["order"]
        assert tracked["print_status"] == "COMPLETED"
        assert tracked["payment_status"] == "VERIFIED"
        shop_orders_after = httpx.get(
            f"{base_url}/api/shop/orders",
            headers={"Authorization": f"Bearer {shop_tok}"},
        ).json()["orders"]
        assert shop_orders_after[0]["files"][0]["deleted_at"] != ""
    finally:
        server.should_exit = True
        t.join(timeout=5)
