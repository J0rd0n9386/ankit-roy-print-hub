"""Automated weekly Super Admin free access code service (1-month grant on redeem)."""

from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

IST_TZ = timezone(timedelta(hours=5, minutes=30))
_CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def _fernet_for_secret(secret_key: str) -> Fernet:
    digest = hashlib.sha256((secret_key or "dev-fallback-secret").encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_free_code(code: str, secret_key: str) -> str:
    """Encrypt a free code with a key derived from SECRET_KEY so Super Admin can view it."""
    if not code:
        return ""
    return _fernet_for_secret(secret_key).encrypt(code.encode("utf-8")).decode("ascii")


def decrypt_free_code(ciphertext: str, secret_key: str) -> str:
    """Decrypt a stored free code for authenticated Super Admin display."""
    if not ciphertext:
        return ""
    try:
        return _fernet_for_secret(secret_key).decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return ""


def current_ist_week_window(now_utc: datetime | None = None) -> tuple[str, str, str, str, int]:
    """Return `(week_key, week_start_utc_iso, week_end_utc_iso, week_label_ist, iso_week)`."""
    base_dt = now_utc or datetime.now(UTC)
    if base_dt.tzinfo is None:
        base_dt = base_dt.replace(tzinfo=UTC)
    now_ist = base_dt.astimezone(IST_TZ)
    iso_year, iso_week, iso_weekday = now_ist.isocalendar()
    week_key = f"{iso_year}-W{iso_week:02d}"
    week_start_ist = (now_ist - timedelta(days=iso_weekday - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    week_end_ist = week_start_ist + timedelta(days=7)
    week_start_utc = week_start_ist.astimezone(UTC).isoformat(timespec="seconds")
    week_end_utc = week_end_ist.astimezone(UTC).isoformat(timespec="seconds")
    week_label = (
        f"{week_start_ist.strftime('%d %b')} - "
        f"{(week_end_ist - timedelta(seconds=1)).strftime('%d %b %Y')} (IST)"
    )
    return week_key, week_start_utc, week_end_utc, week_label, iso_week


def _generate_weekly_code_string(iso_week: int) -> str:
    suffix = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))
    return f"SA-W{iso_week:02d}-{suffix}"


def _format_weekly_row(
    conn: Any,
    row: Any,
    *,
    secret_key: str,
    week_key: str,
    week_label: str,
) -> dict[str, Any]:
    shop_code = None
    shop_name = None
    if row["redeemed_shop_id"]:
        shop = conn.execute(
            "SELECT shop_code, shop_name FROM shops WHERE id = ?",
            (row["redeemed_shop_id"],),
        ).fetchone()
        if shop:
            shop_code = shop["shop_code"]
            shop_name = shop["shop_name"]
    code = decrypt_free_code(str(row["code_ciphertext"] or ""), secret_key)
    redeemed_at = row["redeemed_at"] or None
    return {
        "code": code,
        "codeHint": row["code_hint"] or "",
        "weekKey": week_key,
        "weekLabel": week_label,
        "grantDays": int(row["grant_days"] or 30),
        "expiresAt": row["expires_at"],
        "createdAt": row["created_at"] or "",
        "redeemedAt": redeemed_at,
        "redeemedShopCode": shop_code,
        "redeemedShopName": shop_name,
        "isRedeemed": bool(redeemed_at),
    }


def ensure_weekly_free_code(
    db: Any,
    *,
    secret_key: str,
    grant_days: int = 30,
    force_rotate: bool = False,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Ensure the current IST week has an active auto-generated Super Admin free code."""
    now_dt = now_utc or datetime.now(UTC)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=UTC)
    now_iso = now_dt.isoformat(timespec="seconds")
    week_key, _start_utc, week_end_utc, week_label, iso_week = current_ist_week_window(now_dt)
    lock = " FOR UPDATE" if getattr(db, "is_postgres", False) else ""

    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            f"SELECT * FROM free_shop_codes WHERE week_key = ?{lock}",
            (week_key,),
        ).fetchone()
        if existing and not force_rotate:
            return _format_weekly_row(
                conn, existing, secret_key=secret_key, week_key=week_key, week_label=week_label
            )

        if existing and force_rotate:
            if existing["redeemed_at"]:
                conn.execute(
                    "UPDATE free_shop_codes SET week_key = '' WHERE digest = ?",
                    (existing["digest"],),
                )
            else:
                conn.execute(
                    "UPDATE free_shop_codes SET week_key = '', expires_at = ? WHERE digest = ?",
                    (now_iso, existing["digest"]),
                )

        admin_row = conn.execute(
            "SELECT id FROM users WHERE role = 'ADMIN' ORDER BY id ASC LIMIT 1"
        ).fetchone()
        admin_id = admin_row["id"] if admin_row else None

        code = _generate_weekly_code_string(iso_week)
        digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
        code_hint = f"{code[:7]}...{code[-3:]}"
        ciphertext = encrypt_free_code(code, secret_key)

        conn.execute(
            """
            INSERT INTO free_shop_codes (
                digest, mobile, issued_by, expires_at, redeemed_at,
                code_hint, grant_days, created_at, code_ciphertext, week_key, is_auto_weekly
            )
            VALUES (?, '', ?, ?, NULL, ?, ?, ?, ?, ?, 1)
            """,
            (digest, admin_id, week_end_utc, code_hint, int(grant_days), now_iso, ciphertext, week_key),
        )
        created = conn.execute(
            "SELECT * FROM free_shop_codes WHERE digest = ?",
            (digest,),
        ).fetchone()
        return _format_weekly_row(
            conn, created, secret_key=secret_key, week_key=week_key, week_label=week_label
        )
