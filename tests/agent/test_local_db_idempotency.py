"""Tests for WAL SQLite local history, idempotency, and stats accuracy."""

from __future__ import annotations

from pathlib import Path

from agent.local_db import LocalDatabase, cleanup_old_files


def test_idempotency_and_recent_orders(tmp_path: Path) -> None:
    db = LocalDatabase(tmp_path / "local_history.db")

    assert db.should_skip_auto_print("55") is False
    db.mark_job_state("55", "COMPLETED", printed_at="2026-12-01T10:00:00Z", server_synced=False)
    db.queue_status_sync("55", "COMPLETED")
    assert db.should_skip_auto_print("55") is True

    # Pending status sync survives reopening DB without losing idempotency
    db2 = LocalDatabase(tmp_path / "local_history.db")
    assert db2.should_skip_auto_print("55") is True
    pending = db2.get_pending_status_syncs()
    assert len(pending) == 1 and pending[0]["order_id"] == "55"
    db2.clear_status_sync("55")
    assert db2.get_pending_status_syncs() == []

    db2.upsert_history(
        order_id="55",
        order_code="ARP-0055",
        filename="thesis.pdf",
        local_filepath=str(tmp_path / "thesis.pdf"),
        copies=2,
        color_mode="color",
        custom_pages="1-3",
        total_pages=3,
        amount=60.0,
        status="COMPLETED",
        payment_mode="UPI",
        duplex_mode="duplexlong",
        paper_size="A4",
    )
    recent = db2.get_recent_orders("")
    assert len(recent) == 1
    assert recent[0]["order_code"] == "ARP-0055"
    assert recent[0]["duplex_mode"] == "duplexlong"

    stats = db2.get_local_stats()
    assert stats["todayOrders"] == 1
    assert stats["todayPages"] == 6
    assert stats["todayColor"] == 6
    assert stats["todayEarnings"] == 60.0


def test_cleanup_old_files(tmp_path: Path) -> None:
    folder = tmp_path / "daily"
    folder.mkdir()
    old_f = folder / "old.pdf"
    new_f = folder / "new.pdf"
    old_f.write_bytes(b"1")
    new_f.write_bytes(b"2")
    import os
    import time

    old_time = time.time() - 90000
    os.utime(old_f, (old_time, old_time))
    removed = cleanup_old_files([folder], max_age_seconds=86400)
    assert removed == 1
    assert not old_f.exists()
    assert new_f.exists()
