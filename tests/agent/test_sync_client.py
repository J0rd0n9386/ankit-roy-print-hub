"""Tests for AgentSyncWorker backoff, download validation, ON_HOLD, and idempotent status sync."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agent.config import ConfigStore
from agent.local_db import LocalDatabase
from agent.paths import resolve_paths
from agent.printer import PrinterHealth
from agent.sync_client import AgentSyncWorker


class _FakeResponse:
    def __init__(self, status_code: int, payload: Any = None, content: bytes = b"") -> None:
        self.status_code = status_code
        self._payload = payload
        self._content = content

    def json(self) -> Any:
        return self._payload

    def iter_content(self, chunk_size: int = 65536):
        yield self._content


class _FakeHttp:
    def __init__(self) -> None:
        self.hb_status = 200
        self.jobs: list[dict[str, Any]] = []
        self.file_bytes: bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n"
        self.file_status = 200
        self.fail_status_post = False
        self.posted_statuses: list[dict[str, Any]] = []

    def post(self, url: str, **kwargs: Any) -> _FakeResponse:
        if url.endswith("/api/agent/heartbeat"):
            return _FakeResponse(
                self.hb_status,
                {
                    "shopName": "Test Shop",
                    "phone": "9988776655",
                    "rateBw": 2.5,
                    "rateColor": 10.0,
                    "expiresAt": "2099-01-01T00:00:00Z",
                    "isExpired": False,
                    "status": "ACTIVE",
                },
            )
        if url.endswith("/api/agent/update-status"):
            if self.fail_status_post:
                raise ConnectionError("Server down mid-update")
            self.posted_statuses.append(kwargs.get("json", {}))
            return _FakeResponse(200, {"success": True})
        return _FakeResponse(404, {})

    def get(self, url: str, **kwargs: Any) -> _FakeResponse:
        if "/api/agent/pending-jobs" in url:
            return _FakeResponse(200, self.jobs)
        return _FakeResponse(self.file_status, content=self.file_bytes)


def _make_worker(tmp_path: Path, http: _FakeHttp, *, printer_ready: bool = True):
    paths = resolve_paths(local_app_data=tmp_path, bundle_dir=tmp_path)
    paths.ensure_dirs()
    cfg = ConfigStore(paths.config_file)
    cfg.update({"SHOP_ID": "ARP-1001", "AGENT_TOKEN": "tok_secret_AbC", "SERVER_URL": "https://example.test"})
    db = LocalDatabase(paths.db_path)
    printed_calls: list[Path] = []

    def fake_printer(sumatra_path: Path, file_path: Path, **kwargs: Any):
        printed_calls.append(file_path)
        return True, "Success"

    worker = AgentSyncWorker(
        paths=paths,
        config=cfg,
        db=db,
        machine_id="PC-1234567890ABCDEF",
        session=http,  # type: ignore[arg-type]
        printer_checker=lambda name: PrinterHealth(name=name, is_ready=printer_ready, reason="Out of paper" if not printer_ready else "Ready"),
        pdf_printer=fake_printer,
    )
    return worker, db, printed_calls


def test_cold_start_503_backoff_and_auth_states(tmp_path: Path) -> None:
    http = _FakeHttp()
    worker, _, _ = _make_worker(tmp_path, http)

    http.hb_status = 503
    worker.run_single_pass()
    assert worker.status == "SERVER_WARMING"
    assert worker._compute_sleep_interval() >= 8.0

    http.hb_status = 401
    worker.run_single_pass()
    assert worker.status == "INVALID_TOKEN"

    http.hb_status = 403
    worker.run_single_pass()
    assert worker.status == "DEVICE_LOCKED"


def test_invalid_pdf_aborts_before_printing(tmp_path: Path) -> None:
    http = _FakeHttp()
    http.file_bytes = b"<html>502 Bad Gateway</html>"
    http.jobs = [{"id": 11, "order_code": "ARP-11", "filename": '["doc.pdf"]', "copies": 1}]
    worker, db, printed = _make_worker(tmp_path, http)

    worker.run_single_pass()
    assert printed == []
    assert any(s["status"] == "FAILED" for s in http.posted_statuses)
    assert db.get_recent_orders("")[0]["status"] == "FAILED"


def test_printer_unhealthy_places_job_on_hold(tmp_path: Path) -> None:
    http = _FakeHttp()
    http.jobs = [{"id": 12, "order_code": "ARP-12", "filename": '["doc.pdf"]', "copies": 1}]
    worker, db, printed = _make_worker(tmp_path, http, printer_ready=False)

    worker.run_single_pass()
    assert printed == []
    assert http.posted_statuses[-1]["status"] == "ON_HOLD"
    assert db.get_recent_orders("")[0]["status"] == "ON_HOLD"


def test_idempotent_recovery_when_status_post_fails_after_print(tmp_path: Path) -> None:
    http = _FakeHttp()
    http.jobs = [{"id": 13, "order_code": "ARP-13", "filename": '["doc.pdf"]', "copies": 1}]
    worker, db, printed = _make_worker(tmp_path, http, printer_ready=True)

    http.fail_status_post = True
    worker.run_single_pass()
    assert len(printed) == 1
    assert len(db.get_pending_status_syncs()) == 1

    # Server recovers on next pass: status flushes, file is NOT reprinted
    http.fail_status_post = False
    worker.run_single_pass()
    assert len(printed) == 1
    assert db.get_pending_status_syncs() == []
    assert http.posted_statuses[-1]["status"] == "COMPLETED"


def test_transient_download_retry_with_backoff_succeeds(tmp_path: Path) -> None:
    http = _FakeHttp()
    http.jobs = [{"id": 14, "order_code": "ARP-14", "filename": '["retry.pdf"]', "copies": 1}]
    attempts = {"count": 0}
    orig_get = http.get

    def flaky_get(url: str, **kwargs: Any):
        if "/api/agent/pending-jobs" not in url:
            attempts["count"] += 1
            if attempts["count"] < 2:
                return _FakeResponse(503)
        return orig_get(url, **kwargs)

    http.get = flaky_get  # type: ignore[method-assign]
    worker, _db, printed = _make_worker(tmp_path, http, printer_ready=True)
    worker.retry_base_delay = 0.01

    worker.run_single_pass()
    assert attempts["count"] == 2
    assert len(printed) == 1
    assert http.posted_statuses[-1]["status"] == "COMPLETED"
