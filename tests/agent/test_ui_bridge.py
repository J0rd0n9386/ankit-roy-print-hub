"""Tests for hardened AppBridge (no secret exposure, path confinement, rate/UPI sync, GPLv3 notice)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from agent.config import ConfigStore
from agent.local_db import LocalDatabase
from agent.paths import resolve_paths
from agent.printer import PrinterHealth
from agent.sync_client import AgentSyncWorker
from agent.ui_host import AppBridge


class _BridgeResp:
    def __init__(self, status_code: int, data: dict[str, Any]) -> None:
        self.status_code = status_code
        self._data = data

    def json(self) -> dict[str, Any]:
        return self._data


class _BridgeSession:
    def __init__(self, legacy_login: bool) -> None:
        self.legacy_login = legacy_login
        self.saved_credentials: list[dict[str, Any]] = []

    def post(self, url: str, **kwargs: Any) -> _BridgeResp:
        if url.endswith("/api/shop/login"):
            if not self.legacy_login:
                return _BridgeResp(200, {
                    "success": True,
                    "token": "shop-session",
                    "shop": {"shop_id": "ARP-7777"},
                })
            return _BridgeResp(
                200,
                {
                    "success": True,
                    "shop": {
                        "shop_id": "ARP-7777",
                        "agent_token": "agt_LiveToken_CaseSensitive",
                        "shop_name": "Bridge Shop",
                        "phone": "9123456789",
                        "rate_bw": 2.5,
                        "rate_color": 8.0,
                        "upi_id": "bridge@okaxis",
                        "razorpay_key_secret": "should_never_be_saved",
                    },
                },
            )
        if url.endswith("/api/shop/pair-agent"):
            assert kwargs["headers"] == {"Authorization": "Bearer shop-session"}
            return _BridgeResp(200, {"agentToken": "agt_LiveToken_CaseSensitive"})
        if url.endswith("/api/agent/heartbeat"):
            assert kwargs["headers"]["x-agent-token"] == "agt_LiveToken_CaseSensitive"
            assert kwargs["headers"]["x-machine-id"] == "PC-BRIDGE-1"
            return _BridgeResp(200, {"shopName": "Bridge Shop", "upiId": "bridge@okaxis"})
        if url.endswith("/api/agent/update-credentials"):
            self.saved_credentials.append(kwargs.get("json", {}))
            return _BridgeResp(200, {"success": True})
        if url.endswith("/api/agent/update-status"):
            return _BridgeResp(200, {"success": True})
        return _BridgeResp(404, {"error": "not found"})

    def get(self, url: str, **kwargs: Any) -> _BridgeResp:
        return _BridgeResp(404, {})


@pytest.mark.parametrize("legacy_login", [True, False])
def test_app_bridge_security_and_operations(tmp_path: Path, legacy_login: bool) -> None:
    paths = resolve_paths(local_app_data=tmp_path, bundle_dir=Path(__file__).resolve().parents[2] / "agent")
    paths.ensure_dirs()
    cfg = ConfigStore(paths.config_file)
    db = LocalDatabase(paths.db_path)
    http = _BridgeSession(legacy_login)
    worker = AgentSyncWorker(
        paths=paths,
        config=cfg,
        db=db,
        machine_id="PC-BRIDGE-1",
        session=http,  # type: ignore[arg-type]
        printer_checker=lambda name: PrinterHealth(name=name, is_ready=True),
    )
    bridge = AppBridge(
        paths=paths,
        config=cfg,
        db=db,
        worker=worker,
        machine_id="PC-BRIDGE-1",
        session=http,  # type: ignore[arg-type]
    )

    assert not hasattr(bridge, "register_new_shop")

    login = bridge.login_mobile_password("9123456789", "Pass!1234")
    assert login["success"] is True
    assert cfg.get_agent_token() == "agt_LiveToken_CaseSensitive"

    init_data = bridge.get_init_data()
    assert "agentToken" not in init_data
    assert "rzpSecret" not in init_data
    assert init_data["hasToken"] is True
    assert init_data["upiId"] == "bridge@okaxis"

    # Decimal rates + UPI settings sync cleanly
    saved = bridge.save_settings_full(
        {
            "rateBw": "1.75",
            "rateColor": "9.50",
            "upiId": "updated@ybl",
            "upiName": "Bridge Shop",
            "selectedPrinter": "Microsoft Print to PDF",
        }
    )
    assert saved["success"] is True
    assert http.saved_credentials[-1]["rateBw"] == 1.75

    # Path traversal blocked on open_order_file / reprint_order
    outside = tmp_path / "escape.pdf"
    outside.write_bytes(b"%PDF-1.4")
    db_id = db.upsert_history(
        order_id="88",
        order_code="ARP-88",
        filename="escape.pdf",
        local_filepath=str(outside),
        copies=1,
        color_mode="bw",
        custom_pages="",
        total_pages=1,
        amount=5.0,
        status="COMPLETED",
    )
    blocked_open = bridge.open_order_file(db_id)
    assert blocked_open["success"] is False
    assert "unsafe" in blocked_open["message"].lower()

    about = bridge.get_about_info()
    assert about["appName"] == "Ankit Roy Print"
    assert "GPLv3" in about["sumatraLicense"]

    # Diagnostics redact raw tokens
    (paths.logs_dir / "agent.log").write_text("2026-12-01 connected token=agt_LiveToken_CaseSensitive\n", encoding="utf-8")
    diag = bridge.get_diagnostics()
    assert diag["success"] is True
    assert "agt_LiveToken_CaseSensitive" not in diag["diagnostics"]
    assert "[REDACTED]" in diag["diagnostics"]
