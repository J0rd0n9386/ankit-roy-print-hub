"""Background sync worker: WebSocket push + adaptive polling fallback, file validation, and idempotency."""

from __future__ import annotations

import json
import logging
import os
import random
import shutil
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests
import websockets.sync.client as ws_sync

from agent import APP_VERSION
from agent.config import ConfigStore, validate_rate
from agent.local_db import LocalDatabase, cleanup_old_files
from agent.paths import AgentPaths
from agent.printer import (
    PrinterHealth,
    check_printer_health,
    print_pdf,
    select_printer_for_job,
)

logger = logging.getLogger(__name__)

MAX_PDF_BYTES = 50 * 1024 * 1024  # 50 MB safety cap


def play_sound_alert(sound_enabled: bool) -> None:
    """Play a subtle Windows alert chime when new print orders arrive."""
    if not sound_enabled or sys.platform != "win32":
        return
    try:
        import winsound

        winsound.MessageBeep(winsound.MB_ICONASTERISK)
    except Exception:
        pass


def parse_file_entries(job: dict[str, Any]) -> list[dict[str, str]]:
    """Normalize single-file, JSON-array, or comma-separated job filenames/URLs."""
    files_obj = job.get("files")
    if isinstance(files_obj, list) and files_obj:
        parsed: list[dict[str, str]] = []
        for idx, item in enumerate(files_obj, start=1):
            if isinstance(item, dict):
                name = str(item.get("filename") or item.get("original_filename") or f"doc_{idx}.pdf")
                url = str(item.get("download_url") or item.get("url") or "")
                parsed.append({"filename": name, "download_url": url})
            elif str(item).strip():
                parsed.append({"filename": str(item).strip(), "download_url": ""})
        if parsed:
            return parsed

    raw = str(job.get("filename") or "").strip()
    if raw.startswith("[") and raw.endswith("]"):
        try:
            arr = json.loads(raw)
            if isinstance(arr, list):
                return [{"filename": str(x).strip(), "download_url": ""} for x in arr if str(x).strip()]
        except Exception:
            pass
    if "," in raw and not raw.startswith("{"):
        return [{"filename": x.strip(), "download_url": ""} for x in raw.split(",") if x.strip()]
    return [{"filename": raw, "download_url": ""}] if raw else []


def sanitize_pdf_filename(name: str, fallback_index: int) -> str:
    """Strip paths/traversal sequences and guarantee a safe `.pdf` leaf name."""
    leaf = Path(name.replace("\\", "/")).name
    cleaned = "".join(c for c in leaf if c.isalnum() or c in {".", "_", "-"}).strip(".")
    if not cleaned or ".." in cleaned:
        cleaned = f"doc_{fallback_index}.pdf"
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned}.pdf"
    return cleaned


def is_valid_pdf_bytes(file_path: Path) -> bool:
    """Check file non-emptiness and `%PDF-` header within the first 1024 bytes."""
    if not file_path.is_file() or file_path.stat().st_size < 8:
        return False
    with file_path.open("rb") as handle:
        head = handle.read(1024)
    return b"%PDF-" in head


