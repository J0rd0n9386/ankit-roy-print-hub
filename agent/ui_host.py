"""Bundled local WebView2 UI host and hardened Python-to-JS AppBridge."""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

import requests

from agent import APP_NAME, APP_VERSION, WINDOW_TITLE
from agent.config import ConfigStore, validate_rate
from agent.local_db import LocalDatabase
from agent.paths import AgentPaths
from agent.printer import (
    auto_select_printer,
    check_printer_health,
    discover_printers,
    print_pdf,
    select_printer_for_job,
)
from agent.qr_poster import generate_qr_poster_pdf
from agent.security import ensure_path_within
from agent.sync_client import AgentSyncWorker
from agent.updater import check_for_update

logger = logging.getLogger(__name__)


class AppBridge:
    """Secure JS-to-Python API exposed to the bundled local desktop UI."""

    def __init__(
        self,
        *,
        paths: AgentPaths,
        config: ConfigStore,
        db: LocalDatabase,
        worker: AgentSyncWorker,
        machine_id: str,
        session: requests.Session | None = None,
    ) -> None:
        self.paths = paths
        self.config = config
        self.db = db
        self.worker = worker
        self.machine_id = machine_id
        self.http = session or requests.Session()

    def get_init_data(self) -> dict[str, Any]:
        discovered = discover_printers()
        printers = ["Windows Default Printer"] + [str(p["name"]) for p in discovered]
        selected = str(self.config.get("SELECTED_PRINTER", "Windows Default Printer"))
        if selected == "Windows Default Printer":
            automatic = auto_select_printer(discovered)
            if automatic:
                selected = automatic
                self.config.update({"SELECTED_PRINTER": selected})
        health = check_printer_health(selected)
        public_cfg = self.config.to_public_dict()
        return {
            "appName": APP_NAME,
            "version": APP_VERSION,
            "config": public_cfg,
            "printers": printers,
            "printerDetails": discovered,
            "printerHealth": {
                "name": health.name,
                "isReady": health.is_ready,
                "reason": health.reason,
            },
            "status": self.worker.status,
            "statusMessage": self.worker.status_message,
            "currentActivity": self.worker.current_activity,
            "wsConnected": self.worker.ws_connected,
            "paused": self.worker.paused,
            "shopId": public_cfg["shopId"],
            "hasToken": public_cfg["hasToken"],
            "shopName": self.worker.shop_name or public_cfg["shopName"] or "Not Connected",
            "phone": self.worker.phone or public_cfg["phone"] or "-",
            "upiId": public_cfg["upiId"],
            "upiName": public_cfg["upiName"],
            "rateBw": public_cfg["rateBw"],
            "rateColor": public_cfg["rateColor"],
            "machineId": self.machine_id,
            "localStats": self.db.get_local_stats(),
            "recentOrders": self.db.get_recent_orders(""),
            "expiryDate": self.worker.expiry_date,
            "soundEnabled": public_cfg["soundEnabled"],
            "minimizeToTray": public_cfg["minimizeToTray"],
            "theme": public_cfg["theme"],
            "lang": public_cfg["lang"],
            "serverUrl": public_cfg["serverUrl"],
        }

    def manual_refresh(self) -> dict[str, Any]:
        self.worker.run_single_pass()
        return self.get_init_data()

    def set_theme(self, theme: str) -> dict[str, Any]:
        chosen = "light" if str(theme).strip().lower() == "light" else "dark"
        self.config.update({"THEME": chosen})
        return {"success": True, "theme": chosen}

    def set_language(self, lang: str) -> dict[str, Any]:
        chosen = "hi" if str(lang).strip().lower() == "hi" else "en"
        self.config.update({"LANG": chosen})
        return {"success": True, "lang": chosen}

    def toggle_pause(self) -> dict[str, Any]:
        new_state = not self.worker.paused
        self.worker.set_paused(new_state)
        return {"success": True, "paused": new_state, "currentActivity": self.worker.current_activity}

    def login_mobile_password(self, phone: str, password: str, server_url: str = "") -> dict[str, Any]:
        clean_phone = (phone or "").strip()
        clean_pw = (password or "").strip()
        if not clean_phone or not clean_pw:
            return {"success": False, "message": "Mobile number and password are required."}

        target_server = (server_url or str(self.config.get("SERVER_URL", ""))).strip().rstrip("/")
        if server_url and not target_server.startswith(("http://", "https://")):
            return {"success": False, "message": "Invalid server URL."}

        try:
            resp = self.http.post(
                f"{target_server}/api/shop/login",
                json={"phone": clean_phone, "password": clean_pw},
                timeout=12,
            )
            data = resp.json()
            if resp.status_code != 200 or not data.get("success"):
                return {
                    "success": False,
                    "message": str(data.get("error") or data.get("detail") or "Invalid mobile or password."),
                }

            shop = data.get("shop") or {}
            shop_id = str(shop.get("shop_id") or shop.get("shopId") or "").strip().upper()
            token = str(shop.get("agent_token") or shop.get("agentToken") or data.get("agentToken") or "").strip()
            if shop_id and not token and data.get("token"):
                pair_response = self.http.post(
                    f"{target_server}/api/shop/pair-agent",
                    headers={"Authorization": f"Bearer {data['token']}"},
                    timeout=12,
                )
                pairing = pair_response.json()
                if pair_response.status_code != 200:
                    return {
                        "success": False,
                        "message": str(pairing.get("detail") or "Could not generate an agent token."),
                    }
                token = str(pairing.get("agentToken") or "").strip()
                if token:
                    return self.login_token_shopid(shop_id, token, target_server)

            if not shop_id or not token:
                return {"success": False, "message": "Login succeeded without agent token."}

            updates: dict[str, Any] = {
                "SERVER_URL": target_server,
                "SHOP_ID": shop_id,
                "AGENT_TOKEN": token,
                "SHOP_NAME": str(shop.get("shop_name") or shop.get("shopName") or ""),
                "PHONE": str(shop.get("phone") or clean_phone),
                "CITY": str(shop.get("city") or ""),
                "UPI_ID": str(shop.get("upi_id") or shop.get("upiId") or ""),
                "UPI_NAME": str(shop.get("upi_display_name") or shop.get("upiName") or ""),
                "RATE_BW": validate_rate(shop.get("rate_bw", shop.get("rateBw")), 5.0),
                "RATE_COLOR": validate_rate(shop.get("rate_color", shop.get("rateColor")), 10.0),
            }
            self.config.update(updates)
            self.worker.shop_name = updates["SHOP_NAME"]
            self.worker.phone = updates["PHONE"]
            self.worker.rate_bw = updates["RATE_BW"]
            self.worker.rate_color = updates["RATE_COLOR"]
            self.worker.sync_once()
            return {"success": True, "shopId": shop_id, "message": "Login successful!"}
        except Exception as exc:
            return {"success": False, "message": f"Server connection error: {exc}"}

    def login_token_shopid(self, shop_id: str, token: str, server_url: str = "") -> dict[str, Any]:
        sid = (shop_id or "").strip().upper()
        tok = (token or "").strip()
        if not sid or not tok:
            return {"success": False, "message": "Shop ID and Agent Token are required."}

        target_server = (server_url or str(self.config.get("SERVER_URL", ""))).strip().rstrip("/")
        if server_url and not target_server.startswith(("http://", "https://")):
            return {"success": False, "message": "Invalid server URL."}

        try:
            resp = self.http.post(
                f"{target_server}/api/agent/heartbeat",
                headers={
                    "x-agent-token": tok,
                    "x-machine-id": self.machine_id,
                    "Content-Type": "application/json",
                },
                json={"shopId": sid, "token": tok, "machineId": self.machine_id},
                timeout=10,
            )
            data = resp.json()
            if resp.status_code != 200:
                return {
                    "success": False,
                    "message": str(data.get("error") or data.get("detail") or "Invalid Shop ID or Token."),
                }
            updates: dict[str, Any] = {
                "SERVER_URL": target_server,
                "SHOP_ID": sid,
                "AGENT_TOKEN": tok,
                "SHOP_NAME": str(data.get("shopName") or ""),
                "PHONE": str(data.get("phone") or ""),
                "UPI_ID": str(data.get("upiId") or ""),
                "UPI_NAME": str(data.get("upiName") or ""),
                "RATE_BW": validate_rate(data.get("rateBw"), 5.0),
                "RATE_COLOR": validate_rate(data.get("rateColor"), 10.0),
            }
            self.config.update(updates)
            self.worker.shop_name = updates["SHOP_NAME"]
            self.worker.phone = updates["PHONE"]
            self.worker.rate_bw = updates["RATE_BW"]
            self.worker.rate_color = updates["RATE_COLOR"]
            self.worker.sync_once()
            return {"success": True, "shopId": sid, "message": "Connected successfully!"}
        except Exception as exc:
            return {"success": False, "message": f"Server error: {exc}"}

    def save_settings_full(self, settings: dict[str, Any]) -> dict[str, Any]:
        try:
            rate_bw = validate_rate(settings.get("rateBw"), float(self.config.get("RATE_BW", 5.0)))
            rate_color = validate_rate(settings.get("rateColor"), float(self.config.get("RATE_COLOR", 10.0)))
            duplex_discount = validate_rate(
                settings.get("duplexDiscount"), float(self.config.get("DUPLEX_DISCOUNT", 0.0))
            )
        except ValueError as exc:
            return {"success": False, "message": str(exc)}

        server_url = str(settings.get("serverUrl") or self.config.get("SERVER_URL", "")).strip().rstrip("/")
        if server_url and not server_url.startswith(("http://", "https://")):
            return {"success": False, "message": "Server URL must begin with http:// or https://"}

        updates: dict[str, Any] = {
            "SERVER_URL": server_url or str(self.config.get("SERVER_URL", "")),
            "SELECTED_PRINTER": str(settings.get("selectedPrinter") or "Windows Default Printer").strip(),
            "PRINTER_BW": str(settings.get("printerBw") or "").strip(),
            "PRINTER_COLOR": str(settings.get("printerColor") or "").strip(),
            "PRINTER_A3": str(settings.get("printerA3") or "").strip(),
            "SOUND_ENABLED": bool(settings.get("soundEnabled", True)),
            "MINIMIZE_TO_TRAY": bool(settings.get("minimizeToTray", True)),
            "UPI_ID": str(settings.get("upiId") or "").strip(),
            "UPI_NAME": str(settings.get("upiName") or "").strip(),
            "RATE_BW": rate_bw,
            "RATE_COLOR": rate_color,
            "DUPLEX_DISCOUNT": duplex_discount,
        }
        if settings.get("shopId"):
            updates["SHOP_ID"] = str(settings["shopId"]).strip().upper()
        if settings.get("agentToken"):
            updates["AGENT_TOKEN"] = str(settings["agentToken"]).strip()

        self.config.update(updates)
        self.worker.rate_bw = rate_bw
        self.worker.rate_color = rate_color

        shop_id = str(self.config.get("SHOP_ID", "")).strip().upper()
        token = self.config.get_agent_token()
        if shop_id and token:
            try:
                resp = self.http.post(
                    f"{updates['SERVER_URL']}/api/agent/update-credentials",
                    headers={
                        "x-agent-token": token,
                        "x-machine-id": self.machine_id,
                        "Content-Type": "application/json",
                    },
                    json={
                        "shopId": shop_id,
                        "token": token,
                        "rateBw": rate_bw,
                        "rateColor": rate_color,
                        "duplexDiscount": duplex_discount,
                        "upiId": updates["UPI_ID"],
                        "upiName": updates["UPI_NAME"],
                    },
                    timeout=15,
                )
                data = resp.json()
                if resp.status_code != 200 or not data.get("success"):
                    return {
                        "success": False,
                        "message": f"Saved locally, server error: {data.get('error') or data.get('detail')}",
                    }
            except Exception as exc:
                return {"success": False, "message": f"Saved locally, server unreachable: {exc}"}

        self.worker.sync_once()
        return {"success": True, "message": "Settings, printers, UPI & rates saved!"}

    def generate_and_download_qr_pdf(self) -> dict[str, Any]:
        return generate_qr_poster_pdf(
            paths=self.paths,
            server_url=str(self.config.get("SERVER_URL", "")),
            shop_id=str(self.config.get("SHOP_ID", "")),
            shop_name=self.worker.shop_name or str(self.config.get("SHOP_NAME", "")),
            upi_id=str(self.config.get("UPI_ID", "")),
            shop_slug=str(self.config.get("SHOP_SLUG", "")),
        )

    def direct_print_qr_poster(self) -> dict[str, Any]:
        res = generate_qr_poster_pdf(
            paths=self.paths,
            server_url=str(self.config.get("SERVER_URL", "")),
            shop_id=str(self.config.get("SHOP_ID", "")),
            shop_name=self.worker.shop_name or str(self.config.get("SHOP_NAME", "")),
            upi_id=str(self.config.get("UPI_ID", "")),
            shop_slug=str(self.config.get("SHOP_SLUG", "")),
            open_output=False,
        )
        if not res.get("success"):
            return res
        pdf_path = Path(str(res.get("pdfPath", "")))
        if pdf_path.suffix.lower() != ".pdf":
            return {"success": False, "message": "Microsoft Edge PDF engine not found for direct poster print."}
        target = str(self.config.get("SELECTED_PRINTER", "Windows Default Printer"))
        ok, msg = print_pdf(
            self.paths.sumatra_path,
            pdf_path,
            copies=1,
            color_mode="color",
            target_printer=target,
        )
        return {
            "success": ok,
            "message": "QR poster sent to printer!" if ok else f"Print error: {msg}",
        }

    def get_custom_date_stats(self, from_date: str, to_date: str) -> dict[str, Any]:
        return self.db.get_range_stats(from_date, to_date)

    def search_orders(self, query: str) -> list[dict[str, Any]]:
        return self.db.get_recent_orders(query)

    def _safe_order_paths(self, row: dict[str, Any]) -> list[Path]:
        raw_paths: list[str] = []
        files_json = str(row.get("files_json") or "").strip()
        if files_json:
            try:
                parsed = json.loads(files_json)
                if isinstance(parsed, list):
                    raw_paths = [str(p) for p in parsed if str(p).strip()]
            except Exception:
                pass
        if not raw_paths and row.get("local_filepath"):
            raw_paths = [str(row["local_filepath"])]

        safe: list[Path] = []
        for item in raw_paths:
            candidate = Path(item)
            safe.append(ensure_path_within(self.paths.daily_prints_dir, candidate))
        return safe

    def reprint_order(self, db_id: int) -> dict[str, Any]:
        row = self.db.get_order_by_db_id(int(db_id))
        if not row:
            return {"success": False, "message": "Order record not found."}
        try:
            paths = self._safe_order_paths(row)
        except ValueError:
            return {"success": False, "message": "Blocked unsafe local file path."}

        if not paths or any(not p.is_file() for p in paths):
            return {"success": False, "message": "Local file(s) missing or cleaned up after 24h."}

        target_printer = select_printer_for_job(
            default_printer=str(self.config.get("SELECTED_PRINTER", "")),
            printer_bw=str(self.config.get("PRINTER_BW", "")),
            printer_color=str(self.config.get("PRINTER_COLOR", "")),
            printer_a3=str(self.config.get("PRINTER_A3", "")),
            color_mode=str(row.get("color_mode") or "bw"),
            paper_size=str(row.get("paper_size") or "A4"),
        )
        health = check_printer_health(target_printer)
        if not health.is_ready:
            return {"success": False, "message": f"Printer not ready: {health.reason}"}

        for p in paths:
            ok, msg = print_pdf(
                self.paths.sumatra_path,
                p,
                copies=int(row.get("copies") or 1),
                color_mode=str(row.get("color_mode") or "bw"),
                custom_pages=row.get("custom_pages"),
                target_printer=target_printer,
                duplex_mode=str(row.get("duplex_mode") or "simplex"),
                paper_size=str(row.get("paper_size") or "A4"),
                orientation=str(row.get("orientation") or "portrait"),
            )
            if not ok:
                return {"success": False, "message": f"Print error: {msg}"}
        return {"success": True, "message": f"Reprinted {len(paths)} file(s)."}

    def open_order_file(self, db_id: int) -> dict[str, Any]:
        row = self.db.get_order_by_db_id(int(db_id))
        if not row:
            return {"success": False, "message": "Order record not found."}
        try:
            paths = self._safe_order_paths(row)
        except ValueError:
            return {"success": False, "message": "Blocked unsafe local file path."}

        if not paths or not paths[0].is_file():
            return {"success": False, "message": "File was deleted after 24-hour retention."}
        if sys.platform == "win32":
            os.startfile(str(paths[0]))
        return {"success": True, "message": "Opening document..."}

    def update_order_status(self, db_id: int, new_status: str) -> dict[str, Any]:
        allowed = {"QUEUED", "COMPLETED", "FAILED", "CANCELLED", "ON_HOLD"}
        norm = str(new_status or "").strip().upper()
        if norm not in allowed:
            return {"success": False, "message": f"Unsupported status: {new_status}"}

        order_id = self.db.update_status_by_db_id(int(db_id), norm)
        if not order_id:
            return {"success": False, "message": "Order record not found."}

        shop_id = str(self.config.get("SHOP_ID", "")).strip().upper()
        token = self.config.get_agent_token()
        server_url = str(self.config.get("SERVER_URL", "")).rstrip("/")
        if shop_id and token:
            try:
                self.http.post(
                    f"{server_url}/api/agent/update-status",
                    headers={
                        "x-agent-token": token,
                        "x-machine-id": self.machine_id,
                        "Content-Type": "application/json",
                    },
                    json={"orderId": order_id, "status": norm, "shopId": shop_id, "token": token},
                    timeout=8,
                )
            except Exception:
                self.db.queue_status_sync(order_id, norm)
        if norm == "QUEUED":
            self.worker.wake()
        return {"success": True, "message": f"Order marked as {norm}"}

    def resume_held_order(self, db_id: int) -> dict[str, Any]:
        row = self.db.get_order_by_db_id(int(db_id))
        if not row:
            return {"success": False, "message": "Order not found."}
        target_printer = select_printer_for_job(
            default_printer=str(self.config.get("SELECTED_PRINTER", "")),
            printer_bw=str(self.config.get("PRINTER_BW", "")),
            printer_color=str(self.config.get("PRINTER_COLOR", "")),
            printer_a3=str(self.config.get("PRINTER_A3", "")),
            color_mode=str(row.get("color_mode") or "bw"),
            paper_size=str(row.get("paper_size") or "A4"),
        )
        health = check_printer_health(target_printer)
        if not health.is_ready:
            return {"success": False, "message": f"Printer still not ready: {health.reason}"}
        res = self.reprint_order(int(db_id))
        if res.get("success"):
            self.update_order_status(int(db_id), "COMPLETED")
        return res

    def fetch_plans(self) -> list[dict[str, Any]]:
        server_url = str(self.config.get("SERVER_URL", "")).rstrip("/")
        try:
            resp = self.http.get(f"{server_url}/api/agent/plans", timeout=6)
            if resp.status_code == 200:
                plans = resp.json().get("plans")
                if isinstance(plans, list):
                    return plans
        except Exception:
            pass
        return [
            {"id": "1m", "name": "1 Month / 1 महीना", "price": 199, "days": 30},
            {"id": "3m", "name": "3 Months / 3 महीने", "price": 499, "days": 90, "popular": True},
            {"id": "6m", "name": "6 Months / 6 महीने", "price": 899, "days": 180},
            {"id": "1y", "name": "1 Year / 1 साल", "price": 1499, "days": 365},
        ]

    def create_renew_order(self, plan_id: str) -> dict[str, Any]:
        shop_id = str(self.config.get("SHOP_ID", "")).strip().upper()
        token = self.config.get_agent_token()
        server_url = str(self.config.get("SERVER_URL", "")).rstrip("/")
        try:
            resp = self.http.post(
                f"{server_url}/api/agent/create-renew-order",
                headers={"x-agent-token": token, "x-machine-id": self.machine_id},
                json={"shopId": shop_id, "token": token, "planId": plan_id},
                timeout=12,
            )
            return resp.json()
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def verify_renew_payment(
        self, plan_id: str, rzp_order_id: str, payment_id: str, signature: str
    ) -> dict[str, Any]:
        shop_id = str(self.config.get("SHOP_ID", "")).strip().upper()
        token = self.config.get_agent_token()
        server_url = str(self.config.get("SERVER_URL", "")).rstrip("/")
        try:
            resp = self.http.post(
                f"{server_url}/api/agent/verify-renew-order",
                headers={"x-agent-token": token, "x-machine-id": self.machine_id},
                json={
                    "shopId": shop_id,
                    "token": token,
                    "planId": plan_id,
                    "rzpOrderId": rzp_order_id,
                    "paymentId": payment_id,
                    "signature": signature,
                },
                timeout=12,
            )
            return resp.json()
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def check_for_updates(self) -> dict[str, Any]:
        res = check_for_update(str(self.config.get("SERVER_URL", "")), APP_VERSION)
        return {
            "updateAvailable": res.update_available,
            "currentVersion": res.current_version,
            "latestVersion": res.latest_version,
            "downloadUrl": res.download_url,
            "sha256": res.sha256,
            "notes": res.release_notes,
            "error": res.error,
        }

    def get_about_info(self) -> dict[str, str]:
        notice = "SumatraPDF 3.6.1 - Copyright 2006-2025 all authors (GPLv3)"
        if self.paths.license_path.is_file():
            notice = self.paths.license_path.read_text(encoding="utf-8")
        return {
            "appName": APP_NAME,
            "version": APP_VERSION,
            "sumatraLicense": notice,
        }

    def get_diagnostics(self) -> dict[str, Any]:
        """Return sanitized diagnostic snapshot and recent log tail (never includes raw tokens)."""
        import re

        log_tail = "(no log file yet)"
        log_file = self.paths.logs_dir / "agent.log"
        if log_file.is_file():
            lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()[-60:]
            sanitized = [
                re.sub(r"(agt_[A-Za-z0-9_\-]+|Bearer\s+[A-Za-z0-9._\-]+)", "[REDACTED]", ln)
                for ln in lines
            ]
            log_tail = "\n".join(sanitized)

        selected = str(self.config.get("SELECTED_PRINTER", "Windows Default Printer"))
        health = check_printer_health(selected)
        payload = {
            "app": APP_NAME,
            "version": APP_VERSION,
            "shopId": self.config.get("SHOP_ID", ""),
            "serverUrl": self.config.get("SERVER_URL", ""),
            "machineId": self.machine_id,
            "workerStatus": self.worker.status,
            "statusMessage": self.worker.status_message,
            "wsConnected": self.worker.ws_connected,
            "paused": self.worker.paused,
            "selectedPrinter": selected,
            "printerReady": health.is_ready,
            "printerReason": health.reason,
            "sumatraExists": self.paths.sumatra_path.is_file(),
            "dataDir": str(self.paths.data_dir),
            "logTail": log_tail,
        }
        return {"success": True, "diagnostics": json.dumps(payload, indent=2)}


