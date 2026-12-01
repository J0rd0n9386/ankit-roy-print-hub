"""WAL-backed local SQLite storage, idempotency ledger, and file retention cleanup."""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class LocalDatabase:
    """Thread-safe SQLite manager using WAL mode and explicit connection cleanup."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA busy_timeout=5000")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS print_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    order_id TEXT,
                    order_code TEXT,
                    filename TEXT,
                    local_filepath TEXT,
                    copies INTEGER DEFAULT 1,
                    color_mode TEXT DEFAULT 'bw',
                    custom_pages TEXT,
                    total_pages INTEGER DEFAULT 1,
                    amount REAL DEFAULT 0,
                    status TEXT DEFAULT 'COMPLETED',
                    payment_mode TEXT DEFAULT 'ONLINE',
                    files_json TEXT DEFAULT '',
                    date_str TEXT,
                    time_str TEXT,
                    duplex_mode TEXT DEFAULT 'simplex',
                    paper_size TEXT DEFAULT 'A4',
                    orientation TEXT DEFAULT 'portrait',
                    printer_name TEXT DEFAULT '',
                    hold_reason TEXT DEFAULT '',
                    server_synced INTEGER DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            existing_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(print_history)").fetchall()
            }
            migrations = {
                "payment_mode": "TEXT DEFAULT 'ONLINE'",
                "files_json": "TEXT DEFAULT ''",
                "duplex_mode": "TEXT DEFAULT 'simplex'",
                "paper_size": "TEXT DEFAULT 'A4'",
                "orientation": "TEXT DEFAULT 'portrait'",
                "printer_name": "TEXT DEFAULT ''",
                "hold_reason": "TEXT DEFAULT ''",
                "server_synced": "INTEGER DEFAULT 1",
            }
            for col_name, col_def in migrations.items():
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE print_history ADD COLUMN {col_name} {col_def}")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS print_jobs_idempotency (
                    order_id TEXT PRIMARY KEY,
                    state TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT DEFAULT '',
                    printed_at TEXT DEFAULT '',
                    server_synced INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pending_status_sync (
                    order_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    hold_reason TEXT DEFAULT '',
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_print_history_order_id ON print_history(order_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_print_history_date_status ON print_history(date_str, status)"
            )

    def should_skip_auto_print(self, order_id: str) -> bool:
        """Return True if an order is already printed/printing/pending-counter locally."""
        oid = str(order_id)
        with self.connect() as conn:
            idem = conn.execute(
                "SELECT state FROM print_jobs_idempotency WHERE order_id = ?",
                (oid,),
            ).fetchone()
            if idem and idem["state"] in {"PRINTING", "COMPLETED", "PENDING", "ON_HOLD"}:
                return True
            hist = conn.execute(
                "SELECT status FROM print_history WHERE order_id = ? ORDER BY id DESC LIMIT 1",
                (oid,),
            ).fetchone()
            return bool(hist and hist["status"] in {"COMPLETED", "PRINTING", "PENDING", "ON_HOLD"})

    def mark_job_state(
        self,
        order_id: str,
        state: str,
        *,
        last_error: str = "",
        printed_at: str = "",
        server_synced: bool = False,
        increment_attempts: bool = False,
    ) -> None:
        oid = str(order_id)
        now_iso = _utc_now_iso()
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT attempts, printed_at FROM print_jobs_idempotency WHERE order_id = ?",
                (oid,),
            ).fetchone()
            attempts = (existing["attempts"] if existing else 0) + (1 if increment_attempts else 0)
            kept_printed_at = printed_at or (existing["printed_at"] if existing else "")
            conn.execute(
                """
                INSERT INTO print_jobs_idempotency (order_id, state, attempts, last_error, printed_at, server_synced, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(order_id) DO UPDATE SET
                    state = excluded.state,
                    attempts = excluded.attempts,
                    last_error = excluded.last_error,
                    printed_at = excluded.printed_at,
                    server_synced = excluded.server_synced,
                    updated_at = excluded.updated_at
                """,
                (oid, state, attempts, last_error, kept_printed_at, int(server_synced), now_iso),
            )

    def queue_status_sync(self, order_id: str, status: str, hold_reason: str = "") -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO pending_status_sync (order_id, status, hold_reason, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(order_id) DO UPDATE SET
                    status = excluded.status,
                    hold_reason = excluded.hold_reason,
                    updated_at = excluded.updated_at
                """,
                (str(order_id), status, hold_reason, _utc_now_iso()),
            )

    def get_pending_status_syncs(self) -> list[dict[str, str]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT order_id, status, hold_reason FROM pending_status_sync ORDER BY updated_at ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def clear_status_sync(self, order_id: str) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM pending_status_sync WHERE order_id = ?", (str(order_id),))
            conn.execute(
                "UPDATE print_jobs_idempotency SET server_synced = 1 WHERE order_id = ?",
                (str(order_id),),
            )
            conn.execute(
                "UPDATE print_history SET server_synced = 1 WHERE order_id = ?",
                (str(order_id),),
            )

    def upsert_history(
        self,
        *,
        order_id: str,
        order_code: str,
        filename: str,
        local_filepath: str,
        copies: int,
        color_mode: str,
        custom_pages: str | None,
        total_pages: int,
        amount: float,
        status: str,
        payment_mode: str = "ONLINE",
        files_list: list[str] | None = None,
        duplex_mode: str = "simplex",
        paper_size: str = "A4",
        orientation: str = "portrait",
        printer_name: str = "",
        hold_reason: str = "",
        server_synced: bool = True,
    ) -> int:
        now = datetime.now()
        date_str = now.strftime("%Y-%m-%d")
        time_str = now.strftime("%I:%M %p")
        files_json = json.dumps(files_list or [])
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT id FROM print_history WHERE order_id = ? ORDER BY id DESC LIMIT 1",
                (str(order_id),),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE print_history
                    SET filename = ?, local_filepath = ?, copies = ?, color_mode = ?,
                        custom_pages = ?, total_pages = ?, amount = ?, status = ?,
                        payment_mode = ?, files_json = ?, duplex_mode = ?, paper_size = ?,
                        orientation = ?, printer_name = ?, hold_reason = ?, server_synced = ?
                    WHERE id = ?
                    """,
                    (
                        filename,
                        local_filepath,
                        int(copies),
                        color_mode,
                        custom_pages,
                        int(total_pages),
                        float(amount),
                        status,
                        payment_mode,
                        files_json,
                        duplex_mode,
                        paper_size,
                        orientation,
                        printer_name,
                        hold_reason,
                        int(server_synced),
                        existing["id"],
                    ),
                )
                return int(existing["id"])
            cur = conn.execute(
                """
                INSERT INTO print_history (
                    order_id, order_code, filename, local_filepath, copies, color_mode,
                    custom_pages, total_pages, amount, status, payment_mode, files_json,
                    date_str, time_str, duplex_mode, paper_size, orientation, printer_name,
                    hold_reason, server_synced
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(order_id),
                    order_code,
                    filename,
                    local_filepath,
                    int(copies),
                    color_mode,
                    custom_pages,
                    int(total_pages),
                    float(amount),
                    status,
                    payment_mode,
                    files_json,
                    date_str,
                    time_str,
                    duplex_mode,
                    paper_size,
                    orientation,
                    printer_name,
                    hold_reason,
                    int(server_synced),
                ),
            )
            return int(cur.lastrowid or 0)

    def update_status_by_db_id(self, db_id: int, new_status: str, hold_reason: str = "") -> str | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT order_id FROM print_history WHERE id = ?",
                (int(db_id),),
            ).fetchone()
            if not row:
                return None
            order_id = str(row["order_id"])
            conn.execute(
                "UPDATE print_history SET status = ?, hold_reason = ? WHERE id = ?",
                (new_status, hold_reason, int(db_id)),
            )
            conn.execute(
                """
                INSERT INTO print_jobs_idempotency (order_id, state, attempts, last_error, printed_at, server_synced, updated_at)
                VALUES (?, ?, 0, '', '', 0, ?)
                ON CONFLICT(order_id) DO UPDATE SET state = excluded.state, updated_at = excluded.updated_at
                """,
                (order_id, new_status, _utc_now_iso()),
            )
            return order_id

    def get_order_by_db_id(self, db_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM print_history WHERE id = ?", (int(db_id),)).fetchone()
            return dict(row) if row else None

    def get_local_stats(self, day: str | None = None) -> dict[str, Any]:
        today_str = day or datetime.now().strftime("%Y-%m-%d")
        stats = {
            "todayOrders": 0,
            "todayPages": 0,
            "todayBw": 0,
            "todayColor": 0,
            "todayEarnings": 0.0,
        }
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT COUNT(DISTINCT order_id),
                       COALESCE(SUM(total_pages * copies), 0),
                       COALESCE(SUM(CASE WHEN LOWER(color_mode) LIKE 'color%' THEN (total_pages * copies) ELSE 0 END), 0),
                       COALESCE(SUM(CASE WHEN LOWER(color_mode) NOT LIKE 'color%' THEN (total_pages * copies) ELSE 0 END), 0),
                       COALESCE(SUM(amount), 0)
                FROM print_history
                WHERE date_str = ? AND status = 'COMPLETED'
                """,
                (today_str,),
            ).fetchone()
            if row:
                stats["todayOrders"] = int(row[0] or 0)
                stats["todayPages"] = int(row[1] or 0)
                stats["todayColor"] = int(row[2] or 0)
                stats["todayBw"] = int(row[3] or 0)
                stats["todayEarnings"] = round(float(row[4] or 0.0), 2)
        return stats

    def get_range_stats(self, from_date: str, to_date: str) -> dict[str, Any]:
        stats = {"orders": 0, "pages": 0, "bw": 0, "color": 0, "earnings": 0.0}
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT COUNT(DISTINCT order_id),
                       COALESCE(SUM(total_pages * copies), 0),
                       COALESCE(SUM(CASE WHEN LOWER(color_mode) LIKE 'color%' THEN (total_pages * copies) ELSE 0 END), 0),
                       COALESCE(SUM(CASE WHEN LOWER(color_mode) NOT LIKE 'color%' THEN (total_pages * copies) ELSE 0 END), 0),
                       COALESCE(SUM(amount), 0)
                FROM print_history
                WHERE date_str >= ? AND date_str <= ? AND status = 'COMPLETED'
                """,
                (str(from_date), str(to_date)),
            ).fetchone()
            if row:
                stats["orders"] = int(row[0] or 0)
                stats["pages"] = int(row[1] or 0)
                stats["color"] = int(row[2] or 0)
                stats["bw"] = int(row[3] or 0)
                stats["earnings"] = round(float(row[4] or 0.0), 2)
        return stats

    def get_recent_orders(self, search_query: str = "") -> list[dict[str, Any]]:
        today_str = datetime.now().strftime("%Y-%m-%d")
        query_clean = (search_query or "").strip()
        with self.connect() as conn:
            if query_clean:
                like = f"%{query_clean}%"
                rows = conn.execute(
                    """
                    SELECT *
                    FROM print_history
                    WHERE id IN (
                        SELECT MAX(id)
                        FROM print_history
                        WHERE order_code LIKE ? OR time_str LIKE ? OR filename LIKE ? OR order_id LIKE ? OR date_str LIKE ?
                        GROUP BY order_id
                    )
                    ORDER BY id DESC LIMIT 100
                    """,
                    (like, like, like, like, like),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT *
                    FROM print_history
                    WHERE id IN (
                        SELECT MAX(id)
                        FROM print_history
                        WHERE date_str = ? OR status IN ('PENDING', 'ON_HOLD', 'PAYMENT_PENDING')
                        GROUP BY order_id
                    )
                    ORDER BY id DESC LIMIT 100
                    """,
                    (today_str,),
                ).fetchall()

        results: list[dict[str, Any]] = []
        for r in rows:
            ts = int(time.time())
            try:
                dt_obj = datetime.strptime(f"{r['date_str']} {r['time_str']}", "%Y-%m-%d %I:%M %p")
                ts = int(dt_obj.timestamp())
            except Exception:
                pass
            p_mode = r["payment_mode"] or "ONLINE"
            results.append(
                {
                    "db_id": r["id"],
                    "order_id": r["order_id"],
                    "order_code": r["order_code"],
                    "filename": r["filename"],
                    "local_filepath": r["local_filepath"],
                    "copies": r["copies"],
                    "color_mode": r["color_mode"],
                    "custom_pages": r["custom_pages"],
                    "total_pages": r["total_pages"],
                    "amount": r["amount"],
                    "status": r["status"],
                    "payment_mode": p_mode,
                    "payment_id": p_mode,
                    "date_str": r["date_str"],
                    "time_str": r["time_str"],
                    "date_time_str": f"{r['date_str']} {r['time_str']}",
                    "timestamp": ts,
                    "files_json": r["files_json"] or "",
                    "duplex_mode": r["duplex_mode"] or "simplex",
                    "paper_size": r["paper_size"] or "A4",
                    "orientation": r["orientation"] or "portrait",
                    "printer_name": r["printer_name"] or "",
                    "hold_reason": r["hold_reason"] or "",
                    "server_synced": bool(r["server_synced"]),
                }
            )
        return results


def cleanup_old_files(folders: list[Path], max_age_seconds: int = 86400) -> int:
    """Delete files older than `max_age_seconds` in the given folders."""
    cutoff = time.time() - max_age_seconds
    removed = 0
    for folder in folders:
        if not folder.is_dir():
            continue
        for entry in folder.iterdir():
            try:
                if entry.is_file() and entry.stat().st_mtime < cutoff:
                    entry.unlink()
                    removed += 1
            except OSError as exc:
                logger.debug("Skipping cleanup for %s: %s", entry, exc)
    return removed