class AgentSyncWorker:
    """Coordinates heartbeat, WebSocket push, adaptive polling, and idempotent printing."""

    def __init__(
        self,
        *,
        paths: AgentPaths,
        config: ConfigStore,
        db: LocalDatabase,
        machine_id: str,
        session: requests.Session | None = None,
        printer_checker: Callable[[str], PrinterHealth] = check_printer_health,
        pdf_printer: Callable[..., tuple[bool, str]] = print_pdf,
        base_poll_interval: float = 8.0,
        max_backoff_interval: float = 60.0,
        retry_base_delay: float = 0.5,
    ) -> None:
        self.paths = paths
        self.config = config
        self.db = db
        self.machine_id = machine_id
        self.http = session or requests.Session()
        self._check_printer = printer_checker
        self._print_pdf = pdf_printer
        self.base_poll_interval = base_poll_interval
        self.max_backoff_interval = max_backoff_interval
        self.retry_base_delay = retry_base_delay

        self.is_running = False
        self.paused = False
        self.ws_connected = False
        self.status = "OFFLINE"
        self.status_message = "Connecting..."
        self.current_activity = "Queue is empty. Waiting for jobs..."
        self.expiry_date = ""
        self.shop_name = str(config.get("SHOP_NAME", ""))
        self.phone = str(config.get("PHONE", ""))
        self.rate_bw = float(config.get("RATE_BW", 5.0))
        self.rate_color = float(config.get("RATE_COLOR", 10.0))

        self._sync_lock = threading.Lock()
        self._wake_event = threading.Event()
        self._consecutive_failures = 0
        self._cleanup_ticks = 0

    def start(self) -> None:
        if self.is_running:
            return
        self.is_running = True
        threading.Thread(target=self._poll_loop, daemon=True, name="AgentPollLoop").start()
        threading.Thread(target=self._ws_loop, daemon=True, name="AgentWsLoop").start()

    def stop(self) -> None:
        self.is_running = False
        self._wake_event.set()

    def sync_once(self) -> None:
        threading.Thread(target=self.run_single_pass, daemon=True, name="AgentManualSync").start()

    def wake(self) -> None:
        self._wake_event.set()

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        if paused:
            self.current_activity = "Printing paused by operator"
        else:
            self.current_activity = "Queue resumed. Checking for jobs..."
            self.wake()

    def _auth_headers(self, token: str) -> dict[str, str]:
        return {
            "x-agent-token": token,
            "x-machine-id": self.machine_id,
            "x-agent-version": APP_VERSION,
            "Content-Type": "application/json",
        }

    def _compute_sleep_interval(self) -> float:
        if self._consecutive_failures <= 0:
            return 25.0 if self.ws_connected else self.base_poll_interval
        delay = min(self.max_backoff_interval, self.base_poll_interval * (2 ** (self._consecutive_failures - 1)))
        return delay + random.uniform(0.0, 1.5)

    def _poll_loop(self) -> None:
        while self.is_running:
            self._cleanup_ticks += 1
            if self._cleanup_ticks % 180 == 0:
                cleanup_old_files([self.paths.daily_prints_dir, self.paths.temp_dir])
            self.run_single_pass()
            self._wake_event.wait(timeout=self._compute_sleep_interval())
            self._wake_event.clear()

    def _ws_loop(self) -> None:
        while self.is_running:
            shop_id = str(self.config.get("SHOP_ID", "")).strip().upper()
            token = self.config.get_agent_token()
            server_url = str(self.config.get("SERVER_URL", "")).rstrip("/")
            if not shop_id or not token or not server_url.startswith(("http://", "https://")):
                self.ws_connected = False
                self._wake_event.wait(timeout=5.0)
                continue

            if server_url.lower().startswith("https://"):
                ws_url = "wss://" + server_url[8:]
            elif server_url.lower().startswith("http://"):
                ws_url = "ws://" + server_url[7:]
            else:
                ws_url = server_url
            ws_endpoint = f"{ws_url}/ws/agent?shopId={quote(shop_id)}"
            try:
                with ws_sync.connect(
                    ws_endpoint,
                    additional_headers={
                        "x-agent-token": token,
                        "x-machine-id": self.machine_id,
                    },
                    open_timeout=8,
                    close_timeout=4,
                ) as sock:
                    self.ws_connected = True
                    while self.is_running:
                        try:
                            msg = sock.recv(timeout=25)
                        except TimeoutError:
                            sock.ping()
                            continue
                        if msg:
                            try:
                                event = json.loads(msg)
                                if event.get("type") in {"NEW_JOB", "HOLD_RESUMED", "RATES_UPDATED", "SHOP_UPDATED"}:
                                    self.wake()
                            except Exception:
                                self.wake()
            except Exception as exc:
                self.ws_connected = False
                logger.debug("WebSocket fallback active: %s", exc)
                time.sleep(8.0)

    def _post_status(
        self,
        *,
        server_url: str,
        headers: dict[str, str],
        shop_id: str,
        token: str,
        order_id: str,
        status: str,
        hold_reason: str = "",
    ) -> bool:
        try:
            payload: dict[str, Any] = {
                "orderId": order_id,
                "status": status,
                "shopId": shop_id,
                "token": token,
            }
            if hold_reason:
                payload["holdReason"] = hold_reason
            resp = self.http.post(
                f"{server_url}/api/agent/update-status",
                headers=headers,
                json=payload,
                timeout=10,
            )
            return 200 <= resp.status_code < 300
        except Exception as exc:
            logger.warning("Status sync failed for order %s (%s): %s", order_id, status, exc)
            return False

    def _flush_pending_status_syncs(
        self,
        *,
        server_url: str,
        headers: dict[str, str],
        shop_id: str,
        token: str,
    ) -> None:
        for item in self.db.get_pending_status_syncs():
            ok = self._post_status(
                server_url=server_url,
                headers=headers,
                shop_id=shop_id,
                token=token,
                order_id=item["order_id"],
                status=item["status"],
                hold_reason=item.get("hold_reason", ""),
            )
            if ok:
                self.db.clear_status_sync(item["order_id"])

    def _request_with_retry(self, fn: Callable[[], Any], *, attempts: int = 3) -> Any:
        """Execute an HTTP operation with bounded exponential backoff and jitter."""
        last_exc: Exception | None = None
        for attempt in range(attempts):
            try:
                resp = fn()
                if getattr(resp, "status_code", 200) in {500, 502, 503, 504} and attempt < attempts - 1:
                    delay = self.retry_base_delay * (2**attempt) + random.uniform(0.0, self.retry_base_delay)
                    time.sleep(delay)
                    continue
                return resp
            except Exception as exc:
                last_exc = exc
                if attempt < attempts - 1:
                    delay = self.retry_base_delay * (2**attempt) + random.uniform(0.0, self.retry_base_delay)
                    time.sleep(delay)
        assert last_exc is not None
        raise last_exc

    def _download_order_files(
        self,
        *,
        server_url: str,
        headers: dict[str, str],
        display_id: str,
        file_entries: list[dict[str, str]],
    ) -> list[Path]:
        """Download and verify all PDFs in `temp_downloads/` before moving to `daily_prints/`."""
        staged: list[tuple[Path, Path]] = []
        try:
            for idx, entry in enumerate(file_entries, start=1):
                self.current_activity = f"Downloading {display_id} ({idx}/{len(file_entries)})..."
                raw_name = entry["filename"]
                dl_rel_or_abs = entry["download_url"]
                if dl_rel_or_abs.startswith(("http://", "https://")):
                    file_url = dl_rel_or_abs
                elif dl_rel_or_abs.startswith("/"):
                    file_url = f"{server_url}{dl_rel_or_abs}"
                else:
                    file_url = f"{server_url}/uploads/{quote(raw_name)}"

                resp = self._request_with_retry(
                    lambda url=file_url: self.http.get(url, headers=headers, stream=True, timeout=30)
                )
                if resp.status_code != 200:
                    raise RuntimeError(f"Download HTTP {resp.status_code} for {raw_name}")

                safe_name = sanitize_pdf_filename(raw_name, idx)
                local_name = f"{display_id}_{idx}_{safe_name}"
                temp_path = self.paths.temp_dir / f".dl_{os.getpid()}_{local_name}"
                final_path = self.paths.daily_prints_dir / local_name

                total_bytes = 0
                with temp_path.open("wb") as handle:
                    for chunk in resp.iter_content(chunk_size=65536):
                        if not chunk:
                            continue
                        total_bytes += len(chunk)
                        if total_bytes > MAX_PDF_BYTES:
                            raise RuntimeError(f"File exceeds {MAX_PDF_BYTES} bytes limit")
                        handle.write(chunk)

                if not is_valid_pdf_bytes(temp_path):
                    raise RuntimeError(f"Invalid PDF content downloaded for {raw_name}")

                staged.append((temp_path, final_path))

            final_paths: list[Path] = []
            for temp_path, final_path in staged:
                final_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(temp_path), str(final_path))
                final_paths.append(final_path)
            return final_paths
        except Exception:
            for temp_path, _ in staged:
                temp_path.unlink(missing_ok=True)
            raise

    def run_single_pass(self) -> None:
        """Execute one synchronized heartbeat + job processing pass."""
        if not self._sync_lock.acquire(blocking=False):
            return
        try:
            shop_id = str(self.config.get("SHOP_ID", "")).strip().upper()
            token = self.config.get_agent_token()
            server_url = str(self.config.get("SERVER_URL", "")).rstrip("/")
            if not shop_id or not token:
                self.status = "SETUP_NEEDED"
                self.status_message = "Please login with your shop credentials"
                return

            headers = self._auth_headers(token)
            try:
                p_health = self._check_printer(str(self.config.get("SELECTED_PRINTER", "")))
                p_name = p_health.name
                if p_health.is_ready:
                    p_status = "READY"
                elif "paper" in (p_health.reason or "").lower():
                    p_status = "PAPER_OUT"
                elif p_health.work_offline:
                    p_status = "OFFLINE"
                else:
                    p_status = "ON_HOLD"
                p_msg = p_health.reason
            except Exception:
                p_name, p_status, p_msg = "", "UNKNOWN", ""

            try:
                hb = self._request_with_retry(
                    lambda: self.http.post(
                        f"{server_url}/api/agent/heartbeat",
                        headers=headers,
                        json={
                            "shopId": shop_id,
                            "token": token,
                            "machineId": self.machine_id,
                            "printerName": p_name,
                            "printerStatus": p_status,
                            "printerMessage": p_msg,
                        },
                        timeout=8,
                    ),
                    attempts=2,
                )
            except Exception as exc:
                self._consecutive_failures += 1
                self.status = "SERVER_OFFLINE"
                self.status_message = f"Unable to reach server ({type(exc).__name__})"
                return

            if hb.status_code == 200:
                self._consecutive_failures = 0
                hb_data = hb.json()
                self.expiry_date = str(hb_data.get("expiresAt") or "")
                cfg_updates: dict[str, Any] = {}
                if hb_data.get("shopSlug"):
                    cfg_updates["SHOP_SLUG"] = str(hb_data["shopSlug"])
                if hb_data.get("shopName"):
                    self.shop_name = str(hb_data["shopName"])
                    cfg_updates["SHOP_NAME"] = self.shop_name
                if hb_data.get("phone"):
                    self.phone = str(hb_data["phone"])
                    cfg_updates["PHONE"] = self.phone
                if hb_data.get("rateBw") is not None:
                    self.rate_bw = validate_rate(hb_data["rateBw"], self.rate_bw)
                    cfg_updates["RATE_BW"] = self.rate_bw
                if hb_data.get("rateColor") is not None:
                    self.rate_color = validate_rate(hb_data["rateColor"], self.rate_color)
                    cfg_updates["RATE_COLOR"] = self.rate_color
                if hb_data.get("upiId") is not None:
                    cfg_updates["UPI_ID"] = str(hb_data["upiId"])
                if hb_data.get("upiName") is not None:
                    cfg_updates["UPI_NAME"] = str(hb_data["upiName"])
                if cfg_updates:
                    self.config.update(cfg_updates)

                if hb_data.get("isExpired"):
                    self.status = "EXPIRED"
                    self.status_message = "Your plan has expired. Please renew."
                elif hb_data.get("status") == "OFF":
                    self.status = "DISABLED"
                    self.status_message = "Shop is disabled by admin"
                else:
                    self.status = "ONLINE"
                    self.status_message = "Online and ready to print"
            elif hb.status_code == 401:
                self._consecutive_failures = 0
                self.status = "INVALID_TOKEN"
                self.status_message = "Invalid token. Please check Settings."
            elif hb.status_code == 403:
                self._consecutive_failures = 0
                self.status = "DEVICE_LOCKED"
                self.status_message = "License locked to another computer"
            elif hb.status_code == 404:
                self._consecutive_failures += 1
                self.status = "DISCONNECTED"
                self.status_message = "Shop not found on server"
            else:
                self._consecutive_failures += 1
                self.status = "SERVER_WARMING"
                self.status_message = f"Server temporarily unavailable (HTTP {hb.status_code})"

            if self.status != "ONLINE":
                return

            self._flush_pending_status_syncs(
                server_url=server_url,
                headers=headers,
                shop_id=shop_id,
                token=token,
            )

            if self.paused:
                self.current_activity = "Printing paused by operator"
                return

            res = self.http.get(
                f"{server_url}/api/agent/pending-jobs",
                headers=headers,
                params={"shopId": shop_id, "machineId": self.machine_id},
                timeout=12,
            )
            if res.status_code != 200:
                self._consecutive_failures += 1
                return

            jobs = res.json()
            if not isinstance(jobs, list) or not jobs:
                self.current_activity = "Queue is empty. Waiting for jobs..."
                return

            for job in jobs:
                if not isinstance(job, dict):
                    continue
                self._process_single_job(
                    job=job,
                    server_url=server_url,
                    headers=headers,
                    shop_id=shop_id,
                    token=token,
                )
            self.current_activity = "Queue is empty. Waiting for jobs..."
        except Exception as exc:
            logger.exception("Worker loop error: %s", exc)
        finally:
            self._sync_lock.release()

    def _process_single_job(
        self,
        *,
        job: dict[str, Any],
        server_url: str,
        headers: dict[str, str],
        shop_id: str,
        token: str,
    ) -> None:
        order_id = str(job.get("id") or job.get("order_id") or "").strip()
        if not order_id or self.db.should_skip_auto_print(order_id):
            return

        display_id = str(job.get("order_code") or f"ORD-#{order_id}")
        copies = int(job.get("copies") or 1)
        color_mode = str(job.get("color_mode") or "bw")
        custom_pages = job.get("custom_pages")
        duplex_mode = str(job.get("duplex_mode") or "simplex")
        paper_size = str(job.get("paper_size") or "A4")
        orientation = str(job.get("orientation") or "portrait")
        total_pages = int(job.get("total_pages") or job.get("pages") or 1)
        amount = float(job.get("amount") or job.get("price") or 0.0)
        raw_mode = str(job.get("payment_mode") or job.get("mode") or job.get("payment_id") or "ONLINE").upper()
        raw_status = str(job.get("print_status") or job.get("status") or "").upper()
        is_payment_pending = (
            raw_mode in {"OFFLINE", "COUNTER", "PAY_AT_COUNTER", "UPI_PENDING"}
            or job.get("payment_id") == "OFFLINE"
            or raw_status in {"PENDING", "PAYMENT_PENDING"}
        )

        file_entries = parse_file_entries(job)
        if not file_entries:
            logger.warning("Order %s has no printable files", order_id)
            return

        play_sound_alert(bool(self.config.get("SOUND_ENABLED", True)))

        try:
            downloaded_paths = self._download_order_files(
                server_url=server_url,
                headers=headers,
                display_id=display_id,
                file_entries=file_entries,
            )
        except Exception as exc:
            err = str(exc)
            logger.error("Failed downloading order %s: %s", display_id, err)
            self.db.mark_job_state(order_id, "FAILED", last_error=err, increment_attempts=True)
            self.db.upsert_history(
                order_id=order_id,
                order_code=display_id,
                filename=file_entries[0]["filename"],
                local_filepath="",
                copies=copies,
                color_mode=color_mode,
                custom_pages=custom_pages,
                total_pages=total_pages,
                amount=amount,
                status="FAILED",
                payment_mode=raw_mode,
                duplex_mode=duplex_mode,
                paper_size=paper_size,
                orientation=orientation,
                hold_reason=err,
            )
            synced = self._post_status(
                server_url=server_url,
                headers=headers,
                shop_id=shop_id,
                token=token,
                order_id=order_id,
                status="FAILED",
                hold_reason=err,
            )
            if not synced:
                self.db.queue_status_sync(order_id, "FAILED", err)
            self.current_activity = f"Download failed: {display_id}"
            return

        display_filename = (
            f"Batch ({len(file_entries)} PDFs)" if len(file_entries) > 1 else file_entries[0]["filename"]
        )
        local_paths_str = [str(p) for p in downloaded_paths]
        first_local = local_paths_str[0]

        if is_payment_pending:
            self.db.mark_job_state(order_id, "PENDING", server_synced=True)
            self.db.upsert_history(
                order_id=order_id,
                order_code=display_id,
                filename=display_filename,
                local_filepath=first_local,
                copies=copies,
                color_mode=color_mode,
                custom_pages=custom_pages,
                total_pages=total_pages,
                amount=amount,
                status="PENDING",
                payment_mode=raw_mode,
                files_list=local_paths_str,
                duplex_mode=duplex_mode,
                paper_size=paper_size,
                orientation=orientation,
            )
            self.current_activity = f"New Counter/UPI Order: {display_id} (PAYMENT PENDING)"
            return

        target_printer = select_printer_for_job(
            default_printer=str(self.config.get("SELECTED_PRINTER", "")),
            printer_bw=str(self.config.get("PRINTER_BW", "")),
            printer_color=str(self.config.get("PRINTER_COLOR", "")),
            printer_a3=str(self.config.get("PRINTER_A3", "")),
            color_mode=color_mode,
            paper_size=paper_size,
        )
        health = self._check_printer(target_printer)
        if not health.is_ready:
            self.db.mark_job_state(order_id, "ON_HOLD", last_error=health.reason, server_synced=False)
            self.db.upsert_history(
                order_id=order_id,
                order_code=display_id,
                filename=display_filename,
                local_filepath=first_local,
                copies=copies,
                color_mode=color_mode,
                custom_pages=custom_pages,
                total_pages=total_pages,
                amount=amount,
                status="ON_HOLD",
                payment_mode=raw_mode,
                files_list=local_paths_str,
                duplex_mode=duplex_mode,
                paper_size=paper_size,
                orientation=orientation,
                printer_name=health.name,
                hold_reason=health.reason,
                server_synced=False,
            )
            synced = self._post_status(
                server_url=server_url,
                headers=headers,
                shop_id=shop_id,
                token=token,
                order_id=order_id,
                status="ON_HOLD",
                hold_reason=health.reason,
            )
            if not synced:
                self.db.queue_status_sync(order_id, "ON_HOLD", health.reason)
            else:
                self.db.clear_status_sync(order_id)
            self.current_activity = f"On Hold ({display_id}): {health.reason}"
            return

        self.db.mark_job_state(order_id, "PRINTING", increment_attempts=True)
        self._post_status(
            server_url=server_url,
            headers=headers,
            shop_id=shop_id,
            token=token,
            order_id=order_id,
            status="PRINTING",
        )

        all_ok = True
        last_err = ""
        for idx, local_file in enumerate(downloaded_paths, start=1):
            self.current_activity = f"Printing {display_id} ({idx}/{len(downloaded_paths)})..."
            ok, msg = self._print_pdf(
                self.paths.sumatra_path,
                local_file,
                copies=copies,
                color_mode=color_mode,
                custom_pages=custom_pages,
                target_printer=target_printer,
                duplex_mode=duplex_mode,
                paper_size=paper_size,
                orientation=orientation,
            )
            if not ok:
                all_ok = False
                last_err = msg
                break

        final_st = "COMPLETED" if all_ok else "FAILED"
        printed_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()) if all_ok else ""
        synced = self._post_status(
            server_url=server_url,
            headers=headers,
            shop_id=shop_id,
            token=token,
            order_id=order_id,
            status=final_st,
            hold_reason=last_err,
        )
        self.db.mark_job_state(
            order_id,
            final_st,
            last_error=last_err,
            printed_at=printed_at,
            server_synced=synced,
        )
        self.db.upsert_history(
            order_id=order_id,
            order_code=display_id,
            filename=display_filename,
            local_filepath=first_local,
            copies=copies,
            color_mode=color_mode,
            custom_pages=custom_pages,
            total_pages=total_pages,
            amount=amount,
            status=final_st,
            payment_mode=raw_mode,
            files_list=local_paths_str,
            duplex_mode=duplex_mode,
            paper_size=paper_size,
            orientation=orientation,
            printer_name=health.name,
            hold_reason=last_err,
            server_synced=synced,
        )
        if not synced:
            self.db.queue_status_sync(order_id, final_st, last_err)

        self.current_activity = (
            f"Print completed: {display_id}" if all_ok else f"Print failed: {display_id} ({last_err})"
        )
