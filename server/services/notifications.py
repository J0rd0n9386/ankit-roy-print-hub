"""Notification logging and optional WhatsApp/SMS webhook dispatcher."""

from __future__ import annotations

import logging

import httpx

from server.config import ServerSettings
from server.db import ServerDatabase, utc_now_iso

logger = logging.getLogger(__name__)


def dispatch_notification(
    *,
    db: ServerDatabase,
    settings: ServerSettings,
    shop_id: int | None,
    order_id: int | None,
    channel: str,
    recipient: str,
    message: str,
) -> None:
    """Log notification event and optionally send to configured WhatsApp/SMS gateway webhook."""
    if not recipient.strip():
        return
    status_label = "LOGGED"
    if settings.notification_webhook_url:
        try:
            resp = httpx.post(
                settings.notification_webhook_url,
                json={"channel": channel, "recipient": recipient, "message": message},
                timeout=4.0,
            )
            status_label = "SENT" if 200 <= resp.status_code < 300 else f"HTTP_{resp.status_code}"
        except Exception as exc:
            logger.debug("Webhook notification delivery skipped: %s", exc)
            status_label = "FAILED"

    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO notification_logs (shop_id, order_id, channel, recipient, message, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (shop_id, order_id, channel, recipient.strip(), message, status_label, utc_now_iso()),
        )