def launch_agent_window(
    *,
    paths: AgentPaths,
    config: ConfigStore,
    db: LocalDatabase,
    worker: AgentSyncWorker,
    bridge: AppBridge,
) -> None:
    """Start the local WebView2 window + optional Windows system tray."""
    import webview

    from agent.tray import AgentTrayController

    index_file = paths.ui_dir / "index.html"
    if not index_file.is_file():
        raise FileNotFoundError(f"Bundled agent UI missing at {index_file}")

    window = webview.create_window(
        WINDOW_TITLE,
        url=index_file.as_uri(),
        js_api=bridge,
        width=1020,
        height=780,
        resizable=True,
        min_size=(860, 680),
    )

    quitting = {"flag": False}

    def show_window() -> None:
        try:
            window.show()
            window.restore()
        except Exception:
            pass

    def toggle_pause() -> bool:
        worker.set_paused(not worker.paused)
        return worker.paused

    def quit_app() -> None:
        quitting["flag"] = True
        worker.stop()
        try:
            window.destroy()
        except Exception:
            pass

    tray = AgentTrayController(
        logo_path=paths.logo_path,
        on_show=show_window,
        on_sync=worker.sync_once,
        on_toggle_pause=toggle_pause,
        on_quit=quit_app,
    )

    def on_closing() -> bool:
        if not quitting["flag"] and bool(config.get("MINIMIZE_TO_TRAY", True)):
            window.hide()
            return False
        worker.stop()
        tray.stop()
        return True

    window.events.closing += on_closing
    tray.start()
    webview.start(private_mode=True)
